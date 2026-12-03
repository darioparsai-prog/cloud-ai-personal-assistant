import json
import os
from datetime import datetime, date, timedelta
from urllib.parse import quote_plus
from pathlib import Path

import requests
from dotenv import load_dotenv

import horloge
import storage

load_dotenv()

SERPAPI_KEY = os.getenv("SERPAPI_KEY")
API_URL = "https://serpapi.com/search.json"
STATE_FILE = "flights_state.json"
DEPARTURE_ID = "CDG,ORY,BVA"

# Google Flights ne propose pas de vols au-delà d'environ 11 mois
MAX_JOURS_A_L_AVANCE = 330
# Baisse minimale (en €) pour déclencher une alerte
SEUIL_ALERTE = 5

MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin",
        "juil.", "août", "sept.", "oct.", "nov.", "déc."]

# Destinations courantes -> codes IATA (évite un appel autocomplete et les erreurs)
DESTINATIONS = {
    "bangkok": ("BKK,DMK", "Bangkok"),
    "tokyo": ("TYO", "Tokyo"),
    "new york": ("NYC", "New York"),
    "new-york": ("NYC", "New York"),
    "londres": ("LON", "Londres"),
    "london": ("LON", "Londres"),
    "rome": ("ROM", "Rome"),
    "madrid": ("MAD", "Madrid"),
    "barcelone": ("BCN", "Barcelone"),
    "lisbonne": ("LIS", "Lisbonne"),
    "marrakech": ("RAK", "Marrakech"),
    "dubai": ("DXB", "Dubaï"),
    "dubaï": ("DXB", "Dubaï"),
    "singapour": ("SIN", "Singapour"),
    "bali": ("DPS", "Bali"),
    "denpasar": ("DPS", "Bali"),
    "montreal": ("YUL", "Montréal"),
    "montréal": ("YUL", "Montréal"),
    "los angeles": ("LAX", "Los Angeles"),
    "miami": ("MIA", "Miami"),
    "istanbul": ("IST", "Istanbul"),
    "hanoi": ("HAN", "Hanoï"),
    "hanoï": ("HAN", "Hanoï"),
    "saigon": ("SGN", "Hô Chi Minh-Ville"),
    "ho chi minh": ("SGN", "Hô Chi Minh-Ville"),
    "phuket": ("HKT", "Phuket"),
    "seoul": ("SEL", "Séoul"),
    "séoul": ("SEL", "Séoul"),
}


class AucunResultat(RuntimeError):
    pass


def _texte_filtres(max_escales=None, max_duree=None):
    """Ex : « 1 escale max · 15h00 max ». Vide si aucun filtre."""
    morceaux = []
    if max_escales is not None:
        morceaux.append("Direct uniquement" if max_escales == 0 else f"{max_escales} escale{'s' if max_escales > 1 else ''} max")
    if max_duree is not None:
        morceaux.append(f"{_duree(max_duree)} max")
    return " · ".join(morceaux)


def _ligne_filtres(suivi):
    texte = _texte_filtres(suivi.get("max_escales"), suivi.get("max_duree"))
    return f"🎚️ {texte}\n" if texte else ""


def _appliquer_filtres(data, max_escales=None, max_duree=None):
    """Ne garde que les vols respectant les limites (SerpApi filtre déjà, on revérifie)."""
    def ok(option):
        flights = option.get("flights") or []
        if not flights:
            return False
        if max_escales is not None and len(flights) - 1 > max_escales:
            return False
        if max_duree is not None:
            duree = option.get("total_duration") or sum(f.get("duration", 0) for f in flights)
            if duree > max_duree:
                return False
        return True

    data = dict(data)
    for cle in ("best_flights", "other_flights"):
        data[cle] = [o for o in (data.get(cle) or []) if ok(o)]
    return data


# ---------- utilitaires ----------

def _load_state():
    return storage.charger(STATE_FILE, {})


def _md(text):
    """Échappe les caractères spéciaux du Markdown Telegram (legacy)."""
    for ch in ("_", "*", "`", "["):
        text = str(text).replace(ch, "\\" + ch)
    return text


