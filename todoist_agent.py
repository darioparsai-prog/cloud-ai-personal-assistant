import os
from datetime import date, timedelta
from dotenv import load_dotenv
from todoist_api_python.api import TodoistAPI

import horloge

load_dotenv()

TOKEN = os.getenv("TODOIST_API_TOKEN")
if not TOKEN:
    raise ValueError("TODOIST_API_TOKEN est introuvable dans le fichier .env")

api = TodoistAPI(TOKEN)


def get_tasks():
    tasks = []
    pages = api.get_tasks()
    for page in pages:
        tasks.extend(page)
    return tasks


def get_task_date(task):
    if not task.due:
        return None
    try:
        valeur = task.due.date
        if isinstance(valeur, date):
            return valeur
        return date.fromisoformat(str(valeur)[:10])
    except Exception:
        return None


def nom_jour(date_obj):
    jours = [
        "Lundi", "Mardi", "Mercredi", "Jeudi",
        "Vendredi", "Samedi", "Dimanche"
    ]
    return jours[date_obj.weekday()]


def afficher_date(date_obj):
    if date_obj == horloge.aujourdhui():
        return f"🟢 Aujourd'hui — {date_obj.strftime('%d/%m')}"
    if date_obj == horloge.aujourdhui() + timedelta(days=1):
        return f"🔵 Demain — {date_obj.strftime('%d/%m')}"
    return f"📅 {nom_jour(date_obj)} — {date_obj.strftime('%d/%m')}"


def grouper_par_date(tasks):
    groupes = {}
    for task in tasks:
        task_date = get_task_date(task)
        if task_date is None:
            continue
        if task_date not in groupes:
            groupes[task_date] = []
        groupes[task_date].append(task)
    return dict(sorted(groupes.items()))


def afficher_groupes(groupes):
    message = ""
    for task_date, tasks in groupes.items():
        message += f"{afficher_date(task_date)}\n"
        for task in tasks:
            message += f"• {task.content}\n"
        message += "\n"
    return message.rstrip()


def afficher_taches():
    tasks = get_tasks()
    if not tasks:
        return "🎉 Aucune tâche en cours."

    groupes = grouper_par_date(tasks)
    message = "📋 **Mes tâches**\n\n" + afficher_groupes(groupes)

    sans_date = [t for t in tasks if get_task_date(t) is None]
    if sans_date:
        message += "\n\n📌 **Sans date**\n"
        for t in sans_date:
            message += f"• {t.content}\n"

    return message.rstrip()


def afficher_taches_aujourd_hui():
    aujourd_hui = horloge.aujourdhui()
    tasks = [t for t in get_tasks() if get_task_date(t) == aujourd_hui]
    if not tasks:
        return "🎉 Tu n'as aucune tâche prévue aujourd'hui."

    message = "🟢 **À faire aujourd'hui**\n\n"
    for t in tasks:
        message += f"• {t.content}\n"
    return message.rstrip()


def afficher_taches_demain():
    demain = horloge.aujourdhui() + timedelta(days=1)
    tasks = [t for t in get_tasks() if get_task_date(t) == demain]
    if not tasks:
        return "🎉 Tu n'as aucune tâche prévue demain."

    message = "🔵 **À faire demain**\n\n"
    for t in tasks:
        message += f"• {t.content}\n"
    return message.rstrip()


def afficher_taches_semaine():
    aujourd_hui = horloge.aujourdhui()
    lundi = aujourd_hui - timedelta(days=aujourd_hui.weekday())
    dimanche = lundi + timedelta(days=6)

    tasks = [
        t for t in get_tasks()
        if get_task_date(t) is not None and lundi <= get_task_date(t) <= dimanche
    ]
    if not tasks:
        return "🎉 Tu n'as aucune tâche cette semaine."

    groupes = grouper_par_date(tasks)
    message = "📅 **À faire cette semaine**\n\n" + afficher_groupes(groupes)
    return message.rstrip()


def afficher_taches_mois():
    aujourd_hui = horloge.aujourdhui()
    premier_jour = aujourd_hui.replace(day=1)

    if aujourd_hui.month == 12:
        premier_jour_suivant = date(aujourd_hui.year + 1, 1, 1)
    else:
        premier_jour_suivant = date(aujourd_hui.year, aujourd_hui.month + 1, 1)

    dernier_jour = premier_jour_suivant - timedelta(days=1)

    tasks = [
        t for t in get_tasks()
        if get_task_date(t) is not None and premier_jour <= get_task_date(t) <= dernier_jour
    ]
    if not tasks:
        return "🎉 Tu n'as aucune tâche ce mois-ci."

    groupes = grouper_par_date(tasks)
    mois = [
        "Janvier", "Février", "Mars", "Avril", "Mai", "Juin",
        "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"
    ]
    nom_mois = mois[aujourd_hui.month - 1]

    message = f"📆 **Tâches de {nom_mois} {aujourd_hui.year}**\n\n" + afficher_groupes(groupes)
    return message.rstrip()