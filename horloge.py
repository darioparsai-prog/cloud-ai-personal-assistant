"""Heure de Paris, partout, quelle que soit la machine (PC Windows ou VM Google Cloud en UTC).

À utiliser à la place de datetime.now() / date.today() :
    from horloge import maintenant, aujourdhui
Sous Windows, installe aussi le paquet `tzdata` (pip install tzdata).
"""
import os
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

NOM_FUSEAU = "Europe/Paris"
TZ = ZoneInfo(NOM_FUSEAU)


def maintenant() -> datetime:
    """Date/heure actuelles à Paris (avec fuseau)."""
    return datetime.now(TZ)


def maintenant_naif() -> datetime:
    """Heure de Paris sans fuseau : pour comparer avec les heures du planning."""
    return maintenant().replace(tzinfo=None)


def aujourdhui() -> date:
    return maintenant().date()


def forcer_fuseau_processus():
    """Filet de sécurité : sous Linux, force aussi le fuseau du processus, pour que
    datetime.now() / date.today() (même dans du code non migré) donnent l'heure de Paris."""
    os.environ["TZ"] = NOM_FUSEAU
    if hasattr(time, "tzset"):  # absent sous Windows (inutile : le PC est déjà à l'heure de Paris)
        time.tzset()