def _date_courte(iso):
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
        return f"{d.day} {MOIS[d.month - 1]}"
    except (TypeError, ValueError):
        return str(iso)


def _periode(outbound, return_date):
    txt = _date_courte(outbound)
    return txt + (f" → {_date_courte(return_date)}" if return_date else " (aller simple)")


def _prix(p):
    try:
        p = float(p)
        return str(int(p)) if p == int(p) else f"{p:.2f}"
    except (TypeError, ValueError):
        return str(p)


def _duree(minutes):
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return "?"
    return f"{minutes // 60}h{minutes % 60:02d}"


def _escales(n):
    return "Direct" if n == 0 else f"{n} escale" + ("s" if n > 1 else "")


def verifier_dates(outbound_date, return_date=None):
    """Lève ValueError avec un message clair si les dates sont inutilisables."""
    today = horloge.aujourdhui()
    limite = today + timedelta(days=MAX_JOURS_A_L_AVANCE)
    out = date.fromisoformat(outbound_date)
    if out < today:
        raise ValueError("La date d'aller est déjà passée.")
    if out > limite:
        raise ValueError("Date d'aller trop lointaine : Google Flights ne propose pas de vols au-delà d'environ 11 mois.")
    if return_date:
        ret = date.fromisoformat(return_date)
        if ret <= out:
            raise ValueError("La date de retour doit être après la date d'aller.")
        if ret > limite:
            raise ValueError(
                "Date de retour trop lointaine : Google Flights ne propose pas de vols au-delà d'environ 11 mois "
                f"(limite actuelle : {limite.strftime('%d/%m/%Y')}). Vérifie l'année ou le mois du retour."
            )


# ---------- SerpApi ----------

def _api(params):
    if not SERPAPI_KEY:
        raise RuntimeError("SERPAPI_KEY est absent du fichier .env.")
    params = dict(params)
    params.update({"engine": "google_flights", "api_key": SERPAPI_KEY, "currency": "EUR", "hl": "fr", "gl": "fr"})
    r = requests.get(API_URL, params=params, timeout=60)
    try:
        data = r.json()
    except ValueError:
        r.raise_for_status()
        raise RuntimeError("Réponse SerpApi illisible.")
    if data.get("error"):
        msg = str(data["error"])
        if "hasn't returned any results" in msg or "no results" in msg.lower():
            raise AucunResultat(msg)
        raise RuntimeError(msg)
    r.raise_for_status()
    if not (data.get("best_flights") or data.get("other_flights")):
        raise AucunResultat("Aucun vol dans la réponse.")
    return data


def _autocomplete(destination):
    """Retourne (arrival_id, nom_affiché)."""
    key = destination.strip().lower()
    if key in DESTINATIONS:
        return DESTINATIONS[key]
    # Code IATA saisi directement (ex: BKK, CDG)
    if len(destination.strip()) == 3 and destination.strip().isalpha():
        code = destination.strip().upper()
        return code, code
    if not SERPAPI_KEY:
        raise RuntimeError("SERPAPI_KEY est absent du fichier .env.")
    params = {"engine": "google_flights_autocomplete", "q": destination, "api_key": SERPAPI_KEY, "hl": "fr", "gl": "fr"}
    r = requests.get(API_URL, params=params, timeout=20)
    r.raise_for_status()
    data = r.json()
    for item in (data.get("suggestions") or data.get("results") or []):
        name = item.get("name") or item.get("title") or destination
        airports = [a.get("id") for a in (item.get("airports") or []) if a.get("id")]
        if airports:
            return ",".join(airports[:3]), name
        ident = item.get("id") or item.get("value")
        if ident:
            return ident, name
    raise RuntimeError(f"Destination « {destination} » introuvable. Essaie avec le code aéroport (ex : BKK).")


def google_flights_url(destination, outbound_date, return_date=None, data=None):
    """Lien Google Flights : celui renvoyé par SerpApi si disponible, sinon construit à la main."""
    if data:
        url = (data.get("search_metadata") or {}).get("google_flights_url")
        if url:
            return url
    query = f"Flights from Paris to {destination} on {outbound_date}"
    if return_date:
        query += f" returning {return_date}"
    return "https://www.google.com/travel/flights?q=" + quote_plus(query)


