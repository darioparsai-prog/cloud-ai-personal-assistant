import math
import threading
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    TimeoutError as FuturesTimeout,
    as_completed,
)

import requests


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
OVERPASS_URLS = [
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]
USER_AGENT = "assistant-perso/1.0"

# Timeout côté serveur Overpass et côté client (secondes)
OVERPASS_TIMEOUT_S = 10
HTTP_TIMEOUT_S = 12

# Si Overpass n'a rien répondu au bout de ce délai, on passe au plan B
OVERPASS_DEADLINE_S = 9

# Les parkings ne bougent pas : on garde les résultats en mémoire
CACHE_DUREE_S = 15 * 60

# Connexion réutilisée entre les requêtes (évite de refaire le handshake HTTPS)
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT})

_cache = {}
_cache_lock = threading.Lock()


# ============================================================
# CACHE
# ============================================================

def _cache_get(cle):
    with _cache_lock:
        entree = _cache.get(cle)

        if entree and time.monotonic() - entree[0] < CACHE_DUREE_S:
            return entree[1]

        _cache.pop(cle, None)

    return None


def _cache_set(cle, valeur):
    with _cache_lock:
        # Évite que le cache grossisse indéfiniment
        if len(_cache) > 200:
            _cache.clear()

        _cache[cle] = (time.monotonic(), valeur)


# ============================================================
# GÉOCODAGE
# ============================================================

def geocoder_destination(destination):
    cle = ("geo", destination.strip().lower())
    en_cache = _cache_get(cle)

    if en_cache:
        return en_cache

    response = _session.get(
        NOMINATIM_URL,
        params={
            "q": destination,
            "format": "json",
            "limit": 1,
        },
        timeout=HTTP_TIMEOUT_S,
    )
    response.raise_for_status()

    resultats = response.json()

    if not resultats:
        raise ValueError(f"Destination introuvable : {destination}")

    resultat = (
        float(resultats[0]["lat"]),
        float(resultats[0]["lon"]),
        resultats[0].get("display_name", destination),
    )

    _cache_set(cle, resultat)

    return resultat


# ============================================================
# DISTANCE
# ============================================================

def _distance_km(lat1, lon1, lat2, lon2):
    rayon_terre = 6371.0

    lat1 = math.radians(lat1)
    lon1 = math.radians(lon1)
    lat2 = math.radians(lat2)
    lon2 = math.radians(lon2)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    )

    return rayon_terre * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _coordonnees_element(element):
    if element.get("type") == "node":
        return element.get("lat"), element.get("lon")

    center = element.get("center", {})
    return center.get("lat"), center.get("lon")


# ============================================================
# OVERPASS
# ============================================================

def _interroger_un_serveur(url, requete):
    response = _session.post(
        url,
        data=requete,
        timeout=HTTP_TIMEOUT_S,
    )
    response.raise_for_status()

    return response.json()


def _interroger_overpass(requete):
    """
    Interroge les 3 serveurs EN PARALLÈLE et garde la première
    réponse valide. Avant : un serveur après l'autre, avec jusqu'à
    20 s d'attente par serveur en cas de panne.
    """

    executor = ThreadPoolExecutor(max_workers=len(OVERPASS_URLS))
    derniere_erreur = None

    try:
        futures = [
            executor.submit(_interroger_un_serveur, url, requete)
            for url in OVERPASS_URLS
        ]

        for future in as_completed(futures, timeout=OVERPASS_DEADLINE_S):
            try:
                data = future.result()
            except (requests.RequestException, ValueError) as exc:
                derniere_erreur = exc
                continue

            # Overpass répond parfois 200 avec une remarque d'erreur
            # (« Query timed out », « out of memory ») et aucun résultat.
            if not data.get("elements") and data.get("remark"):
                derniere_erreur = RuntimeError(data["remark"])
                continue

            return data

    except FuturesTimeout as exc:
        derniere_erreur = exc

    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    raise RuntimeError(
        "Les serveurs de recherche de parkings sont temporairement indisponibles."
    ) from derniere_erreur


def _construire_parking(lat, lon, tags, latitude, longitude):
    access = tags.get("access")

    # On écarte les parkings privés / interdits d'accès
    if access in ("private", "no"):
        return None

    nom = (
        tags.get("name")
        or tags.get("official_name")
        or tags.get("operator")
        or "Parking"
    )

    return {
        "nom": nom,
        "latitude": float(lat),
        "longitude": float(lon),
        "distance_km": _distance_km(latitude, longitude, lat, lon),
        "capacite": tags.get("capacity"),
        "access": access,
        "fee": tags.get("fee"),
    }


def _dedoublonner_et_trier(parkings):
    vus = set()
    resultat = []

    for parking in parkings:
        cle = (
            round(parking["latitude"], 5),
            round(parking["longitude"], 5),
            parking["nom"],
        )

        if cle in vus:
            continue

        vus.add(cle)
        resultat.append(parking)

    resultat.sort(key=lambda parking: parking["distance_km"])

    return resultat


