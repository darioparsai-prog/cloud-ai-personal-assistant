"""Configuration centralisée : tout ce qui change d'une machine à l'autre.

Les données personnelles (identité de facturation, lieux habituels, traitement…)
sont lues dans le fichier .env : elles ne sont jamais écrites dans le code.
"""
import os
from datetime import time
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()


def _requis(nom: str) -> str:
    valeur = os.getenv(nom)
    if not valeur:
        raise RuntimeError(f"{nom} est absent du fichier .env (voir .env.example).")
    return valeur


def _optionnel(nom: str, defaut: str = "") -> str:
    return (os.getenv(nom) or defaut).strip()


TOKEN = _requis("TELEGRAM_BOT_TOKEN")
OWNER_ID = int(_requis("OWNER_CHAT_ID"))

# Surnom utilisé par l'assistant IA pour s'adresser à toi
SURNOM = _optionnel("SURNOM")

# Seuls ces identifiants Telegram peuvent utiliser le bot.
ALLOWED_IDS = {OWNER_ID}

TZ = ZoneInfo("Europe/Paris")

# Planification
HEURE_BRIEFING = time(7, 30, tzinfo=TZ)
HEURE_EXAMENS = time(8, 0, tzinfo=TZ)
HEURE_SANTE = time(11, 0, tzinfo=TZ)
HEURE_FACTURE = time(20, 0, tzinfo=TZ)

INTERVALLE_COLIS_S = 3 * 3600
INTERVALLE_VOLS_S = 24 * 3600   # 1 appel SerpApi (250/mois) par suivi et par passage : ~30/mois par vol suivi

# Rappel santé : relance toutes les heures, mais plus après cette heure
RELANCE_SANTE_S = 3600
RELANCE_SANTE_HEURE_MAX = 22
NOM_TRAITEMENT = _optionnel("NOM_TRAITEMENT", "ton traitement")

# Fichiers reçus (billets) : taille maximale acceptée
TAILLE_MAX_FICHIER = 10 * 1024 * 1024

# Lieux habituels : du lundi au jeudi → « semaine », sinon → « week-end »
VILLE_SEMAINE = _optionnel("VILLE_SEMAINE", "Paris")
VILLE_WEEKEND = _optionnel("VILLE_WEEKEND", "Paris")
DESTINATION_SEMAINE = _optionnel("DESTINATION_SEMAINE", VILLE_SEMAINE)
DESTINATION_WEEKEND = _optionnel("DESTINATION_WEEKEND", VILLE_WEEKEND)

# Facturation (auto-entrepreneur)
FACTURE_NOM = _optionnel("FACTURE_NOM")
FACTURE_ADRESSE = _optionnel("FACTURE_ADRESSE")
FACTURE_VILLE = _optionnel("FACTURE_VILLE")
FACTURE_SIRET = _optionnel("FACTURE_SIRET")
FACTURE_TAUX_HORAIRE = float(_optionnel("FACTURE_TAUX_HORAIRE", "0").replace(",", ".") or 0)
# Dernier numéro de facture déjà émis avant la mise en service du bot (ex. 1 → prochaine = 002)
FACTURE_DERNIER_NUMERO = int(_optionnel("FACTURE_DERNIER_NUMERO", "0") or 0)
