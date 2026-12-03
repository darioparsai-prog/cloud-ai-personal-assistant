import re
from datetime import date

import pymupdf


PDF_PATH = "planning2026.pdf"

MONTHS = {
    "Janvier": 1,
    "Février": 2,
    "Mars": 3,
    "Avril": 4,
    "Mai": 5,
    "Juin": 6,
    "Juillet": 7,
    "Août": 8,
    "Septembre": 9,
    "Octobre": 10,
    "Novembre": 11,
    "Décembre": 12,
}

TIME_RE = re.compile(r"^\d{2}:\d{2} - \d{2}:\d{2}$")
MONTH_RE = re.compile(r"\d+\s+—\s+\d+\s+([A-Za-zéû]+)\s+(\d{4})")

# Centres approximatifs des 6 colonnes Lun -> Sam dans le PDF.
COLUMN_CENTERS = [123, 201, 280, 358, 436, 514]


def lire_pages():
    return pymupdf.open(PDF_PATH)


def lignes_page(page):
    """Retourne les lignes du PDF avec leur position."""
    resultat = []

    contenu = page.get_text("dict")

    for bloc in contenu["blocks"]:
        if "lines" not in bloc:
            continue

        for ligne in bloc["lines"]:
            texte = " ".join(
                span["text"] for span in ligne["spans"]
            ).strip()

            if not texte:
                continue

            x0, y0, x1, y1 = ligne["bbox"]
            resultat.append((x0, y0, x1, y1, texte))

    return resultat


def trouver_section_mois(page, section_actuelle=None):
    """Trouve le mois affiché en haut de la page."""
    texte = page.get_text()
    resultat = MONTH_RE.search(texte)

    if resultat:
        mois = MONTHS[resultat.group(1)]
        annee = int(resultat.group(2))
        return mois, annee

    return section_actuelle


def trouver_semaines(page):
    """
    Trouve les numéros de semaine et leur position verticale.
    Exemple : semaine 42 à y=158.
    """
    mots = page.get_text("words")
    candidates = []

    for mot in mots:
        x, y, x1, y1, texte = mot[:5]

        if x >= 80:
            continue

        if not re.fullmatch(r"\d{1,2}", texte):
            continue

        memes_ligne = [
            autre
            for autre in mots
            if abs(autre[1] - y) < 1.5
            and autre[0] > 90
            and re.fullmatch(r"\d{1,2}", autre[4])
        ]

        if len(memes_ligne) >= 2:
            candidates.append((y, int(texte)))

    resultat = []

    for y, semaine in sorted(set(candidates)):
        if not resultat or abs(y - resultat[-1][0]) > 3:
            resultat.append((y, semaine))

    return resultat


def semaine_pour_y(semaines, y, derniere_semaine=None):
    """Associe une ligne d'événement à sa semaine."""
    candidates = [
        (position, semaine)
        for position, semaine in semaines
        if position <= y + 1
    ]

    if candidates:
        return candidates[-1][1]

    return derniere_semaine


def extraire_evenements_pdf():
    """
    Lit le PDF et reconstruit les événements en utilisant leur position
    dans la grille du planning.
    """
    document = lire_pages()
    pages = list(document)

    evenements = []
    evenements_ouverts = []

    section_mois = None
    derniere_semaine = None

    for numero_page, page in enumerate(pages, start=1):
        lignes = lignes_page(page)
        semaines = trouver_semaines(page)
        section_mois = trouver_section_mois(page, section_mois)

        # Les premières lignes peuvent être la suite d'un événement
        # commencé sur la page précédente.
        premier_horaire = next(
            (
                i
                for i, ligne in enumerate(lignes)
                if TIME_RE.fullmatch(ligne[4])
            ),
            len(lignes),
        )

        lignes_consommees = set()

        for evenement in evenements_ouverts:
            for i in range(premier_horaire):
                x, y, x1, y1, texte = lignes[i]

                if i in lignes_consommees:
                    continue

                est_meme_colonne = abs(x - evenement["x"]) <= 4

                est_entete = (
                    texte in {"W", "Lun", "Mar", "Mer", "Jeu", "Ven", "Sam"}
                    or re.fullmatch(r"\d{1,2}", texte)
                    or MONTH_RE.search(texte)
                )

                if est_meme_colonne and not est_entete:
                    evenement["lignes"].append(texte)
                    lignes_consommees.add(i)

        evenements_ouverts = []

        i = 0

        while i < len(lignes):
            if i in lignes_consommees:
                i += 1
                continue

            x, y, x1, y1, texte = lignes[i]

            if not TIME_RE.fullmatch(texte):
                i += 1
                continue

            lignes_evenement = [lignes[i]]
            j = i + 1

            while j < len(lignes):
                bx, by, bx1, by1, btexte = lignes[j]

                if TIME_RE.fullmatch(btexte):
                    break

                if abs(bx - x) > 4:
                    break

                lignes_evenement.append(lignes[j])
                j += 1

            semaine = semaine_pour_y(
                semaines,
                y,
                derniere_semaine,
            )

            if semaine is None:
                i = j
                continue

            derniere_semaine = semaine

            colonne = min(
                range(6),
                key=lambda index: abs(x - COLUMN_CENTERS[index]),
            )

            mois, annee = section_mois

            # La semaine 1 affichée en bas du planning de décembre
            # correspond à janvier de l'année suivante.
            annee_iso = annee

            if semaine == 1 and mois == 12:
                annee_iso = annee + 1

            if semaine >= 52 and mois == 1:
                annee_iso = annee - 1

            date_evenement = date.fromisocalendar(
                annee_iso,
                semaine,
                colonne + 1,
            )

            evenement = {
                "date": date_evenement,
                "x": x,
                "lignes": [ligne[4] for ligne in lignes_evenement],
                "page": numero_page,
            }

            evenements.append(evenement)

            # Certains blocs continuent sur la page suivante.
            derniere_position_y = max(
                ligne[3] for ligne in lignes_evenement
            )

            if derniere_position_y > page.rect.height - 90:
                evenements_ouverts.append(evenement)

            i = j

    document.close()
    return evenements


