import httpx


def trouver_ville(ville):
    url = "https://geocoding-api.open-meteo.com/v1/search"

    params = {
        "name": ville,
        "count": 1,
        "language": "fr",
        "format": "json"
    }

    response = httpx.get(url, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()

    if "results" not in data or not data["results"]:
        return None

    resultat = data["results"][0]

    return {
        "nom": resultat["name"],
        "latitude": resultat["latitude"],
        "longitude": resultat["longitude"]
    }


def code_meteo(code):

    codes = {
        0: "☀️ Ciel dégagé",
        1: "🌤️ Principalement dégagé",
        2: "⛅ Partiellement nuageux",
        3: "☁️ Couvert",
        45: "🌫️ Brouillard",
        51: "🌦️ Bruine légère",
        53: "🌦️ Bruine",
        55: "🌧️ Forte bruine",
        61: "🌧️ Pluie légère",
        63: "🌧️ Pluie",
        65: "🌧️ Forte pluie",
        71: "🌨️ Neige légère",
        73: "🌨️ Neige",
        75: "❄️ Forte neige",
        80: "🌦️ Averses légères",
        81: "🌦️ Averses",
        82: "🌧️ Fortes averses",
        95: "⛈️ Orage",
        96: "⛈️ Orage avec grêle",
        99: "⛈️ Orage avec forte grêle"
    }

    return codes.get(code, "🌡️ Conditions inconnues")


def obtenir_meteo(ville="Paris"):

    localisation = trouver_ville(ville)

    if localisation is None:
        return f"❌ Ville introuvable : {ville}"

    url = "https://api.open-meteo.com/v1/forecast"

    params = {
        "latitude": localisation["latitude"],
        "longitude": localisation["longitude"],
        "current": "temperature_2m,weather_code",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": 1
    }

    response = httpx.get(url, params=params, timeout=10)
    response.raise_for_status()

    data = response.json()

    current = data["current"]
    daily = data["daily"]

    temperature = current["temperature_2m"]
    max_temp = daily["temperature_2m_max"][0]
    min_temp = daily["temperature_2m_min"][0]
    risque_pluie = daily["precipitation_probability_max"][0]

    message = (
        f"🌤️ **Météo à {localisation['nom']}**\n\n"
        f"{code_meteo(current['weather_code'])} — "
        f"**{temperature:.0f}°C** "
        f"*(max {max_temp:.0f}°C / min {min_temp:.0f}°C)*"
    )

    # On affiche le risque de pluie uniquement s'il est significatif
    if risque_pluie > 20:
        message += f"\n🌧️ Risque de pluie : **{risque_pluie}%**"

    return message