import math
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
from dotenv import load_dotenv


# ============================================================
# CONFIGURATION
# ============================================================

load_dotenv()

NAKORDONI_API_KEY = os.getenv("NAKORDONI_API_KEY")

API_URL = "https://nakordoni.eu/api/v2/data/fuel-stations"

ROUTE_RADIUS_KM = 5
SEARCH_RADIUS_KM = 25
TOP_N = 5

# Rayons proposés sur /essence (en km)
RAYONS_DISPONIBLES = (2, 5, 10, 50)

# Rayons envoyés à Nakordoni : uniquement des valeurs qui fonctionnent
# (5 et 25). Le rayon choisi par l'utilisateur n'est JAMAIS envoyé tel
# quel à l'API : le filtre de distance est fait localement.
API_RADIUS_PETIT_KM = 5

# Nakordoni limite à 2 requêtes/seconde : on garde une marge de sécurité
# (1 requête toutes les 0,6 s ~ 1,67 req/s).
INTERVALLE_MIN_REQUETES_S = 0.6

_rate_lock = threading.Lock()
_derniere_requete = 0.0


def _attendre_rate_limit():
    """
    Garantit un écart minimal entre deux requêtes Nakordoni,
    même si plusieurs threads appellent l'API en même temps.
    """

    global _derniere_requete

    with _rate_lock:

        attente = (
            INTERVALLE_MIN_REQUETES_S
            - (time.monotonic() - _derniere_requete)
        )

        if attente > 0:
            time.sleep(attente)

        _derniere_requete = time.monotonic()


# ============================================================
# DISTANCE
# ============================================================

def distance_km(lat1, lon1, lat2, lon2):
    """
    Calcule la distance entre deux coordonnées GPS
    avec la formule de Haversine.
    """

    rayon_terre = 6371.0

    p1 = math.radians(lat1)
    p2 = math.radians(lat2)

    delta_lat = math.radians(lat2 - lat1)
    delta_lon = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(p1)
        * math.cos(p2)
        * math.sin(delta_lon / 2) ** 2
    )

    return 2 * rayon_terre * math.asin(math.sqrt(a))


# ============================================================
# COORDONNEES
# ============================================================

def obtenir_coordonnees(station):
    """
    Récupère les coordonnées d'une station.
    """

    latitude = station.get("latitude")
    longitude = station.get("longitude")

    if latitude is None:
        latitude = station.get("lat")

    if longitude is None:
        longitude = station.get("lon")

    if longitude is None:
        longitude = station.get("lng")

    try:
        return float(latitude), float(longitude)

    except (TypeError, ValueError):
        return None


# ============================================================
# PRIX
# ============================================================

def convertir_prix(valeur):
    """
    Transforme différentes formes de prix en float.

    Exemples :
    1.99 -> 1.99
    "1.99" -> 1.99
    199 -> 1.99
    """

    if isinstance(valeur, dict):

        valeur = (
            valeur.get("price")
            or valeur.get("value")
            or valeur.get("amount")
        )

    try:

        prix = float(
            str(valeur).replace(",", ".")
        )

        # Exemple : 199 -> 1.99
        if prix > 10:
            prix = prix / 100

        if 0 < prix < 5:
            return prix

    except (TypeError, ValueError):
        pass

    return None


def obtenir_prix(station, carburant="e10"):
    """
    Récupère le prix du carburant.

    Compatible notamment avec le format Nakordoni :

    prices = {
        "e10": {
            "price": 1.99
        }
    }
    """

    carburant = carburant.lower()

    # --------------------------------------------------------
    # FORMAT DIRECT
    # --------------------------------------------------------

    prix = convertir_prix(
        station.get("price")
    )

    if prix is not None:
        return prix

    # --------------------------------------------------------
    # PRIX DIRECT DANS LA STATION
    # --------------------------------------------------------

    for cle in [
        carburant,
        "e10",
        "sp95",
        "sp95_e10",
        "petrol95",
    ]:

        if cle not in station:
            continue

        prix = convertir_prix(
            station.get(cle)
        )

        if prix is not None:
            return prix

    # --------------------------------------------------------
    # FORMAT NAKORDONI
    # --------------------------------------------------------

    prices = station.get("prices")

    if isinstance(prices, dict):

        # On essaie d'abord exactement le carburant demandé
        cles = [
            carburant,
            "e10",
            "sp95",
            "sp95_e10",
            "petrol95",
        ]

        for cle in cles:

            if cle not in prices:
                continue

            valeur = prices.get(cle)

            prix = convertir_prix(
                valeur
            )

            if prix is not None:
                return prix

    # --------------------------------------------------------
    # FORMAT PRICES = LISTE
    # --------------------------------------------------------

    if isinstance(prices, list):

        for item in prices:

            if not isinstance(item, dict):
                continue

            fuel = str(
                item.get("fuel_type")
                or item.get("fuel")
                or item.get("type")
                or ""
            ).lower()

            if fuel:

                if fuel not in [
                    carburant,
                    "e10",
                    "sp95",
                    "sp95_e10",
                    "petrol95",
                ]:
                    continue

            prix = convertir_prix(
                item.get("price")
                or item.get("value")
                or item.get("amount")
            )

            if prix is not None:
                return prix

    return None


