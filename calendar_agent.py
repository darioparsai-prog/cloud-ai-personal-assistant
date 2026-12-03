import os
import threading
from datetime import datetime, timedelta

import horloge
from pdf_calendar import PDF_PATH, get_all_events

# Le PDF n'est relu que s'il a changé. Le verrou garantit qu'un seul thread
# à la fois utilise PyMuPDF (qui n'est pas thread-safe).
_verrou = threading.Lock()
_cache = {"mtime": None, "evenements": []}


def get_events():
    with _verrou:
        mtime = os.path.getmtime(PDF_PATH)
        if _cache["mtime"] != mtime:
            _cache["evenements"] = get_all_events()
            _cache["mtime"] = mtime
        return list(_cache["evenements"])


def get_next_course():
    evenements = get_events()
    maintenant = horloge.maintenant_naif()

    for evenement in evenements:
        if evenement.get("type") != "cours":
            continue

        debut = datetime.fromisoformat(
            evenement["date"] + "T" + evenement["debut"]
        )
        if debut > maintenant:
            return evenement

    return None


def get_courses_for_date(date_recherchee):
    evenements = get_events()
    date_str = date_recherchee.strftime("%Y-%m-%d")

    return [
        evenement
        for evenement in evenements
        if evenement.get("date") == date_str
        and evenement.get("type") == "cours"
    ]


def get_today_courses():
    return get_courses_for_date(horloge.aujourdhui())


def get_tomorrow_courses():
    demain = horloge.aujourdhui() + timedelta(days=1)
    return get_courses_for_date(demain)


def get_week_courses():
    aujourd_hui = horloge.aujourdhui()
    lundi = aujourd_hui - timedelta(days=aujourd_hui.weekday())
    dimanche = lundi + timedelta(days=6)
    evenements = get_events()

    return [
        evenement
        for evenement in evenements
        if evenement.get("type") == "cours"
        and lundi <= datetime.fromisoformat(evenement["date"]).date() <= dimanche
    ]


def get_next_week_courses():
    aujourd_hui = horloge.aujourdhui()
    lundi_suivant = (aujourd_hui - timedelta(days=aujourd_hui.weekday())) + timedelta(days=7)
    dimanche_suivant = lundi_suivant + timedelta(days=6)
    evenements = get_events()

    return [
        evenement
        for evenement in evenements
        if evenement.get("type") == "cours"
        and lundi_suivant <= datetime.fromisoformat(evenement["date"]).date() <= dimanche_suivant
    ]


def search_courses(mot):
    mot = mot.lower()
    evenements = get_events()

    return [
        evenement
        for evenement in evenements
        if evenement.get("type") == "cours"
        and mot in evenement.get("cours", "").lower()
    ]


def formater_cours(cours):
    date_obj = datetime.fromisoformat(cours["date"])
    date_formatee = date_obj.strftime("%d/%m/%Y")

    message = (
        f"📚 {cours['cours']}\n"
        f"📅 {date_formatee}\n"
        f"🕐 {cours['debut']} → {cours['fin']}"
    )

    if cours.get("professeur"):
        message += f"\n👨‍🏫 {cours['professeur']}"

    return message


def afficher_prochain_cours():
    prochain = get_next_course()
    if prochain is None:
        return "📚 Aucun prochain cours trouvé."
    return "📚 **Prochain cours**\n\n" + formater_cours(prochain)


def afficher_cours_du_jour():
    cours = get_today_courses()
    if not cours:
        return "📅 Tu n'as pas de cours aujourd'hui."

    message = "📅 **Cours d'aujourd'hui**\n\n"
    for c in cours:
        message += formater_cours(c) + "\n\n"
    return message.rstrip()


def afficher_cours_de_demain():
    cours = get_tomorrow_courses()
    if not cours:
        return "📅 Tu n'as pas de cours demain."

    message = "📅 **Cours de demain**\n\n"
    for c in cours:
        message += formater_cours(c) + "\n\n"
    return message.rstrip()


