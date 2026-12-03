"""Agent WhatsApp via lien universel wa.me."""
import urllib.parse

def lien_whatsapp_direct(numero: str, message: str) -> str:
    """Génère un lien wa.me universel (clique et envoie sur iPhone ou PC)."""
    num_propre = numero.lstrip("+").replace(" ", "")
    texte_encode = urllib.parse.quote(message)
    return f"https://wa.me/{num_propre}?text={texte_encode}"