def rechercher_vols(destination, outbound_date, return_date=None, deep_search=False, arrival_id=None,
                    max_escales=None, max_duree=None):
    """max_escales : 0, 1 ou 2 (None = peu importe). max_duree : durée totale max en minutes."""
    verifier_dates(outbound_date, return_date)
    if max_escales is not None and not 0 <= max_escales <= 2:
        raise ValueError("Nombre d'escales maximum : 0, 1 ou 2.")
    if max_duree is not None and max_duree < 60:
        raise ValueError("Durée maximum trop courte.")
    if arrival_id:
        destination_name = destination
    else:
        arrival_id, destination_name = _autocomplete(destination)

    # Plan A rapide, puis plans B si Google ne renvoie rien
    tentatives = [(DEPARTURE_ID, False), (DEPARTURE_ID, True), ("CDG", True)]
    if max_escales is not None or max_duree is not None:
        tentatives = tentatives[:2]  # filtres = souvent « vraiment aucun vol » : on ménage le quota SerpApi
    derniere = None
    for departure, deep in tentatives:
        params = {
            "departure_id": departure,
            "arrival_id": arrival_id,
            "outbound_date": outbound_date,
            "type": "1" if return_date else "2",
            "deep_search": str(deep).lower(),
        }
        if return_date:
            params["return_date"] = return_date
        if max_escales is not None:
            params["stops"] = str(max_escales + 1)   # SerpApi : 1 = direct, 2 = ≤1 escale, 3 = ≤2 escales
        if max_duree is not None:
            params["max_duration"] = str(int(max_duree))
        try:
            data = _appliquer_filtres(_api(params), max_escales, max_duree)
            if not (data.get("best_flights") or data.get("other_flights")):
                raise AucunResultat("Aucun vol ne respecte les filtres.")
            return data, destination_name, arrival_id
        except AucunResultat as e:
            derniere = e
    filtres = _texte_filtres(max_escales, max_duree)
    raise RuntimeError(
        f"Google Flights ne renvoie aucun vol pour Paris → {destination_name} sur ces dates"
        + (f" avec tes filtres ({filtres}). Assouplis-les ou vérifie les dates" if filtres else ". Vérifie les dates")
        + f" (détail : {derniere})"
    )


# ---------- analyse ----------

def _flight_from_option(option):
    flights = option.get("flights") or []
    if not flights:
        return None
    first, last = flights[0], flights[-1]
    return {
        "airline": first.get("airline", "Inconnue"),
        "departure": first.get("departure_airport", {}).get("time", ""),
        "arrival": last.get("arrival_airport", {}).get("time", ""),
        "duration": option.get("total_duration") or sum(f.get("duration", 0) for f in flights),
        "stops": max(0, len(flights) - 1),
        "price": option.get("price"),
        "booking_token": option.get("booking_token"),
    }


def _price_insight(data):
    pi = data.get("price_insights") or {}
    return {
        "lowest_price": pi.get("lowest_price"),
        "typical_price_range": pi.get("typical_price_range"),
        "price_level": pi.get("price_level"),
    }


def analyser_prix(current_price, history, insight=None):
    prices = [float(x["price"]) for x in history if x.get("price") is not None]
    if current_price is None:
        if not prices:
            return {"score": "inconnu", "average": None, "best": None, "variation": None}
        avg = round(sum(prices) / len(prices), 2)
        return {"score": "inconnu", "average": avg, "best": min(prices), "variation": None}
    current_price = float(current_price)
    prices.append(current_price)
    avg = round(sum(prices) / len(prices), 2)
    best = min(prices)
    variation = round(current_price - prices[0], 2)
    if len(prices) < 3:
        score = "🟡 Pas encore assez de relevés pour juger"
    elif current_price <= avg * 0.90:
        score = "🟢 Très bon prix"
    elif current_price <= avg * 0.97:
        score = "🟢 Bon prix"
    elif current_price <= avg * 1.08:
        score = "🟡 Prix normal"
    else:
        score = "🔴 Prix élevé"
    if insight and insight.get("lowest_price"):
        try:
            if current_price <= float(insight["lowest_price"]):
                score = "🔥 Prix le plus bas signalé"
        except (TypeError, ValueError):
            pass
    return {"score": score, "average": avg, "best": best, "variation": variation}


