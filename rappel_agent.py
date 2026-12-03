"""Logique des rappels : parsing en langage naturel, répétitions, stockage.

Cette version fournit tout ce qu'utilise handlers/rappels.py :
parser_rappel, creer_rappel, obtenir_rappel(s), mettre_a_jour, supprimer_rappel,
nettoyer_envoyes, rappels_a_programmer, prochaine_occurrence, LIBELLES_RECURRENCE.
"""
import re
from datetime import datetime, timedelta

import storage
from horloge import TZ, maintenant

STATE_FILE = "rappels_state.json"
_DEFAUT = {"rappels": []}
CONSERVATION_ENVOYES = timedelta(hours=48)

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

LIBELLES_RECURRENCE = {
    "quotidien": "tous les jours",
    "ouvres": "en semaine (lun-ven)",
}
LIBELLES_RECURRENCE.update({f"hebdo:{i}": f"chaque {j}" for i, j in enumerate(JOURS)})

_RE_HEURE = re.compile(r"^(\d{1,2})(?:h|:)(\d{2})?$")
_RE_DATE = re.compile(r"^(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?$")
_RE_H_MIN = re.compile(r"^(\d+)h(\d{1,2})$")
_RE_NOMBRE_UNITE = re.compile(r"^(\d+)(min|mn|m|h|j)?$")
_UNITES = {
    "min": "minutes", "mn": "minutes", "m": "minutes", "minute": "minutes", "minutes": "minutes",
    "h": "hours", "heure": "hours", "heures": "hours",
    "j": "days", "jour": "days", "jours": "days",
}


# ---------- stockage ----------

def _tous():
    return storage.charger(STATE_FILE, _DEFAUT).get("rappels", [])


def _dt(r):
    return datetime.fromisoformat(r["datetime"])


def _prochain_id(rappels):
    return max((int(r.get("id", 0)) for r in rappels), default=0) + 1


def creer_rappel(chat_id, quand, texte, recurrence=None):
    if isinstance(quand, str):
        quand = datetime.fromisoformat(quand)
    if quand.tzinfo is None:
        quand = quand.replace(tzinfo=TZ)
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        rappels = etat.setdefault("rappels", [])
        rappel = {
            "id": _prochain_id(rappels),
            "chat_id": int(chat_id),
            "texte": texte.strip(),
            "datetime": quand.isoformat(),
            "recurrence": recurrence,
            "essais": 0,
            "envoye_le": None,
        }
        rappels.append(rappel)
    return dict(rappel)


def obtenir_rappels(chat_id):
    """Rappels à venir (les rappels déjà envoyés mais gardés pour « Reporter » sont exclus)."""
    return sorted(
        (r for r in _tous() if int(r.get("chat_id")) == int(chat_id) and not r.get("envoye_le")),
        key=_dt,
    )


def obtenir_rappel(rappel_id):
    return next((r for r in _tous() if int(r.get("id")) == int(rappel_id)), None)


def mettre_a_jour(rappel_id, **champs):
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        for r in etat.get("rappels", []):
            if int(r.get("id")) == int(rappel_id):
                r.update(champs)
                return dict(r)
    return None


def supprimer_rappel(rappel_id, chat_id):
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        avant = etat.get("rappels", [])
        apres = [r for r in avant if not (int(r.get("id")) == int(rappel_id) and int(r.get("chat_id")) == int(chat_id))]
        etat["rappels"] = apres
        return len(apres) != len(avant)


def rappels_a_programmer():
    """Tout ce qui n'a pas encore sonné (y compris ce qui a été raté pendant un arrêt)."""
    return [r for r in _tous() if not r.get("envoye_le")]


def nettoyer_envoyes():
    """Supprime les rappels ponctuels envoyés depuis plus de 48 h."""
    limite = maintenant() - CONSERVATION_ENVOYES
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        etat["rappels"] = [
            r for r in etat.get("rappels", [])
            if not (r.get("envoye_le") and datetime.fromisoformat(r["envoye_le"]) < limite)
        ]


# ---------- répétitions ----------

def prochaine_occurrence(dt, recurrence):
    """Occurrence suivante, à la même heure murale (gère le changement d'heure été/hiver)."""
    dt = dt.astimezone(TZ)
    jour = dt.date()
    if recurrence == "quotidien":
        jour += timedelta(days=1)
    elif recurrence == "ouvres":
        jour += timedelta(days=1)
        while jour.weekday() >= 5:
            jour += timedelta(days=1)
    elif recurrence and recurrence.startswith("hebdo:"):
        jour += timedelta(days=7)
    else:
        raise ValueError(f"Récurrence inconnue : {recurrence}")
    return datetime.combine(jour, dt.time(), tzinfo=TZ)


# ---------- parsing ----------

def _heure(token):
    m = _RE_HEURE.match(token)
    if not m:
        return None
    h, mi = int(m[1]), int(m[2] or 0)
    return (h, mi) if h < 24 and mi < 60 else None


def _duree(mots):
    """('2h' | '30min' | '1h30' | '2' 'heures') → (timedelta, nb de mots consommés) ou None."""
    if not mots:
        return None
    m = _RE_H_MIN.match(mots[0])
    if m:
        return timedelta(hours=int(m[1]), minutes=int(m[2])), 1
    m = _RE_NOMBRE_UNITE.match(mots[0])
    if not m:
        return None
    n, unite, utilises = int(m[1]), m[2], 1
    if unite is None:
        if len(mots) < 2:
            return None
        unite, utilises = mots[1], 2
    unite = _UNITES.get(unite)
    return (timedelta(**{unite: n}), utilises) if unite else None


