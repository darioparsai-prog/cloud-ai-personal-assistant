"""Stockage JSON sûr : écriture atomique, verrou par fichier, sauvegarde .bak.

Pourquoi :
- un crash/coupure pendant l'écriture ne peut plus corrompre le fichier
  (on écrit dans un fichier temporaire puis os.replace(), qui est atomique) ;
- plusieurs threads (asyncio.to_thread, jobs) ne s'écrasent plus mutuellement ;
- les chemins sont toujours relatifs au dossier du projet, pas au dossier
  depuis lequel on lance le bot.

Usage :
    import storage
    etat = storage.charger("colis_state.json", {"colis": []})        # lecture
    with storage.transaction("colis_state.json", {"colis": []}) as etat:  # lecture + modification
        etat["colis"].append(...)
    # le fichier est réécrit à la sortie du `with` (seulement si ça a changé)
"""
import copy
import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

_verrous = {}
_verrous_lock = threading.Lock()


def chemin(nom):
    p = Path(nom)
    return p if p.is_absolute() else BASE_DIR / p


def _verrou(path):
    with _verrous_lock:
        return _verrous.setdefault(str(path), threading.RLock())


def _lire(path, defaut):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return copy.deepcopy(defaut)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError):
        # Fichier illisible : on le met de côté (jamais supprimé) et on tente le .bak.
        try:
            os.replace(path, path.with_name(f"{path.name}.corrompu-{int(time.time())}"))
        except OSError:
            pass
        try:
            with open(path.with_name(path.name + ".bak"), "r", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return copy.deepcopy(defaut)


def _ecrire(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():  # une copie de la version précédente, au cas où
            try:
                os.replace(path, path.with_name(path.name + ".bak"))
            except OSError:
                pass
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def charger(nom, defaut=None):
    path = chemin(nom)
    with _verrou(path):
        return _lire(path, {} if defaut is None else defaut)


def sauvegarder(nom, data):
    path = chemin(nom)
    with _verrou(path):
        _ecrire(path, data)


@contextmanager
def transaction(nom, defaut=None):
    """Lit le fichier, donne l'objet à modifier, puis réécrit (si modifié et sans exception)."""
    path = chemin(nom)
    with _verrou(path):
        data = _lire(path, {} if defaut is None else defaut)
        avant = json.dumps(data, sort_keys=True, ensure_ascii=False)
        yield data
        if json.dumps(data, sort_keys=True, ensure_ascii=False) != avant or not path.exists():
            _ecrire(path, data)