def format_results(data, destination_name, outbound_date, return_date=None, limit=5, max_escales=None, max_duree=None):
    options = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    results = []
    seen = set()
    for option in options:
        item = _flight_from_option(option)
        if not item or item["price"] is None:
            continue
        key = (item["airline"], item["departure"], item["price"])
        if key in seen:
            continue
        seen.add(key)
        results.append(item)
    results.sort(key=lambda x: (float(x["price"]), x["duration"] or 9999))
    results = results[:limit]

    lines = [f"✈️ *Paris → {_md(destination_name)}*", "", f"📅 {_periode(outbound_date, return_date)}", ""]
    filtres = _texte_filtres(max_escales, max_duree)
    if filtres:
        lines[3:3] = [f"🎚️ {filtres}"]
    if not results:
        lines.append("❌ Aucun vol trouvé.")
        return "\n".join(lines), results

    best = results[0]
    lines += [
        "🥇 *Meilleur prix*",
        f"💶 *{_prix(best['price'])} €*",
        "",
        f"✈️ Compagnie : {_md(best['airline'])}",
        f"🕐 Durée : {_duree(best['duration'])}",
        f"🔄 {_escales(best['stops'])}",
    ]
    if len(results) > 1:
        lines += ["", "*Autres options*"]
        for x in results[1:]:
            lines.append(f"• *{_prix(x['price'])} €* — {_md(x['airline'])} · {_duree(x['duration'])} · {_escales(x['stops']).lower()}")
    return "\n".join(lines), results


# ---------- suivis ----------

def ajouter_suivi(chat_id, destination, outbound_date, return_date=None, arrival_id=None, price=None,
                  max_escales=None, max_duree=None):
    now = horloge.maintenant().isoformat()
    suivi = {
        "id": horloge.maintenant().strftime("%Y%m%d%H%M%S%f"),
        "destination": destination,
        "arrival_id": arrival_id,
        "outbound_date": outbound_date,
        "return_date": return_date,
        "created_at": now,
        "history": [{"checked_at": now, "price": price}] if price is not None else [],
        "initial_price": price,
        "last_price": price,
        "best_price": price,
        "max_escales": max_escales,
        "max_duree": max_duree,
    }
    with storage.transaction(STATE_FILE, {}) as state:
        state.setdefault(str(chat_id), []).append(suivi)
    return suivi


def supprimer_suivi(chat_id, suivi_id):
    with storage.transaction(STATE_FILE, {}) as state:
        key = str(chat_id)
        state[key] = [x for x in state.get(key, []) if x.get("id") != suivi_id]


def obtenir_suivis(chat_id=None):
    state = _load_state()
    if chat_id is None:
        return [(cid, x) for cid, suivis in state.items() for x in suivis]
    return state.get(str(chat_id), [])


def actualiser_suivi(suivi):
    # Vol déjà parti : plus rien à suivre
    try:
        if date.fromisoformat(suivi["outbound_date"]) < horloge.aujourdhui():
            return None
    except (KeyError, ValueError):
        return None

    data, destination_name, _ = rechercher_vols(
        suivi["destination"], suivi["outbound_date"], suivi.get("return_date"),
        arrival_id=suivi.get("arrival_id"),
        max_escales=suivi.get("max_escales"), max_duree=suivi.get("max_duree"),
    )
    options = (data.get("best_flights") or []) + (data.get("other_flights") or [])
    prices = [o.get("price") for o in options if o.get("price") is not None]
    if not prices:
        return None
    current = min(prices)
    now = horloge.maintenant().isoformat()
    previous = suivi.get("last_price")
    historique = list(suivi.setdefault("history", []))
    suivi["history"].append({"checked_at": now, "price": current})
    suivi["last_price"] = current
    suivi["best_price"] = min(current, suivi.get("best_price") or current)
    if suivi.get("initial_price") is None:
        suivi["initial_price"] = current
    insight = _price_insight(data)
    analysis = analyser_prix(current, historique, insight)
    analysis["destination_name"] = destination_name
    analysis["price_insight"] = insight
    analysis["previous"] = previous
    analysis["url"] = google_flights_url(destination_name, suivi["outbound_date"], suivi.get("return_date"), data)
    return analysis


