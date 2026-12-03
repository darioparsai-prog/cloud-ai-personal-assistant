import urllib.parse

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

import horloge
from config import DESTINATION_SEMAINE, DESTINATION_WEEKEND


def generer_lien_waze(destination: str) -> str:
    """Génère un lien direct (deep link) pour lancer la navigation Waze."""
    destination_encodee = urllib.parse.quote_plus(destination)
    return f"https://waze.com/ul?q={destination_encodee}&navigate=yes"


def obtenir_destination_par_defaut() -> str:
    """Destination selon le jour (définie dans .env) : lundi → jeudi = semaine, sinon week-end."""
    jour = horloge.maintenant().weekday()
    return DESTINATION_SEMAINE if jour <= 3 else DESTINATION_WEEKEND


def preparer_message_trajet(lieu: str = None):
    """Prépare le texte et le bouton interactif pour Telegram."""
    destination = lieu.strip() if lieu else obtenir_destination_par_defaut()
    lien_waze = generer_lien_waze(destination)

    clavier = InlineKeyboardMarkup([
        [InlineKeyboardButton("🚗 Lancer l'itinéraire Waze", url=lien_waze)]
    ])

    texte = (
        f"📍 **Itinéraire vers :** {destination}\n\n"
        f"Clique ci-dessous pour ouvrir Waze avec le trajet pré-rempli :"
    )

    return texte, clavier