# ============================================================
# INFORMATIONS STATION
# ============================================================

def obtenir_nom(station):

    return str(
        station.get("name")
        or station.get("station_name")
        or station.get("brand")
        or station.get("operator")
        or "Station-service"
    )


def obtenir_adresse(station):

    adresse = station.get("address")

    if isinstance(adresse, str):
        return adresse

    if isinstance(adresse, dict):

        morceaux = []

        for cle in [
            "street",
            "house_number",
            "postcode",
            "postal_code",
            "city",
        ]:

            if adresse.get(cle):

                morceaux.append(
                    str(adresse[cle])
                )

        return ", ".join(morceaux)

    morceaux = []

    for cle in [
        "street",
        "postcode",
        "postal_code",
        "city",
    ]:

        if station.get(cle):

            morceaux.append(
                str(station[cle])
            )

    return ", ".join(morceaux)


def obtenir_pays(station):

    return str(
        station.get("country")
        or station.get("country_code")
        or ""
    ).upper()


# ============================================================
# NAKORDONI
# ============================================================

def appeler_nakordoni(
    latitude,
    longitude,
    rayon_km=25,
    carburant="e10",
):

    if not NAKORDONI_API_KEY:

        raise RuntimeError(
            "NAKORDONI_API_KEY est absent du fichier .env."
        )

    params = {
        "lat": latitude,
        "lon": longitude,
        "radius_km": min(rayon_km, 25),
        "fuel_type": carburant,
        "limit": 50,
        "lang": "fr",
    }

    headers = {
        "Authorization": (
            f"Bearer {NAKORDONI_API_KEY}"
        ),
        "Accept": "application/json",
    }

    response = None

    for tentative in range(3):

        _attendre_rate_limit()

        response = requests.get(
            API_URL,
            params=params,
            headers=headers,
            timeout=15,
        )

        # Trop de requêtes : on patiente puis on réessaie
        if response.status_code == 429 and tentative < 2:

            try:
                pause = float(
                    response.headers.get("Retry-After", 1.5)
                )
            except (TypeError, ValueError):
                pause = 1.5

            time.sleep(min(max(pause, 1.0), 5.0))
            continue

        break

    response.raise_for_status()

    data = response.json()

    # --------------------------------------------------------
    # EXTRACTION DES STATIONS
    # --------------------------------------------------------

    if isinstance(data, dict):

        data = (
            data.get("data")
            or data.get("stations")
            or data.get("results")
            or data.get("items")
            or []
        )

        if isinstance(data, dict):

            data = (
                data.get("stations")
                or data.get("results")
                or data.get("items")
                or []
            )

    if not isinstance(data, list):
        return []

    return data


# ============================================================
# NORMALISATION
# ============================================================

