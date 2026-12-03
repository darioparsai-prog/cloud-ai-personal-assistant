import json
import os
import re
from datetime import datetime

import requests

import horloge
import storage

STATE_FILE = "colis_state.json"
API_BASE = "https://api.17track.net/track/v2.4"


def _charger_etat():
    return storage.charger(STATE_FILE, {"colis": []})


def _prochain_id(items):
    return max((int(x.get("id", 0)) for x in items), default=0) + 1


def _cle_api():
    return os.getenv("TRACK17_API_KEY") or os.getenv("SEVENTEEN_TRACK_API_KEY")


def _headers():
    key = _cle_api()
    if not key:
        raise RuntimeError(
            "TRACK17_API_KEY est absent du fichier .env. "
            "Crée une clé API gratuite 17TRACK puis ajoute "
            "TRACK17_API_KEY=ta_cle dans .env."
        )
    return {"Content-Type": "application/json", "17token": key}


def normaliser_numero(numero):
    return re.sub(r"[^A-Za-z0-9-]", "", numero or "").upper()


def _appel_17track(endpoint, payload, timeout=30):
    response = requests.post(
        f"{API_BASE}/{endpoint}",
        headers=_headers(),
        json=payload,
        timeout=timeout,
    )
    try:
        data = response.json()
    except Exception:
        data = {}
    if response.status_code >= 400:
        raise RuntimeError(f"17TRACK : HTTP {response.status_code} — {response.text[:300]}")
    if data.get("code") not in (0, None):
        raise RuntimeError(
            f"17TRACK : code {data.get('code')} — "
            f"{data.get('message') or data.get('data') or 'Erreur API'}"
        )
    return data


def _enregistrer_17track(numero, carrier=None):
    item = {"number": numero, "lang": "fr"}
    if carrier:
        item["carrier"] = carrier
    data = _appel_17track("register", [item])
    accepted = (data.get("data") or {}).get("accepted") or []
    rejected = (data.get("data") or {}).get("rejected") or []
    if accepted:
        return accepted[0]
    if rejected:
        erreur = rejected[0].get("error") or {}
        raise RuntimeError(erreur.get("message") or "Numéro refusé par 17TRACK.")
    raise RuntimeError("17TRACK n'a pas accepté le numéro de suivi.")


def _details_17track(numero, carrier=None):
    item = {"number": numero}
    if carrier:
        item["carrier"] = carrier
    data = _appel_17track("gettrackinfo", [item])
    accepted = (data.get("data") or {}).get("accepted") or []
    if not accepted:
        rejected = (data.get("data") or {}).get("rejected") or []
        if rejected:
            erreur = rejected[0].get("error") or {}
            raise RuntimeError(erreur.get("message") or "Suivi indisponible.")
        return None
    return accepted[0]


def _extraire_infos_sans_signature(suivi):
    track = suivi.get("track_info") or {}
    status = track.get("latest_status") or {}
    event = track.get("latest_event") or {}
    event_description = (
        event.get("description_translation", {}).get("description")
        if isinstance(event.get("description_translation"), dict)
        else None
    ) or event.get("description")
    return {
        "status": status.get("status"),
        "sub_status": status.get("sub_status"),
        "event_time": event.get("time_iso") or event.get("time_utc"),
        "event_description": event_description,
        "event_location": event.get("location"),
    }


def _signature_suivi(suivi):
    return json.dumps(_extraire_infos_sans_signature(suivi), ensure_ascii=False, sort_keys=True)