def extraire_horaire(lignes):
    resultat = re.search(
        r"(\d{2}:\d{2}) - (\d{2}:\d{2})",
        lignes[0],
    )

    if not resultat:
        return None, None

    return resultat.group(1), resultat.group(2)


def nettoyer_lignes(lignes):
    return [
        ligne.strip()
        for ligne in lignes
        if ligne.strip() and ligne.strip() != "SALLE BIG DATA"
    ]


def extraire_infos(lignes):
    """
    Transforme un bloc brut en données propres.
    La salle est volontairement ignorée.
    """
    debut, fin = extraire_horaire(lignes)

    contenu = nettoyer_lignes(lignes[1:])

    # Les numéros de salle sont toujours des nombres à 4 chiffres,
    # parfois collés à la dernière ligne du nom du cours.
    index_salle = None

    for i, ligne in enumerate(contenu):
        if re.search(r"(?<!\d)\d{4}$", ligne):
            index_salle = i
            contenu[i] = re.sub(r"\s*\d{4}$", "", ligne).strip()
            break

    marqueurs = (
        "Promo ",
        "Demi-promo",
        "Coaching",
        "Theory",
        "Part ",
        "Lab group",
        "Exam",
        "Certification",
        "School council",
        "Zoom link",
        "Christmas holidays",
        "Bank holiday",
    )

    if index_salle is not None:
        cours_lignes = [
            ligne
            for ligne in contenu[: index_salle + 1]
            if ligne
        ]
        apres_salle = contenu[index_salle + 1 :]

        professeur_lignes = []

        for ligne in apres_salle:
            if ligne.startswith(marqueurs) or ligne.startswith("- "):
                break

            professeur_lignes.append(ligne)

        cours = " ".join(cours_lignes)
        professeur = " ".join(professeur_lignes) or None

    else:
        # Événements sans salle : Career Day, vacances, réunion, etc.
        index_evenement = None

        for i, ligne in enumerate(contenu):
            if (
                ligne.startswith(marqueurs)
                or ligne.startswith("[CAREER DAY]")
                or ligne.startswith("- ")
            ):
                index_evenement = i
                break

        if index_evenement is None:
            cours = " ".join(contenu)
        else:
            cours = " ".join(contenu[:index_evenement])

        professeur = None

    cours = cours.strip()

    # Nettoyage de quelques événements particuliers.
    if "[CAREER DAY]" in " ".join(contenu):
        cours = "Career Day"

    elif any("School council" in ligne for ligne in contenu):
        cours = "School council"

    elif any("Shooting Photo PGP" in ligne for ligne in contenu):
        cours = "Shooting Photo PGP"

    elif any("Bank holiday" in ligne for ligne in contenu):
        cours = "Bank holiday"

    elif any("Christmas holidays" in ligne for ligne in contenu):
        cours = "Christmas holidays"

    # Type d'événement.
    texte_complet = " ".join(contenu)

    if "Christmas holidays" in texte_complet:
        type_evenement = "vacances"
    elif "Bank holiday" in texte_complet:
        type_evenement = "jour_ferie"
    elif "Certification" in texte_complet:
        type_evenement = "certification"
    elif "Exam" in texte_complet:
        type_evenement = "examen"
    elif "School council" in texte_complet:
        type_evenement = "reunion"
    elif (
        "[CAREER DAY]" in texte_complet
        or "Shooting Photo PGP" in texte_complet
    ):
        type_evenement = "evenement"
    else:
        type_evenement = "cours"

    return {
        "debut": debut,
        "fin": fin,
        "cours": cours,
        "professeur": professeur,
        "type": type_evenement,
    }


def dedoublonner(evenements):
    """Supprime les événements strictement identiques (même jour, horaire, cours, prof, type).

    Ils viennent du PDF : une semaine à cheval sur deux mois y apparaît deux fois.
    Deux profs différents sur le même créneau sont conservés (groupes distincts).
    Résultat trié chronologiquement.
    """
    vus = set()
    uniques = []

    for evenement in evenements:
        cle = (
            evenement["date"],
            evenement["debut"],
            evenement["fin"],
            evenement["cours"],
            evenement["professeur"],
            evenement["type"],
        )

        if cle in vus:
            continue

        vus.add(cle)
        uniques.append(evenement)

    uniques.sort(
        key=lambda evenement: (
            evenement["date"],
            evenement["debut"] or "99:99",
        )
    )

    return uniques


def get_all_events():
    """Retourne tous les événements triés chronologiquement."""
    bruts = extraire_evenements_pdf()
    evenements = []

    for brut in bruts:
        infos = extraire_infos(brut["lignes"])

        evenements.append(
            {
                "date": brut["date"].isoformat(),
                **infos,
            }
        )

    return dedoublonner(evenements)


if __name__ == "__main__":
    evenements = get_all_events()

    print(f"Nombre d'événements : {len(evenements)}")

    for evenement in evenements[:10]:
        print(evenement)
