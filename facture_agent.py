import re
import unicodedata
from calendar import monthrange
from datetime import date
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

import horloge
import storage
from config import (
    FACTURE_ADRESSE,
    FACTURE_DERNIER_NUMERO,
    FACTURE_NOM,
    FACTURE_SIRET,
    FACTURE_TAUX_HORAIRE,
    FACTURE_VILLE,
)

# Identité de facturation : lue dans le .env (voir .env.example), jamais écrite ici.
NOM = FACTURE_NOM
ADRESSE = FACTURE_ADRESSE
VILLE = FACTURE_VILLE
SIRET = FACTURE_SIRET
TAUX_HORAIRE = FACTURE_TAUX_HORAIRE
MENTION_TVA = "TVA non applicable – art. 293 B du CGI"

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = "facture_state.json"
OUTPUT_DIR = BASE_DIR / "factures"


# Utilisé seulement au tout premier lancement (si facture_state.json n'existe pas encore).
_DEFAUT = {
    "dernier_numero_par_annee": {str(horloge.aujourdhui().year): FACTURE_DERNIER_NUMERO},
    "mois_en_attente": None,
}


def _verifier_configuration():
    manquants = [
        nom for nom, valeur in (
            ("FACTURE_NOM", NOM), ("FACTURE_ADRESSE", ADRESSE),
            ("FACTURE_VILLE", VILLE), ("FACTURE_SIRET", SIRET),
        ) if not valeur
    ]
    if TAUX_HORAIRE <= 0:
        manquants.append("FACTURE_TAUX_HORAIRE")
    if manquants:
        raise RuntimeError("Facture impossible : à compléter dans .env → " + ", ".join(manquants))


def _slug(texte):
    texte = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", texte.lower()).strip("_") or "facture"


def _charger_etat():
    return storage.charger(STATE_FILE, _DEFAUT)


def mois_precedent(today=None):
    today = today or horloge.aujourdhui()
    if today.month == 1:
        return today.year - 1, 12
    return today.year, today.month - 1


def mois_francais(mois):
    noms = [
        "janvier", "février", "mars", "avril", "mai", "juin",
        "juillet", "août", "septembre", "octobre", "novembre", "décembre",
    ]
    return noms[mois - 1]


def marquer_mois_en_attente(annee, mois):
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        etat["mois_en_attente"] = f"{annee:04d}-{mois:02d}"


def mois_en_attente():
    return _charger_etat().get("mois_en_attente")


def _prochain_numero(annee):
    # Lecture + incrément + écriture dans UNE transaction : deux factures ne peuvent
    # plus recevoir le même numéro.
    with storage.transaction(STATE_FILE, _DEFAUT) as etat:
        numeros = etat.setdefault("dernier_numero_par_annee", {})
        cle_annee = str(annee)
        numero = int(numeros.get(cle_annee, 0)) + 1
        numeros[cle_annee] = numero
        etat["mois_en_attente"] = None
    return f"{annee}-{numero:03d}"


def creer_facture(heures, annee, mois):
    """Crée la facture PDF mensuelle et retourne son chemin."""
    _verifier_configuration()
    heures = float(heures)
    if heures <= 0:
        raise ValueError("Le nombre d'heures doit être supérieur à 0.")

    dernier_jour = monthrange(annee, mois)[1]
    date_prestation = date(annee, mois, dernier_jour)
    numero = _prochain_numero(annee)
    total = round(heures * TAUX_HORAIRE, 2)

    OUTPUT_DIR.mkdir(exist_ok=True)
    chemin = OUTPUT_DIR / f"facture_{_slug(NOM)}_{numero}.pdf"

    doc = SimpleDocTemplate(
        str(chemin),
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title=f"Facture {numero}",
        author=NOM,
    )

    styles = getSampleStyleSheet()
    normal = styles["Normal"]
    normal.fontName = "Helvetica"
    normal.fontSize = 10
    normal.leading = 14

    title = ParagraphStyle(
        "FactureTitle",
        parent=normal,
        fontName="Helvetica-Bold",
        fontSize=20,
        leading=24,
        spaceAfter=12,
    )

    small = ParagraphStyle(
        "Small",
        parent=normal,
        fontSize=9,
        leading=12,
    )

    aujourdhui = horloge.aujourdhui()
    date_facture = f"{aujourdhui.day} {mois_francais(aujourdhui.month)} {aujourdhui.year}"

    elements = [
        Paragraph("FACTURE", title),
        Paragraph(f"<b>{NOM}</b><br/>{ADRESSE}<br/>{VILLE}<br/>SIRET : {SIRET}", normal),
        Spacer(1, 12),
        Paragraph(f"<b>Facture n° {numero}</b>", normal),
        Paragraph(f"Date de facture : {date_facture}", normal),
        Paragraph(
            f"Date de prestation : {date_prestation.day} {mois_francais(mois)} {annee}",
            normal,
        ),
        Spacer(1, 18),
    ]

    table = Table(
        [
            ["Prestation", "Quantité", "Tarif horaire", "Total"],
            ["Cours particulier", f"{heures:g} h", f"{TAUX_HORAIRE:.2f} €", f"{total:.2f} €"],
        ],
        colWidths=[75 * mm, 30 * mm, 35 * mm, 30 * mm],
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 10),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    elements.append(table)
    elements.append(Spacer(1, 16))

    total_table = Table(
        [["TOTAL À PAYER", f"{total:.2f} €"]],
        colWidths=[140 * mm, 30 * mm],
    )
    total_table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 11),
        ("ALIGN", (1, 0), (1, 0), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEABOVE", (0, 0), (-1, 0), 1, colors.black),
    ]))
    elements.append(total_table)
    elements.append(Spacer(1, 18))
    elements.append(Paragraph(MENTION_TVA, small))
    elements.append(Spacer(1, 8))
    elements.append(Paragraph("Merci pour votre règlement.", small))

    doc.build(elements)
    return chemin
