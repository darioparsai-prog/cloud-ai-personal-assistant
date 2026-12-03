"""Outils partagés : envoi de messages robuste, appels bloquants hors boucle asyncio."""
import asyncio
import logging
from datetime import datetime

from telegram.error import BadRequest
from telegram.helpers import escape_markdown

from config import TZ, VILLE_SEMAINE, VILLE_WEEKEND

log = logging.getLogger(__name__)
LIMITE_TELEGRAM = 4000  # la limite réelle est 4096 caractères


def maintenant() -> datetime:
    return datetime.now(TZ)


def ville_du_jour() -> str:
    """Ville météo par défaut (définie dans .env) : lundi → jeudi = semaine, sinon week-end."""
    return VILLE_SEMAINE if maintenant().weekday() <= 3 else VILLE_WEEKEND


def esc_md(texte) -> str:
    """Échappe un texte dynamique pour le Markdown legacy de Telegram."""
    return escape_markdown(str(texte), version=1)


# ---------- appels bloquants ----------

async def appel_securise(fn, erreur: str, *args, **kwargs):
    """Exécute une fonction synchrone (réseau, fichier, PDF…) dans un thread.

    Renvoie son résultat, ou le texte `erreur` si elle échoue (l'erreur est journalisée).
    """
    try:
        return await asyncio.to_thread(fn, *args, **kwargs)
    except Exception:
        log.exception("Erreur dans %s", getattr(fn, "__name__", fn))
        return erreur


# ---------- envoi ----------

def _morceaux(texte: str, taille: int = LIMITE_TELEGRAM):
    morceaux = []
    while len(texte) > taille:
        coupe = texte.rfind("\n", 0, taille)
        if coupe <= 0:
            coupe = taille
        morceaux.append(texte[:coupe])
        texte = texte[coupe:].lstrip("\n")
    morceaux.append(texte)
    return morceaux


async def _envoyer(appel, texte: str, **kw):
    """Envoie en découpant si trop long ; si Telegram refuse le formatage, renvoie en texte brut."""
    mode = kw.setdefault("parse_mode", "Markdown")
    if mode == "Markdown":
        texte = texte.replace("**", "*")  # « **gras** » n'existe pas en Markdown legacy
    clavier = kw.pop("reply_markup", None)
    morceaux = _morceaux(texte)
    dernier = None
    for i, morceau in enumerate(morceaux):
        options = dict(kw)
        if clavier is not None and i == len(morceaux) - 1:
            options["reply_markup"] = clavier
        try:
            dernier = await appel(morceau, **options)
        except BadRequest as exc:
            if "parse" not in str(exc).lower():
                raise
            options.pop("parse_mode", None)
            dernier = await appel(morceau, **options)
    return dernier


async def repondre(message, texte: str, **kw):
    return await _envoyer(message.reply_text, texte, **kw)


async def envoyer(bot, chat_id: int, texte: str, **kw):
    async def appel(t, **k):
        return await bot.send_message(chat_id=chat_id, text=t, **k)
    return await _envoyer(appel, texte, **kw)