def normaliser_station(
    station,
    carburant="e10",
    route_points=None,
    origine=None,
):

    coordonnees = obtenir_coordonnees(
        station
    )

    if not coordonnees:
        return None

    latitude, longitude = coordonnees

    prix = obtenir_prix(
        station,
        carburant
    )

    # Pas de prix = on ne garde pas la station
    if prix is None:
        return None

    # --------------------------------------------------------
    # DISTANCE PAR RAPPORT AU TRAJET
    # --------------------------------------------------------

    if route_points:

        distance_route = min(

            distance_km(
                latitude,
                longitude,
                lat,
                lon,
            )

            for lat, lon in route_points
        )

        if distance_route > ROUTE_RADIUS_KM:
            return None

        distance = distance_route

    # --------------------------------------------------------
    # DISTANCE PAR RAPPORT A L'UTILISATEUR
    # --------------------------------------------------------

    else:

        if origine:

            distance = distance_km(
                latitude,
                longitude,
                origine[0],
                origine[1],
            )

        else:

            distance = 0

    # --------------------------------------------------------
    # IDENTIFIANT
    # --------------------------------------------------------

    identifiant = (
        station.get("id")
        or station.get("station_id")
        or station.get("station_ref")
        or f"{latitude:.6f},{longitude:.6f}"
    )

    return {

        "id": str(
            identifiant
        ),

        "name": obtenir_nom(
            station
        ),

        "address": obtenir_adresse(
            station
        ),

        "country": obtenir_pays(
            station
        ),

        "latitude": latitude,

        "longitude": longitude,

        "price": prix,

        "distance_km": distance,
    }


# ============================================================
# DOUBLONS
# ============================================================

def supprimer_doublons(stations):

    resultat = {}

    for station in stations:

        identifiant = station["id"]

        ancienne = resultat.get(
            identifiant
        )

        if (
            ancienne is None

            or station["price"]
            < ancienne["price"]

            or (
                station["price"]
                == ancienne["price"]

                and station["distance_km"]
                < ancienne["distance_km"]
            )
        ):

            resultat[
                identifiant
            ] = station

    return list(
        resultat.values()
    )


# ============================================================
# RECHERCHE GENERALE /ESSENCE
# ============================================================

def _points_de_recherche(latitude, longitude, rayon_km):
    """
    Renvoie une liste de (lat, lon, rayon_api_km).

    2 km, 5 km : 1 requête (rayon API 5)
    10 km      : 7 requêtes (centre + 6 points à 7,5 km, rayon API 5)
    50 km      : 9 requêtes (centre + 8 points à 20 km, rayon API 25)
    """

    cos_lat = max(
        math.cos(math.radians(latitude)),
        0.2,
    )

    if rayon_km <= 5:

        return [
            (latitude, longitude, API_RADIUS_PETIT_KM)
        ]

    if rayon_km <= 10:

        points = [
            (latitude, longitude, API_RADIUS_PETIT_KM)
        ]

        distance = 7.5

        for i in range(6):

            angle = math.radians(60 * i)

            points.append(
                (
                    latitude
                    + (distance * math.cos(angle)) / 111,

                    longitude
                    + (distance * math.sin(angle))
                    / (111 * cos_lat),

                    API_RADIUS_PETIT_KM,
                )
            )

        return points

    # 50 km : même grille que l'ancienne version qui fonctionnait
    points = [
        (latitude, longitude, SEARCH_RADIUS_KM)
    ]

    delta_lat = 20 / 111
    delta_lon = 20 / (111 * cos_lat)

    offsets = [

        (delta_lat, 0),
        (-delta_lat, 0),

        (0, delta_lon),
        (0, -delta_lon),

        (delta_lat, delta_lon),
        (delta_lat, -delta_lon),

        (-delta_lat, delta_lon),
        (-delta_lat, -delta_lon),
    ]

    for dlat, dlon in offsets:

        points.append(
            (
                latitude + dlat,
                longitude + dlon,
                SEARCH_RADIUS_KM,
            )
        )

    return points


def rechercher_stations(
    latitude,
    longitude,
    carburant="e10",
    rayon_km=50,
):

    if rayon_km not in RAYONS_DISPONIBLES:
        rayon_km = 50

    points = _points_de_recherche(
        latitude,
        longitude,
        rayon_km,
    )

    stations_brutes = []

    # Requêtes envoyées une par une : le limiteur de
    # appeler_nakordoni() garantit <= 2 requêtes/seconde.
    for lat, lon, rayon_api in points:

        try:

            stations_brutes.extend(
                appeler_nakordoni(
                    lat,
                    lon,
                    rayon_api,
                    carburant,
                )
            )

        except Exception as exc:

            print(
                "[Nakordoni /essence] "
                f"Erreur : {exc}"
            )

    stations = []

    for station in stations_brutes:

        station_normalisee = (
            normaliser_station(
                station,
                carburant,
                origine=(
                    latitude,
                    longitude,
                ),
            )
        )

        # Filtre de distance fait localement
        if (
            station_normalisee
            and station_normalisee["distance_km"] <= rayon_km
        ):

            stations.append(
                station_normalisee
            )

    stations = supprimer_doublons(
        stations
    )

    # Prix puis distance
    stations.sort(
        key=lambda station: (
            station["price"],
            station["distance_km"],
        )
    )

    return stations[:TOP_N]