def afficher_cours_semaine():
    cours = get_week_courses()
    if not cours:
        return "📅 Aucun cours cette semaine."

    message = "📅 **Cours de cette semaine**\n\n"
    date_actuelle = None

    for c in cours:
        if c["date"] != date_actuelle:
            date_actuelle = c["date"]
            date_obj = datetime.fromisoformat(date_actuelle)
            message += f"📆 **{date_obj.strftime('%d/%m/%Y')}**\n"

        message += f"🕐 {c['debut']} → {c['fin']}  {c['cours']}\n"

    return message.rstrip()


def afficher_cours_semaine_prochaine():
    cours = get_next_week_courses()
    if not cours:
        return "🎉 Aucun cours prévu la semaine prochaine !"

    message = "📅 **Cours de la semaine prochaine**\n\n"
    date_actuelle = None

    for c in cours:
        if c["date"] != date_actuelle:
            date_actuelle = c["date"]
            date_obj = datetime.fromisoformat(date_actuelle)
            message += f"📆 **{date_obj.strftime('%d/%m/%Y')}**\n"

        message += f"🕐 {c['debut']} → {c['fin']}  {c['cours']}\n"

    return message.rstrip()


def afficher_recherche(mot):
    cours = search_courses(mot)
    if not cours:
        return f"🔎 Aucun cours trouvé pour : {mot}"

    message = f"🔎 **Résultats pour : {mot}**\n\n"
    for c in cours:
        date_obj = datetime.fromisoformat(c["date"])
        message += (
            f"📅 {date_obj.strftime('%d/%m/%Y')} — {c['debut']} → {c['fin']}\n"
            f"📚 {c['cours']}\n"
            f"👨‍🏫 {c.get('professeur') or 'Non indiqué'}\n\n"
        )

    return message.rstrip()

def get_important_events(limit=5, jours=60):
    """Retourne les prochains événements importants du planning."""
    aujourd_hui = horloge.aujourdhui()
    date_limite = aujourd_hui + timedelta(days=jours)
    priorites = {
        "examen": 0,
        "reunion": 1,
        "evenement": 2,
        "jour_ferie": 3,
    }

    evenements = []
    vus = set()

    for evenement in get_events():
        type_evenement = evenement.get("type")
        if type_evenement not in priorites:
            continue

        try:
            date_evenement = datetime.fromisoformat(evenement["date"]).date()
        except (KeyError, ValueError):
            continue

        if not aujourd_hui <= date_evenement <= date_limite:
            continue

        cle = (
            evenement.get("date"),
            evenement.get("debut"),
            evenement.get("fin"),
            evenement.get("cours"),
            evenement.get("type"),
        )
        if cle in vus:
            continue
        vus.add(cle)
        evenements.append(evenement)

    evenements.sort(key=lambda e: (
        datetime.fromisoformat(e["date"] + "T" + e.get("debut", "00:00")),
        priorites.get(e.get("type"), 99),
    ))

    return evenements[:limit]


def afficher_prochains_evenements_importants(limit=5, jours=60):
    evenements = get_important_events(limit=limit, jours=jours)

    if not evenements:
        return "⭐ **Prochains événements importants**\n\nAucun événement important prévu prochainement."

    labels = {
        "examen": "📝 EXAMEN",
        "reunion": "👥 RÉUNION",
        "evenement": "📌 ÉVÉNEMENT",
        "jour_ferie": "🏖️ JOUR FÉRIÉ",
    }

    message = "⭐ **Prochains événements importants**\n\n"

    for evenement in evenements:
        date_obj = datetime.fromisoformat(evenement["date"])
        label = labels.get(evenement.get("type"), "📌 ÉVÉNEMENT")
        titre = evenement.get("cours") or evenement.get("nom") or "Événement"
        horaire = ""
        if evenement.get("debut") and evenement.get("fin"):
            horaire = f" — {evenement['debut']} → {evenement['fin']}"

        message += (
            f"{label}\n"
            f"📅 {date_obj.strftime('%d/%m/%Y')}{horaire}\n"
            f"➡️ {titre}\n"
        )

        if evenement.get("professeur"):
            message += f"👤 {evenement['professeur']}\n"

        message += "\n"

    return message.rstrip()
