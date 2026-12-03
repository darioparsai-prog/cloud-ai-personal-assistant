import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

import pymupdf
from dateutil import parser as date_parser

import horloge
import storage

try:
    from PIL import Image
    import pytesseract
except ImportError:
    Image = None
    pytesseract = None

STATE_FILE = "billets_state.json"
FILES_DIR = storage.BASE_DIR / "billets"
FILES_DIR.mkdir(exist_ok=True)


def _charger_etat():
    return storage.charger(STATE_FILE, {"billets": []})


def _prochain_id(items):
    return max((int(x.get("id", 0)) for x in items), default=0) + 1


def _extraire_pdf(path):
    doc = pymupdf.open(path)
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def _extraire_image(path):
    if Image is None or pytesseract is None:
        return ""
    image = Image.open(path)
    return pytesseract.image_to_string(image, lang="fra+eng")


def extraire_texte(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".pdf":
        return _extraire_pdf(path)
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        return _extraire_image(path)
    return ""


def _normaliser_texte(texte):
    return re.sub(r"[ \t]+", " ", texte.replace("\r", "")).strip()


def _trouver_date(texte):
    patterns = [
        r"\b(\d{1,2}[/-]\d{1,2}[/-](?:20)?\d{2})\b",
        r"\b(\d{1,2}\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+\d{4})\b",
        r"\b(\d{4}-\d{2}-\d{2})\b",
    ]
    for pattern in patterns:
        m = re.search(pattern, texte, flags=re.IGNORECASE)
        if not m:
            continue
        try:
            dt = date_parser.parse(m.group(1), dayfirst=True, fuzzy=False)
            return dt.date().isoformat()
        except (ValueError, OverflowError):
            pass
    return None


def _trouver_heure(texte):
    m = re.search(r"\b([01]?\d|2[0-3])[:h]([0-5]\d)\b", texte, flags=re.IGNORECASE)
    if not m:
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _trouver_reference(texte):
    labels = r"(?:réservation|reservation|booking|reference|référence|PNR|order|commande)"
    m = re.search(rf"{labels}\s*[n°o#:#-]*\s*([A-Z0-9][A-Z0-9-]{{3,}})", texte, flags=re.IGNORECASE)
    return m.group(1) if m else None


def _trouver_compagnie(texte):
    compagnies = [
        "SNCF Connect", "Air France", "SNCF", "OUIGO", "Eurostar",
        "Ryanair", "easyJet", "Transavia", "Lufthansa", "KLM",
        "British Airways", "Vueling", "Iberia", "Booking.com",
        "Ticketmaster", "Fnac Spectacles",
    ]
    texte_bas = texte.lower()
    for compagnie in compagnies:
        if compagnie.lower() in texte_bas:
            return compagnie
    return None


def _trouver_lieu(texte):
    for pattern in [
        r"(?:lieu|venue|adresse|station|aéroport|aeroport)\s*[:\-]\s*([^\n]{3,100})",
        r"(?:hôtel|hotel)\s*[:\-]\s*([^\n]{3,100})",
    ]:
        m = re.search(pattern, texte, flags=re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return None


def _trouver_trajet(texte):
    lignes = [re.sub(r"\s+", " ", l).strip() for l in texte.splitlines() if l.strip()]
    for ligne in lignes:
        m = re.search(r"([^\n]{2,50})\s*(?:->|→)\s*([^\n]{2,50})", ligne)
        if m:
            return m.group(1).strip(), m.group(2).strip()
    return None, None


def _trouver_type(texte):
    t = texte.lower()
    if any(x in t for x in ["boarding pass", "carte d'embarquement", "flight", "vol ", "air france", "ryanair", "easyjet"]):
        return "vol"
    if any(x in t for x in ["train", "billet de train", "sncf", "tgv", "eurostar"]):
        return "train"
    if any(x in t for x in ["concert", "ticketmaster", "spectacle", "billet"]):
        return "événement"
    if any(x in t for x in ["hotel", "booking.com", "check-in", "check in"]):
        return "hôtel"
    return "réservation"


def _trouver_titre(texte, nom_fichier):
    lignes = [re.sub(r"\s+", " ", l).strip() for l in texte.splitlines() if l.strip()]
    ignore = re.compile(r"^(date|time|heure|booking|reservation|réservation|reference|référence|ticket|billet|pass|confirmation)\b", re.I)
    for ligne in lignes[:30]:
        if len(ligne) < 4 or len(ligne) > 100 or ignore.search(ligne):
            continue
        return ligne
    return Path(nom_fichier).stem.replace("_", " ").replace("-", " ").strip() or "Billet"


def analyser_document(path, nom_fichier):
    texte = _normaliser_texte(extraire_texte(path))
    depart, destination = _trouver_trajet(texte)
    return {
        "type": _trouver_type(texte),
        "titre": _trouver_titre(texte, nom_fichier),
        "compagnie": _trouver_compagnie(texte),
        "date": _trouver_date(texte),
        "heure": _trouver_heure(texte),
        "reference": _trouver_reference(texte),
        "lieu": _trouver_lieu(texte),
        "depart": depart,
        "destination": destination,
        "extrait": texte[:1200],
    }


def enregistrer_billet(chat_id, analyse, fichier_source=None, nom_fichier=None):
    with storage.transaction(STATE_FILE, {"billets": []}) as etat:
        billets = etat.setdefault("billets", [])
        billet_id = _prochain_id(billets)

        fichier_local = None
        if fichier_source and nom_fichier:
            extension = Path(nom_fichier).suffix.lower() or ".bin"
            destination = FILES_DIR / f"billet_{billet_id}_{uuid.uuid4().hex[:8]}{extension}"
            FILES_DIR.mkdir(exist_ok=True)
            shutil.copy2(fichier_source, destination)
            fichier_local = str(destination)

        billet = {
            "id": billet_id,
            "chat_id": int(chat_id),
            "type": analyse.get("type"),
            "titre": analyse.get("titre"),
            "date": analyse.get("date"),
            "heure": analyse.get("heure"),
            "reference": analyse.get("reference"),
            "compagnie": analyse.get("compagnie"),
            "lieu": analyse.get("lieu"),
            "depart": analyse.get("depart"),
            "destination": analyse.get("destination"),
            "fichier": fichier_local,
            "nom_fichier": nom_fichier,
            "cree_le": horloge.maintenant().isoformat(),
            "extrait": analyse.get("extrait", ""),
        }
        billets.append(billet)
    return billet


def obtenir_billets(chat_id):
    billets = [b for b in _charger_etat().get("billets", []) if int(b.get("chat_id")) == int(chat_id)]
    return sorted(billets, key=lambda b: (b.get("date") or "9999-99-99", b.get("heure") or "99:99"))


def supprimer_billet(billet_id, chat_id):
    with storage.transaction(STATE_FILE, {"billets": []}) as etat:
        billets = etat.get("billets", [])
        cible = next((b for b in billets if int(b.get("id")) == int(billet_id) and int(b.get("chat_id")) == int(chat_id)), None)
        if not cible:
            return False
        etat["billets"] = [b for b in billets if b is not cible]
    if cible.get("fichier"):
        try:
            Path(cible["fichier"]).unlink(missing_ok=True)
        except OSError:
            pass
    return True


def formater_billets(chat_id):
    billets = obtenir_billets(chat_id)
    if not billets:
        return "🎟️ **Mes billets**\n\nAucun billet ou réservation enregistré."

    lignes = ["🎟️ **Mes billets**", ""]
    for b in billets:
        date_aff = b.get("date")
        if date_aff:
            try:
                date_aff = datetime.fromisoformat(date_aff).strftime("%d/%m/%Y")
            except ValueError:
                pass
        else:
            date_aff = "Date inconnue"
        heure = f" à {b['heure']}" if b.get("heure") else ""
        ref = f"\n   🔢 Réf. : {b['reference']}" if b.get("reference") else ""
        compagnie = f"\n   🏷️ {b['compagnie']}" if b.get("compagnie") else ""
        trajet = ""
        if b.get("depart") or b.get("destination"):
            trajet = f"\n   🛫 {b.get('depart') or '?'} → {b.get('destination') or '?'}"
        lieu = f"\n   📍 {b['lieu']}" if b.get("lieu") else ""
        lignes.append(f"**#{b['id']} — {b.get('titre') or 'Billet'}**\n   {b.get('type', 'réservation').capitalize()} · {date_aff}{heure}{compagnie}{trajet}{lieu}{ref}")
        lignes.append("")
    return "\n".join(lignes).rstrip()
