from datetime import datetime
import horloge
from calendar_agent import get_events


def get_examens():
    """Retourne les prochains examens et certifications du planning."""
    aujourd_hui = horloge.aujourdhui()

    examens = []

    for evenement in get_events():

        # On prend les vrais examens ET les certifications
        if evenement.get("type") not in ("examen", "certification"):
            continue

        try:
            date_examen = datetime.fromisoformat(
                evenement["date"]
            ).date()
        except (KeyError, ValueError):
            continue

        if date_examen >= aujourd_hui:
            examens.append(evenement)

    examens.sort(
        key=lambda e: (
            e["date"],
            e.get("debut") or "00:00"
        )
    )

    return examens


def calculer_jours_restants(date_examen):
    aujourd_hui = horloge.aujourdhui()
    return (date_examen - aujourd_hui).days


def afficher_examens():
    examens = get_examens()

    if not examens:
        return "🎓 **Prochains examens**\n\nAucun examen prévu."

    message = "🎓 **PROCHAINS EXAMENS**\n\n"

    for examen in examens:

        date_obj = datetime.fromisoformat(
            examen["date"]
        ).date()

        jours = calculer_jours_restants(date_obj)

        if jours == 0:
            compte_a_rebours = "🔴 AUJOURD'HUI"
        elif jours == 1:
            compte_a_rebours = "⚠️ J-1"
        else:
            compte_a_rebours = f"⏳ J-{jours}"

        message += (
            f"📝 **{examen['cours']}**\n"
            f"📅 {date_obj.strftime('%d/%m/%Y')}\n"
            f"🕐 {examen.get('debut', '?')} → {examen.get('fin', '?')}\n"
            f"{compte_a_rebours}\n"
        )

        if examen.get("professeur"):
            message += f"👨‍🏫 {examen['professeur']}\n"

        message += "\n"

    return message.rstrip()

def obtenir_alertes_examens():
    """Retourne les examens nécessitant une alerte aujourd'hui."""

    examens = get_examens()
    alertes = []

    jours_alerte = [30, 14, 7, 1]

    for examen in examens:
        date_examen = datetime.fromisoformat(
            examen["date"]
        ).date()

        jours = calculer_jours_restants(date_examen)

        if jours in jours_alerte:
            alertes.append((examen, jours))

    return alertes

def afficher_alertes_examens():
    """Prépare le message Telegram pour les alertes d'examens."""

    alertes = obtenir_alertes_examens()

    if not alertes:
        return None

    message = "🎓 **ALERTE EXAMEN**\n\n"

    for examen, jours in alertes:

        if jours == 1:
            compte_a_rebours = "⚠️ **DEMAIN**"
        else:
            compte_a_rebours = f"⏳ **J-{jours}**"

        date_obj = datetime.fromisoformat(
            examen["date"]
        ).date()

        message += (
            f"📝 **{examen['cours']}**\n"
            f"📅 {date_obj.strftime('%d/%m/%Y')}\n"
            f"🕐 {examen.get('debut', '?')} → {examen.get('fin', '?')}\n"
            f"{compte_a_rebours}\n\n"
        )

    return message.rstrip()