def _chercher_overpass(latitude, longitude, rayon_km):
    rayon_metres = int(rayon_km * 1000)

    # Requête volontairement simple (le filtre sur "access" se fait
    # en Python) : c'est ce qui coûte le moins au serveur.
    requete = f"""
    [out:json][timeout:{OVERPASS_TIMEOUT_S}];
    nwr["amenity"="parking"](around:{rayon_metres},{latitude},{longitude});
    out center tags 150;
    """

    data = _interroger_overpass(requete)

    parkings = []

    for element in data.get("elements", []):
        lat, lon = _coordonnees_element(element)

        if lat is None or lon is None:
            continue

        parking = _construire_parking(
            lat,
            lon,
            element.get("tags", {}),
            latitude,
            longitude,
        )

        if parking:
            parkings.append(parking)

    return _dedoublonner_et_trier(parkings)


def _chercher_nominatim(latitude, longitude, rayon_km):
    """
    Plan B quand Overpass est en panne ou surchargé.
    Nominatim (déjà utilisé pour la destination) sait chercher
    « parking » dans une zone.
    """

    cos_lat = max(math.cos(math.radians(latitude)), 0.2)
    dlat = rayon_km / 111
    dlon = rayon_km / (111 * cos_lat)

    response = _session.get(
        NOMINATIM_URL,
        params={
            "q": "parking",
            "format": "jsonv2",
            "limit": 40,
            "bounded": 1,
            "extratags": 1,
            "viewbox": (
                f"{longitude - dlon},{latitude + dlat},"
                f"{longitude + dlon},{latitude - dlat}"
            ),
        },
        timeout=HTTP_TIMEOUT_S,
    )
    response.raise_for_status()

    parkings = []

    for item in response.json():
        if item.get("type") != "parking":
            continue

        try:
            lat = float(item["lat"])
            lon = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue

        tags = dict(item.get("extratags") or {})

        if item.get("name"):
            tags.setdefault("name", item["name"])

        parking = _construire_parking(lat, lon, tags, latitude, longitude)

        if parking and parking["distance_km"] <= rayon_km:
            parkings.append(parking)

    return _dedoublonner_et_trier(parkings)


# Quand Overpass est en panne, on l'ignore un moment (au lieu de
# réattendre le délai complet à chaque recherche).
PAUSE_OVERPASS_S = 120
_overpass_ignore_jusqu_a = 0.0


def _chercher_dans_rayon(latitude, longitude, rayon_km):
    global _overpass_ignore_jusqu_a

    try:
        if time.monotonic() < _overpass_ignore_jusqu_a:
            raise RuntimeError("Overpass ignoré temporairement")

        return _chercher_overpass(latitude, longitude, rayon_km)

    except RuntimeError as exc_overpass:
        if time.monotonic() >= _overpass_ignore_jusqu_a:
            _overpass_ignore_jusqu_a = time.monotonic() + PAUSE_OVERPASS_S

        print(f"[Parking] Overpass indisponible ({exc_overpass.__cause__}), plan B Nominatim")

        try:
            return _chercher_nominatim(latitude, longitude, rayon_km)

        except (requests.RequestException, ValueError) as exc_nominatim:
            raise RuntimeError(
                "Overpass et Nominatim sont indisponibles pour le moment, "
                "réessaie dans quelques minutes."
            ) from exc_nominatim


def rechercher_parkings(latitude, longitude, rayon_km=3, limite=5):
    """
    Recherche progressive : 1 km -> rayon demandé.
    On s'arrête dès qu'on a assez de parkings. Une petite zone est
    beaucoup plus rapide à interroger qu'un rayon de 3 km, et les
    résultats restent les plus proches.
    """

    cle = ("parking", round(latitude, 3), round(longitude, 3), rayon_km, limite)
    en_cache = _cache_get(cle)

    if en_cache is not None:
        return en_cache

    paliers = [r for r in (1,) if r < rayon_km] + [rayon_km]

    parkings = []

    for palier in paliers:
        parkings = _chercher_dans_rayon(latitude, longitude, palier)

        if len(parkings) >= limite:
            break

    resultat = parkings[:limite]

    if resultat:
        _cache_set(cle, resultat)

    return resultat


def rechercher_parkings_autour_destination(destination, rayon_km=3, limite=5):
    latitude, longitude, nom_destination = geocoder_destination(destination)

    parkings = rechercher_parkings(
        latitude,
        longitude,
        rayon_km,
        limite,
    )

    return nom_destination, parkings


def lien_waze(latitude, longitude):
    return (
        "https://www.waze.com/ul"
        f"?ll={latitude},{longitude}&navigate=yes"
    )