def _combiner(jour, hm):
    return datetime(jour.year, jour.month, jour.day, hm[0], hm[1], tzinfo=TZ)


def parser_rappel(args, now=None):
    """Retourne (datetime avec fuseau, récurrence ou None, texte). Lève ValueError si incompréhensible."""
    now = (now or maintenant()).astimezone(TZ)
    mots = [str(a) for a in args]
    bas = [m.lower() for m in mots]
    n, i = len(mots), 0
    recurrence = None

    # 1. répétition éventuelle
    if bas[:2] == ["tous", "les"] and n > 2:
        if bas[2] in ("jours", "jour"):
            recurrence, i = "quotidien", 3
        elif bas[2].rstrip("s") in JOURS:
            recurrence, i = f"hebdo:{JOURS.index(bas[2].rstrip('s'))}", 3
    elif bas[:1] == ["chaque"] and n > 1:
        if bas[1] in JOURS:
            recurrence, i = f"hebdo:{JOURS.index(bas[1])}", 2
        elif bas[1] == "jour":
            recurrence, i = "quotidien", 2
    elif bas[:2] == ["en", "semaine"]:
        recurrence, i = "ouvres", 2

    if i >= n:
        raise ValueError("Il manque l'heure et le texte du rappel.")

    # 2. délai relatif : « dans 2h … »
    if recurrence is None and bas[i] == "dans":
        res = _duree(bas[i + 1:])
        if not res:
            raise ValueError("Durée non comprise (ex : « dans 2h » ou « dans 30min »).")
        delta, utilises = res
        texte = " ".join(mots[i + 1 + utilises:]).strip()
        if not texte:
            raise ValueError("Il manque le texte du rappel.")
        return (now + delta).replace(second=0, microsecond=0), None, texte

    # 3. jour (optionnel hors répétition)
    jour = None
    mode = None
    if recurrence is None:
        tok = bas[i]
        if tok in ("aujourd'hui", "aujourdhui", "auj"):
            mode, i = "auj", i + 1
        elif tok == "demain":
            mode, i = "demain", i + 1
        elif tok in ("après-demain", "apres-demain"):
            mode, i = "apres", i + 1
        elif tok in JOURS:
            mode, jour, i = "semaine", JOURS.index(tok), i + 1
        else:
            m = _RE_DATE.match(tok)
            if m:
                mode, jour, i = "date", m, i + 1

    # 4. heure
    if i >= n:
        raise ValueError("Il manque l'heure (ex : 18:30 ou 9h).")
    hm = _heure(bas[i])
    if not hm:
        raise ValueError(f"Heure non comprise : « {mots[i]} » (ex : 18:30 ou 9h30).")
    texte = " ".join(mots[i + 1:]).strip()
    if not texte:
        raise ValueError("Il manque le texte du rappel.")

    # 5. calcul de la date
    aujourdhui = now.date()
    if recurrence:
        if recurrence == "quotidien":
            jour_cible = aujourdhui
        elif recurrence == "ouvres":
            jour_cible = aujourdhui
            while jour_cible.weekday() >= 5:
                jour_cible += timedelta(days=1)
        else:
            cible = int(recurrence.split(":")[1])
            jour_cible = aujourdhui + timedelta(days=(cible - aujourdhui.weekday()) % 7)
        quand = _combiner(jour_cible, hm)
        if quand <= now:
            quand = prochaine_occurrence(quand, recurrence)
        return quand, recurrence, texte

    if mode == "auj":
        quand = _combiner(aujourdhui, hm)
        if quand <= now:
            raise ValueError("Cette heure est déjà passée aujourd'hui.")
    elif mode == "demain":
        quand = _combiner(aujourdhui + timedelta(days=1), hm)
    elif mode == "apres":
        quand = _combiner(aujourdhui + timedelta(days=2), hm)
    elif mode == "semaine":
        quand = _combiner(aujourdhui + timedelta(days=(jour - aujourdhui.weekday()) % 7), hm)
        if quand <= now:
            quand += timedelta(days=7)
            quand = _combiner(quand.date(), hm)
    elif mode == "date":
        jj, mm, aa = int(jour[1]), int(jour[2]), jour[3]
        annee = (int(aa) + 2000 if aa and len(aa) == 2 else int(aa)) if aa else aujourdhui.year
        try:
            quand = _combiner(aujourdhui.replace(year=annee, month=mm, day=jj), hm)
            if quand <= now and not aa and quand.date() != aujourdhui:
                # sans année : la prochaine occurrence de cette date
                quand = _combiner(quand.date().replace(year=annee + 1), hm)
        except ValueError:
            raise ValueError("Date invalide.")
        if quand <= now and quand.date() == aujourdhui:
            raise ValueError("Cette heure est déjà passée aujourd'hui.")
        if quand <= now:
            raise ValueError("Cette date est déjà passée.")
    else:  # pas de jour : aujourd'hui si l'heure n'est pas passée, sinon demain
        quand = _combiner(aujourdhui, hm)
        if quand <= now:
            quand = _combiner(aujourdhui + timedelta(days=1), hm)
    return quand, None, texte