# ============================================================
# AFFICHAGE /ESSENCE
# ============================================================

def afficher_stations(
    latitude,
    longitude,
    carburant="e10",
    rayon_km=50,
):

    try:

        stations = rechercher_stations(
            latitude,
            longitude,
            carburant,
            rayon_km,
        )

    except RuntimeError as erreur:

        return f"❌ {erreur}"

    except requests.RequestException as erreur:

        return (
            "❌ Erreur de connexion à Nakordoni.\n\n"
            f"{erreur}"
        )

    except Exception as erreur:

        return (
            "❌ Erreur pendant la recherche "
            f"des stations : {erreur}"
        )

    if not stations:

        return (
            "⛽ **Aucune station avec un prix "
            f"disponible dans un rayon de {rayon_km} km.**"
        )

    message = [

        f"⛽ **Meilleures stations dans un rayon de {rayon_km} km**",

        "",

        "🇫🇷 France · 🇧🇪 Belgique · 🇱🇺 Luxembourg",

        "💧 SP95-E10",

        "",
    ]

    emojis_pays = {

        "FR": "🇫🇷",

        "BE": "🇧🇪",

        "LU": "🇱🇺",
    }

    for numero, station in enumerate(
        stations,
        start=1,
    ):

        pays = emojis_pays.get(
            station["country"],
            "🌍",
        )

        lat = station["latitude"]
        lon = station["longitude"]

        google_maps = (
            "https://www.google.com/maps/search/"
            f"?api=1&query={lat},{lon}"
        )

        waze = (
            "https://waze.com/ul"
            f"?ll={lat},{lon}&navigate=yes"
        )

        message.extend(
            [

                f"**{numero}. {pays} "
                f"{station['name']}**",

                f"💶 **{station['price']:.3f} €/L**",

                f"📍 {station['distance_km']:.1f} km",

                (
                    f"🏠 {station['address']}"
                    if station["address"]
                    else "🏠 Adresse indisponible"
                ),

                (
                    f"🗺️ [Google Maps]({google_maps}) · "
                    f"[Waze]({waze})"
                ),

                "",
            ]
        )

    return "\n".join(
        message
    )


# ============================================================
# POINTS DE RECHERCHE SUR LE TRAJET
# ============================================================

def _points_de_recherche_sur_route(
    route_points,
    intervalle_km=5,
):

    """
    Crée un point de recherche environ tous les 5 km.

    On interpole entre les points OSRM afin d'éviter
    les trous lorsque deux points de la géométrie sont
    éloignés.
    """

    if not route_points:
        return []

    points = [
        route_points[0]
    ]

    restant = float(
        intervalle_km
    )

    for i in range(
        1,
        len(route_points)
    ):

        lat1, lon1 = (
            route_points[i - 1]
        )

        lat2, lon2 = (
            route_points[i]
        )

        segment = distance_km(
            lat1,
            lon1,
            lat2,
            lon2,
        )

        if segment <= 0:
            continue

        while restant <= segment:

            ratio = (
                restant
                / segment
            )

            lat = (
                lat1
                + (
                    lat2 - lat1
                )
                * ratio
            )

            lon = (
                lon1
                + (
                    lon2 - lon1
                )
                * ratio
            )

            points.append(
                (
                    lat,
                    lon,
                )
            )

            restant += (
                intervalle_km
            )

        restant -= segment

    # Toujours ajouter l'arrivée
    if distance_km(
        points[-1][0],
        points[-1][1],
        route_points[-1][0],
        route_points[-1][1],
    ) > 0.5:

        points.append(
            route_points[-1]
        )

    return points


# ============================================================
# RECHERCHE SUR LE TRAJET
# ============================================================