def sauvegarder_suivi(chat_id, suivi):
    """Remplace le suivi (même id) ; ne ressuscite pas un suivi supprimé entre-temps."""
    with storage.transaction(STATE_FILE, {}) as state:
        liste = state.get(str(chat_id), [])
        for i, item in enumerate(liste):
            if item.get("id") == suivi.get("id"):
                liste[i] = suivi
                break


def _periode_courte(suivi):
    def f(iso):
        try:
            return datetime.strptime(iso, "%Y-%m-%d").strftime("%d/%m")
        except (TypeError, ValueError):
            return str(iso)
    txt = f(suivi["outbound_date"])
    return txt + (f" → {f(suivi['return_date'])}" if suivi.get("return_date") else "")


def message_suivi(suivi):
    """Message envoyé à la création d'un suivi."""
    p = suivi.get("last_price")
    return (
        f"✈️ *{_md(suivi['destination'])}*\n{_periode_courte(suivi)}\n{_ligne_filtres(suivi)}\n"
        f"Prix initial : *{_prix(suivi.get('initial_price', p))} €*\n"
        f"Meilleur prix : *{_prix(suivi.get('best_price', p))} €*\n"
        f"Dernier prix : *{_prix(p)} €*\n\n"
        f"📊 *Suivi activé*\n🆔 `{suivi['id']}`\n\n"
        "Je vérifierai automatiquement le prix toutes les 24 h et je t'alerterai en cas de baisse."
    )


def formater_suivis(suivis):
    lignes = ["✈️ *Mes suivis de vols*"]
    for i, s in enumerate(suivis, 1):
        hist = s.get("history") or []
        prix = [float(x["price"]) for x in hist if x.get("price") is not None]
        last = s.get("last_price")
        bloc = [f"*{i}. Paris → {_md(s['destination'])}*", f"📅 {_periode(s['outbound_date'], s.get('return_date'))}"]
        filtres = _texte_filtres(s.get("max_escales"), s.get("max_duree"))
        if filtres:
            bloc.append(f"🎚️ {filtres}")
        if last is not None:
            analyse = analyser_prix(last, hist[:-1] if hist else [])
            initial = s.get("initial_price", prix[0] if prix else last)
            bloc.append(f"💶 Dernier : *{_prix(last)} €* · Initial : {_prix(initial)} € · Meilleur : {_prix(s.get('best_price', last))} €")
            if analyse.get("average") is not None:
                bloc.append(f"📊 Moyenne observée : {_prix(analyse['average'])} € ({len(prix)} relevé{'s' if len(prix) > 1 else ''})")
            bloc.append(analyse["score"])
        bloc.append(f"🆔 `{s['id']}`")
        lignes.append("\n".join(bloc))
    return "\n\n".join(lignes)


def message_alerte(suivi, analysis):
    current = suivi.get("last_price")
    previous = analysis.get("previous")
    if current is None or previous is None or float(current) >= float(previous):
        return None
    drop = round(float(previous) - float(current), 2)
    if drop < SEUIL_ALERTE:
        return None
    avg = analysis.get("average")
    dest = _md(analysis.get("destination_name", suivi["destination"]))
    return (
        f"🚨 *BAISSE DE PRIX*\n\n✈️ Paris → {dest}\n"
        f"📅 {_periode_courte(suivi)}\n{_ligne_filtres(suivi)}\n"
        f"Ancien prix : {_prix(previous)} €\n"
        f"Nouveau prix : *{_prix(current)} €*\n\n"
        f"💰 Économie : *{_prix(drop)} €*\n"
        + (f"📊 Moyenne observée : {_prix(avg)} €\n" if avg else "")
        + f"\n{analysis.get('score', 'Prix analysé')}"
    )
