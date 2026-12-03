import base64
import re
from email.message import EmailMessage
from email.utils import parseaddr

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import storage
from utils import esc_md

# Permissions : lecture des mails, envoi, et lecture des contacts
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/contacts.readonly",
    "https://www.googleapis.com/auth/contacts",
]
CREDENTIALS_FILE = storage.BASE_DIR / "credentials.json"
TOKEN_FILE = storage.BASE_DIR / "token.json"
CACHE_MAILS_FILE = "gmail_state.json"

def _services():
    """Authentifie et retourne (service_gmail, service_people)."""
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise RuntimeError("Fichier credentials.json manquant à la racine du projet.")
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    gmail = build("gmail", "v1", credentials=creds, cache_discovery=False)
    people = build("people", "v1", credentials=creds, cache_discovery=False)
    return gmail, people

def resoudre_contact(cible: str) -> tuple[str, str]:
    cible = (cible or "").strip()
    if not cible: raise ValueError("Il manque le destinataire.")
    if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", cible): return cible, cible

    gmail, people = _services()
    res = people.people().searchContacts(query=cible, readMask="names,emailAddresses", pageSize=5).execute()
    candidats = []
    
    # 1. Recherche dans les contacts enregistrés
    for item in res.get("results", []):
        p = item.get("person", {})
        noms, emails = p.get("names", []), p.get("emailAddresses", [])
        if emails:
            candidats.append((noms[0].get("displayName", cible) if noms else cible, emails[0].get("value")))

    # 2. Recherche dans "Autres contacts" (adresses auto-enregistrées)
    if not candidats:
        try:
            res_autres = people.otherContacts().search(query=cible, readMask="names,emailAddresses", pageSize=5).execute()
            for item in res_autres.get("results", []):
                p = item.get("person", {})
                noms, emails = p.get("names", []), p.get("emailAddresses", [])
                if emails:
                    candidats.append((noms[0].get("displayName", cible) if noms else cible, emails[0].get("value")))
        except Exception: pass

    # 3. NOUVEAU : Fallback dans l'historique Gmail (comme la barre de recherche)
    if not candidats:
        try:
            # On cherche les derniers mails liés à ce nom
            res_gmail = gmail.users().messages().list(userId="me", q=cible, maxResults=5).execute()
            for m in res_gmail.get("messages", []):
                detail = gmail.users().messages().get(
                    userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "To"]
                ).execute()
                headers = _headers_dict(detail.get("payload", {}).get("headers", []))
                
                # On fouille dans le destinateur et l'expéditeur
                for champ in [headers.get("from", ""), headers.get("to", "")]:
                    if cible.lower() in champ.lower():
                        nom_extrait, email_extrait = parseaddr(champ)
                        if email_extrait and "@" in email_extrait:
                            candidats.append((nom_extrait or cible, email_extrait))
        except Exception: pass

    if not candidats: 
        raise ValueError(f"Aucun contact ni ancien mail trouvé pour « {cible} ». Donne-moi directement son adresse email.")
    
    # Dédoublonnage au cas où Gmail a trouvé plusieurs fois le même mail
    uniques = {}
    for n, e in candidats:
        uniques.setdefault(e.lower(), (n, e))
        
    return list(uniques.values())[0]

def _headers_dict(headers: list) -> dict:
    return {h["name"].lower(): h["value"] for h in (headers or []) if "name" in h and "value" in h}

