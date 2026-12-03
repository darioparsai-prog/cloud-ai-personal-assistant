import requests

import storage

STATE_FILE = "route_state.json"


def _charger_etat():
    return storage.charger(STATE_FILE, {})


def enregistrer_position(chat_id, latitude, longitude):
    with storage.transaction(STATE_FILE, {}) as etat:
        etat.setdefault("positions", {})[str(chat_id)] = {
            "latitude": float(latitude),
            "longitude": float(longitude),
        }


def obtenir_position(chat_id):
    position = _charger_etat().get("positions", {}).get(str(chat_id))
    if not position:
        return None
    return float(position["latitude"]), float(position["longitude"])


def _geocoder_destination(destination):
    response = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": destination, "format": "json", "limit": 1},
        headers={"User-Agent": "personal-agent/1.0"},
        timeout=15,
    )
    response.raise_for_status()
    resultats = response.json()
    if not resultats:
        raise ValueError(f"Destination introuvable : {destination}")
    return float(resultats[0]["lat"]), float(resultats[0]["lon"])


def calculer_route(latitude, longitude, destination):
    destination_lat, destination_lon = _geocoder_destination(destination)

    response = requests.get(
        "https://router.project-osrm.org/route/v1/driving/"
        f"{longitude},{latitude};{destination_lon},{destination_lat}",
        params={"overview": "full", "geometries": "geojson"},
        timeout=30,
    )
    response.raise_for_status()
    data = response.json()

    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("Impossible de calculer l'itinéraire.")

    return [
        (float(lat), float(lon))
        for lon, lat in data["routes"][0]["geometry"]["coordinates"]
    ]


def enregistrer_route(chat_id, destination, route):
    with storage.transaction(STATE_FILE, {}) as etat:
        etat.setdefault("routes", {})[str(chat_id)] = {
            "destination": destination,
            "route": route,
        }


def obtenir_route(chat_id):
    return _charger_etat().get("routes", {}).get(str(chat_id))