def rechercher_stations_sur_route(
    route_points,
    carburant="e10",
):

    if not route_points:
        return []

    points_recherche = (
        _points_de_recherche_sur_route(
            route_points,
            intervalle_km=5,
        )
    )

    print(
        "[Essence trajet] "
        f"{len(route_points)} points route -> "
        f"{len(points_recherche)} recherches"
    )

    stations_brutes = []

    # Seulement 3 requêtes simultanées
    # pour éviter les problèmes de rate limit.
    with ThreadPoolExecutor(
        max_workers=3
    ) as executor:

        futures = {

            executor.submit(
                appeler_nakordoni,
                lat,
                lon,
                ROUTE_RADIUS_KM,
                carburant,
            ):
            (
                lat,
                lon,
            )

            for lat, lon in points_recherche
        }

        for future in as_completed(
            futures
        ):

            lat, lon = futures[
                future
            ]

            try:

                resultat = (
                    future.result()
                )

                print(
                    "[Essence trajet] "
                    f"{lat:.4f},{lon:.4f} -> "
                    f"{len(resultat)} stations"
                )

                stations_brutes.extend(
                    resultat
                )

            except Exception as exc:

                print(
                    "[Essence trajet] "
                    f"{lat:.4f},{lon:.4f} "
                    f"ignoré : {exc}"
                )

    print(
        "[Essence trajet] "
        f"{len(stations_brutes)} "
        "résultats bruts"
    )

    stations = []

    for station in stations_brutes:

        station_normalisee = (
            normaliser_station(
                station,
                carburant,
                route_points=route_points,
            )
        )

        if station_normalisee:

            stations.append(
                station_normalisee
            )

    print(
        "[Essence trajet] "
        f"{len(stations)} stations à <= "
        f"{ROUTE_RADIUS_KM} km"
    )

    stations = supprimer_doublons(
        stations
    )

    print(
        "[Essence trajet] "
        f"{len(stations)} après "
        "dédoublonnage"
    )

    # 1. prix le moins cher
    # 2. distance à l'itinéraire
    stations.sort(
        key=lambda station: (
            station["price"],
            station["distance_km"],
        )
    )

    return stations[:TOP_N]


# ============================================================
# AFFICHAGE ESSENCE SUR TRAJET
# ============================================================

def afficher_essence_sur_route(
    route,
    carburant="e10",
):

    try:

        stations = (
            rechercher_stations_sur_route(
                route,
                carburant,
            )
        )

    except RuntimeError as erreur:

        return f"❌ {erreur}"

    except requests.RequestException as erreur:

        return (
            "❌ Impossible de contacter "
            "Nakordoni pour le moment.\n\n"
            f"{erreur}"
        )

    except Exception as erreur:

        return (
            "❌ Erreur pendant la recherche "
            f"des stations : {erreur}"
        )

    if not stations:

        return (
            "⛽ **Aucune station avec prix disponible "
            "à moins de 5 km de ton itinéraire.**"
        )

    message = [

        "⛽ **Essence sur ton trajet**",

        "",

        "🇫🇷 France · 🇧🇪 Belgique · 🇱🇺 Luxembourg",

        "💧 SP95-E10",

        "",
    ]

    emojis_pays = {

        "FR": "🇫🇷",

        "BE": "🇧🇪",

        "LU": "🇱🇺",
    }

    for numero, station in enumerate(
        stations,
        start=1,
    ):

        pays = emojis_pays.get(
            station["country"],
            "🌍",
        )

        lat = station["latitude"]
        lon = station["longitude"]

        google_maps = (
            "https://www.google.com/maps/search/"
            f"?api=1&query={lat},{lon}"
        )

        waze = (
            "https://waze.com/ul"
            f"?ll={lat},{lon}&navigate=yes"
        )

        message.extend(
            [

                f"**{numero}. {pays} "
                f"{station['name']}**",

                f"💶 **{station['price']:.3f} €/L**",

                (
                    f"📍 {station['distance_km']:.1f} km "
                    "de l'itinéraire"
                ),

                (
                    f"🏠 {station['address']}"
                    if station["address"]
                    else "🏠 Adresse indisponible"
                ),

                (
                    f"🗺️ [Google Maps]({google_maps}) · "
                    f"[Waze]({waze})"
                ),

                "",
            ]
        )

    return "\n".join(
        message
    )