def lister_emails(chat_id: int, requete: str = "is:inbox", max_results: int = 5) -> str:
    gmail, _ = _services()
    res = gmail.users().messages().list(userId="me", q=requete, maxResults=max_results).execute()
    messages = res.get("messages", [])
    if not messages: return "📭 **Gmail** — Aucun email trouvé pour cette recherche."

    liste_cache = []
    lignes = ["📬 **Derniers emails Gmail**", ""]

    for idx, m in enumerate(messages, start=1):
        detail = gmail.users().messages().get(
            userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "Subject", "Date", "Message-ID"]
        ).execute()
        h = _headers_dict(detail.get("payload", {}).get("headers", []))
        nom_exp, email_exp = parseaddr(h.get("from", "Inconnu"))
        aff_exp = nom_exp or email_exp or "Inconnu"
        sujet = h.get("subject", "(Sans objet)")
        extrait = (detail.get("snippet") or "").strip()

        liste_cache.append({
            "num": idx, "id": m["id"], "threadId": detail.get("threadId"), "message_id": h.get("message-id", ""),
            "from_nom": aff_exp, "from_email": email_exp or aff_exp, "subject": sujet, "snippet": extrait
        })

        non_lu = "🔵 " if "UNREAD" in detail.get("labelIds", []) else ""
        lignes.append(f"**#{idx}** {non_lu}**{esc_md(aff_exp)}**\n📌 *{esc_md(sujet)}*\n💬 {esc_md(extrait[:140])}…\n")

    with storage.transaction(CACHE_MAILS_FILE, {}) as etat:
        etat[str(chat_id)] = liste_cache
    lignes.append("_Pour répondre : « réponds au mail #1 que... »_")
    return "\n".join(lignes)

def obtenir_mail_cache(chat_id: int, numero: int = None, recherche: str = None) -> dict:
    etat = storage.charger(CACHE_MAILS_FILE, {})
    mails = etat.get(str(chat_id), [])
    if not mails: raise ValueError("Affiche d'abord tes derniers mails avant d'y répondre.")
    
    if numero:
        for m in mails:
            if int(m["num"]) == int(numero): return m
        raise ValueError(f"Le mail #{numero} n'est pas dans la liste.")
        
    if recherche:
        mot = recherche.strip().lower()
        trouves = [m for m in mails if mot in m["from_nom"].lower() or mot in m["from_email"].lower() or mot in m["subject"].lower()]
        if len(trouves) == 1: return trouves[0]
        if len(trouves) > 1: raise ValueError("Plusieurs mails correspondent. Précise le numéro (#1, #2...).")

    raise ValueError("Précise à quel mail répondre (ex: « réponds au mail #1 »).")

def envoyer_email(destinataire_email: str, sujet: str, corps: str, thread_id: str = None, reply_to_msg_id: str = None):
    gmail, _ = _services()
    msg = EmailMessage()
    msg.set_content(corps)
    msg["To"] = destinataire_email
    msg["Subject"] = sujet

    if reply_to_msg_id:
        msg["In-Reply-To"] = reply_to_msg_id
        msg["References"] = reply_to_msg_id

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")
    body = {"raw": raw}
    if thread_id: body["threadId"] = thread_id

    gmail.users().messages().send(userId="me", body=body).execute()

def resoudre_telephone(cible: str) -> tuple[str, str]:
    """Retourne (nom_affiché, numero_format_international) depuis Google Contacts."""
    cible = (cible or "").strip()
    if not cible:
        raise ValueError("Il manque le destinataire.")

    # Si l'utilisateur a tapé directement un numéro de téléphone
    chiffres = re.sub(r"[^\d+]", "", cible)
    if len(re.sub(r"\D", "", chiffres)) >= 9:
        if chiffres.startswith("0") and len(chiffres) == 10:
            chiffres = "+33" + chiffres[1:]
        elif not chiffres.startswith("+"):
            chiffres = "+" + chiffres
        return cible, chiffres

    _, people = _services()
    res = people.people().searchContacts(
        query=cible, readMask="names,phoneNumbers", pageSize=5
    ).execute()

    candidats = []
    for item in res.get("results", []):
        p = item.get("person", {})
        noms = p.get("names", [])
        phones = p.get("phoneNumbers", [])
        if phones:
            nom = noms[0].get("displayName", cible) if noms else cible
            num_brut = phones[0].get("canonicalForm") or phones[0].get("value", "")
            num = re.sub(r"[^\d+]", "", num_brut)
            if num.startswith("0") and len(num) == 10:
                num = "+33" + num[1:]
            elif num.startswith("00"):
                num = "+" + num[2:]
            elif not num.startswith("+"):
                num = "+33" + num.lstrip("0")
            candidats.append((nom, num))

    if not candidats:
        raise ValueError(
            f"Aucun numéro trouvé pour « {cible} » dans Google Contacts. "
            "Donne-moi directement son numéro (ex: 06...)."
        )
    return candidats[0]