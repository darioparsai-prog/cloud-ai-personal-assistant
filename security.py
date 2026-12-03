"""Sécurité : accès restreint, masquage des secrets, anti-spam, erreurs propres."""
import logging
import os
import time
import uuid
from functools import wraps
from logging.handlers import RotatingFileHandler

from telegram import Update
from telegram.ext import ApplicationHandlerStop, TypeHandler

from config import ALLOWED_IDS

log = logging.getLogger("securite")

_INDICES_SECRETS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


# ---------- masquage des secrets ----------

def _secrets():
    return [
        valeur for nom, valeur in os.environ.items()
        if valeur and len(valeur) >= 8 and any(i in nom.upper() for i in _INDICES_SECRETS)
    ]


def masquer(texte: str) -> str:
    """Remplace toute valeur secrète connue (token, clé API…) par ***."""
    texte = str(texte)
    for secret in _secrets():
        texte = texte.replace(secret, "***")
    return texte


class _FormatterSecurise(logging.Formatter):
    def format(self, record):
        return masquer(super().format(record))


def configurer_logs():
    formatter = _FormatterSecurise("%(asctime)s %(levelname)s %(name)s: %(message)s")
    console = logging.StreamHandler()
    fichier = RotatingFileHandler("bot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    for h in (console, fichier):
        h.setFormatter(formatter)
    logging.basicConfig(level=logging.INFO, handlers=[console, fichier], force=True)
    # httpx logge chaque URL au niveau INFO, donc le token du bot en clair.
    for nom in ("httpx", "httpcore", "apscheduler"):
        logging.getLogger(nom).setLevel(logging.WARNING)


# ---------- erreurs : ne jamais renvoyer une exception brute à l'utilisateur ----------

def texte_erreur(exc: Exception, contexte: str = "") -> str:
    """Journalise l'erreur complète et renvoie un message sûr à afficher.

    Les ValueError / RuntimeError (messages écrits par tes agents) sont affichés
    après masquage ; le reste (requests, httpx…) peut contenir des URL avec clés API.
    """
    ref = uuid.uuid4().hex[:6]
    log.error("[%s] %s", ref, contexte, exc_info=exc)
    if isinstance(exc, (ValueError, RuntimeError)):
        return masquer(str(exc))
    return f"Service indisponible pour le moment (réf. {ref})."


# ---------- contrôle d'accès ----------

async def garde(update: Update, context):
    """Bloque, avant tout autre handler, quiconque n'est pas dans ALLOWED_IDS."""
    user = update.effective_user
    if user is None or user.id not in ALLOWED_IDS:
        log.warning("Accès refusé : id=%s username=%s", getattr(user, "id", None), getattr(user, "username", None))
        raise ApplicationHandlerStop  # silence total : on ne répond pas aux inconnus


def installer_garde(app):
    app.add_handler(TypeHandler(Update, garde), group=-1)


# ---------- anti-spam sur les commandes qui coûtent (API payantes / quotas) ----------

_derniers_appels = {}


def cooldown(secondes: int):
    def decorateur(fn):
        @wraps(fn)
        async def wrapper(update, context, *args, **kwargs):
            cle = (update.effective_user.id, fn.__name__)
            reste = secondes - (time.monotonic() - _derniers_appels.get(cle, -1e9))
            if reste > 0:
                if update.callback_query:
                    await update.callback_query.answer()
                await update.effective_message.reply_text(f"⏳ Patiente encore {int(reste) + 1} s.")
                return
            _derniers_appels[cle] = time.monotonic()
            return await fn(update, context, *args, **kwargs)
        return wrapper
    return decorateur