def _extraire_infos(suivi):
    track = suivi.get("track_info") or {}
    status = track.get("latest_status") or {}
    event = track.get("latest_event") or {}
    shipping = track.get("shipping_info") or {}
    metrics = track.get("time_metrics") or {}
    providers = ((track.get("tracking") or {}).get("providers") or [])
    provider_names = []
    for provider_item in providers:
        provider = provider_item.get("provider") or {}
        name = provider.get("name")
        if name and name not in provider_names:
            provider_names.append(name)
    carrier = suivi.get("carrier")
    transporteur = " / ".join(provider_names) if provider_names else (f"17TRACK #{carrier}" if carrier else None)
    estimated = metrics.get("estimated_delivery_date")
    if isinstance(estimated, dict):
        estimated = estimated.get("to") or estimated.get("from") or estimated.get("date")
    return {
        "transporteur": transporteur,
        "carrier": carrier,
        "tag": status.get("status"),
        "subtag": status.get("sub_status"),
        "dernier_evenement": (
            event.get("description_translation", {}).get("description")
            if isinstance(event.get("description_translation"), dict)
            else None
        ) or event.get("description"),
        "dernier_evenement_date": event.get("time_iso") or event.get("time_utc"),
        "dernier_evenement_lieu": event.get("location"),
        "livraison_estimee": estimated,
        "destination": ((shipping.get("recipient_address") or {}).get("city")),
        "signature": _signature_suivi(suivi),
    }


def _format_statut(tag, subtag=None):
    labels = {
        "NotFound": "❓ Introuvable pour le moment",
        "Pending": "🕐 En attente",
        "InfoReceived": "📨 Informations reçues",
        "InTransit": "🚚 En transit",
        "OutForDelivery": "🏠 En livraison",
        "AttemptFail": "⚠️ Tentative de livraison échouée",
        "Delivered": "✅ Livré",
        "AvailableForPickup": "📍 Disponible au retrait",
        "Exception": "⚠️ Problème de livraison",
        "Expired": "⌛ Suivi expiré",
    }
    return labels.get(tag, tag or "Statut inconnu")


def ajouter_colis(chat_id, numero, nom=None, slug=None):
    numero = normaliser_numero(numero)
    if len(numero) < 5:
        raise ValueError("Numéro de suivi trop court.")
    chat_id = int(chat_id)

    def _existant(liste):
        return next((c for c in liste if int(c.get("chat_id")) == chat_id and c.get("numero") == numero), None)

    deja = _existant(_charger_etat().get("colis", []))
    if deja:
        return deja, False

    carrier = None
    if slug:
        try:
            carrier = int(slug)
        except (ValueError, TypeError):
            carrier = None

    # Appels réseau HORS verrou : on ne bloque pas les autres écritures pendant l'attente.
    enregistrement = _enregistrer_17track(numero, carrier=carrier)
    suivi = None
    try:
        suivi = _details_17track(numero, carrier=enregistrement.get("carrier") or carrier)
    except Exception:
        pass
    infos = _extraire_infos(suivi) if suivi else {
        "transporteur": None, "carrier": enregistrement.get("carrier") or carrier,
        "tag": "Pending", "subtag": None, "dernier_evenement": None,
        "dernier_evenement_date": None, "dernier_evenement_lieu": None,
        "livraison_estimee": None, "destination": None, "signature": None,
    }

    with storage.transaction(STATE_FILE, {"colis": []}) as etat:
        colis = etat.setdefault("colis", [])
        deja = _existant(colis)
        if deja:
            return deja, False
        item = {
            "id": _prochain_id(colis), "chat_id": chat_id, "numero": numero,
            "nom": nom or numero, "transporteur": infos.get("transporteur"),
            "carrier": infos.get("carrier"), "tag": infos.get("tag"),
            "subtag": infos.get("subtag"), "dernier_evenement": infos.get("dernier_evenement"),
            "dernier_evenement_date": infos.get("dernier_evenement_date"),
            "dernier_evenement_lieu": infos.get("dernier_evenement_lieu"),
            "livraison_estimee": infos.get("livraison_estimee"),
            "destination": infos.get("destination"), "signature": infos.get("signature"),
            "cree_le": horloge.maintenant().isoformat(),
        }
        colis.append(item)
    return item, True


def obtenir_colis(chat_id):
    return [c for c in _charger_etat().get("colis", []) if int(c.get("chat_id")) == int(chat_id)]


def supprimer_colis(colis_id, chat_id):
    cible = next(
        (c for c in _charger_etat().get("colis", [])
         if int(c.get("id")) == int(colis_id) and int(c.get("chat_id")) == int(chat_id)),
        None,
    )
    if not cible:
        return False
    try:  # appel réseau hors verrou
        _appel_17track("deletetrack", [{"number": cible["numero"], **({"carrier": cible["carrier"]} if cible.get("carrier") else {})}])
    except Exception:
        pass
    with storage.transaction(STATE_FILE, {"colis": []}) as etat:
        etat["colis"] = [c for c in etat.get("colis", []) if c.get("id") != cible.get("id")]
    return True


def formater_colis(chat_id):
    colis = obtenir_colis(chat_id)
    if not colis:
        return "📦 **Mes colis**\n\nAucun colis suivi."
    lignes = ["📦 **Mes colis**", ""]
    for c in colis:
        lignes.append(f"**#{c['id']} — {c.get('nom') or c['numero']}**")
        lignes.append(f"   🔢 {c['numero']}")
        if c.get("transporteur"):
            lignes.append(f"   🚚 {c['transporteur']}")
        lignes.append(f"   {_format_statut(c.get('tag'), c.get('subtag'))}")
        if c.get("dernier_evenement"):
            lignes.append(f"   📍 {c['dernier_evenement']}")
        if c.get("dernier_evenement_date"):
            lignes.append(f"   🕐 {c['dernier_evenement_date']}")
        if c.get("livraison_estimee"):
            lignes.append(f"   📅 Livraison estimée : {c['livraison_estimee']}")
        lignes.append(f"   🔗 https://t.17track.net/fr#{c['numero']}")
        lignes.append("")
    return "\n".join(lignes).rstrip()


def actualiser_colis():
    """Interroge 17TRACK pour chaque colis (SANS verrou), puis applique les résultats en une
    seule écriture : un /colis envoyé pendant la vérification n'est plus écrasé."""
    colis_actuels = _charger_etat().get("colis", [])
    maj = {}
    changements = []

    for c in colis_actuels:
        maintenant = horloge.maintenant().isoformat()
        try:
            suivi = _details_17track(c["numero"], carrier=c.get("carrier"))
        except Exception as exc:
            maj[c["id"]] = {"erreur_derniere_verification": str(exc), "derniere_verification": maintenant}
            continue
        if not suivi:
            continue
        infos = _extraire_infos(suivi)
        ancienne_signature = c.get("signature")
        champs = {
            "transporteur": infos.get("transporteur") or c.get("transporteur"),
            "carrier": infos.get("carrier") or c.get("carrier"),
            "tag": infos.get("tag"), "subtag": infos.get("subtag"),
            "dernier_evenement": infos.get("dernier_evenement"),
            "dernier_evenement_date": infos.get("dernier_evenement_date"),
            "dernier_evenement_lieu": infos.get("dernier_evenement_lieu"),
            "livraison_estimee": infos.get("livraison_estimee"),
            "destination": infos.get("destination"), "signature": infos.get("signature"),
            "derniere_verification": maintenant,
            "erreur_derniere_verification": None,
        }
        maj[c["id"]] = champs
        if ancienne_signature is not None and ancienne_signature != infos.get("signature"):
            changements.append(({**c, **champs}, suivi))

    if maj:
        with storage.transaction(STATE_FILE, {"colis": []}) as etat:
            for c in etat.get("colis", []):
                if c.get("id") in maj:
                    c.update(maj[c["id"]])
    return changements


def formater_changement(colis, suivi):
    infos = _extraire_infos(suivi)
    texte = (
        "📦 **Mise à jour colis**\n\n"
        f"**{colis.get('nom') or colis['numero']}**\n"
        f"🔢 {colis['numero']}\n"
        f"{_format_statut(infos.get('tag'), infos.get('subtag'))}"
    )
    if infos.get("dernier_evenement"):
        texte += f"\n📍 {infos['dernier_evenement']}"
    if infos.get("dernier_evenement_lieu"):
        texte += f"\n📌 {infos['dernier_evenement_lieu']}"
    if infos.get("dernier_evenement_date"):
        texte += f"\n🕐 {infos['dernier_evenement_date']}"
    if infos.get("livraison_estimee"):
        texte += f"\n📅 Livraison estimée : {infos['livraison_estimee']}"
    texte += f"\n\n🔗 https://t.17track.net/fr#{colis['numero']}"
    return texte
