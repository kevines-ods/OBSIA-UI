"""Les réglages de la voix — STT et TTS réglés depuis l'écran (2026-11-16).

Jusqu'ici, les adresses des deux services vocaux ne se réglaient que par
l'environnement (`OBSIA_UI_STT_URL`…). Elles se règlent désormais aussi depuis
Configuration → Voix : le réglage vit dans `voix.json`, **dans le dossier de
données** — jamais dans le coffre ni dans le dépôt — et l'environnement reste la
valeur par défaut. Un champ vidé revient à l'environnement.

Aucune clé n'entre par ce chemin : une adresse qui porte un identifiant
(`user:mdp@`) est refusée. Si un service demande une clé, elle reste dans sops.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import socket
import tempfile
import threading
import urllib.parse

from . import voix

FICHIER = "voix.json"
CHAMPS = ("stt_url", "tts_url", "stt_modele", "tts_modele", "tts_voix")
CHAMPS_URL = ("stt_url", "tts_url")
LONGUEUR_MAX = 500


class ReglageRefuse(ValueError):
    """Un réglage qu'on n'enregistre pas ; le message est prêt à afficher."""


def _verifier_url(champ: str, valeur: str) -> None:
    morceaux = urllib.parse.urlsplit(valeur)
    if morceaux.scheme not in ("http", "https") or not morceaux.hostname:
        raise ReglageRefuse(f"{champ} : une adresse http:// ou https:// est attendue.")
    if morceaux.username or morceaux.password or "@" in morceaux.netloc:
        # Le message ne recopie pas l'adresse : elle porte peut-être une clé.
        raise ReglageRefuse(
            f"{champ} : l'adresse porte un identifiant. Aucune clé n'entre ici — "
            "si le service en demande une, elle reste dans sops.")
    try:
        morceaux.port
    except ValueError as exc:
        raise ReglageRefuse(f"{champ} : port illisible.") from exc


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    def lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(donnees, dict):
            return {}
        return {c: donnees[c] for c in CHAMPS if isinstance(donnees.get(c), str) and donnees[c]}

    def enregistrer(self, changements: dict) -> dict:
        inconnus = sorted(set(changements) - set(CHAMPS))
        if inconnus:
            raise ReglageRefuse(f"réglage inconnu : {', '.join(inconnus)}.")
        propres = {}
        for champ, valeur in changements.items():
            if not isinstance(valeur, str):
                raise ReglageRefuse(f"{champ} : un texte est attendu.")
            valeur = valeur.strip()
            if len(valeur) > LONGUEUR_MAX or any(ord(c) < 32 for c in valeur):
                raise ReglageRefuse(f"{champ} : valeur trop longue ou illisible.")
            if valeur and champ in CHAMPS_URL:
                _verifier_url(champ, valeur)
            propres[champ] = valeur
        with self._verrou:
            actuels = self.lire()
            for champ, valeur in propres.items():
                if valeur:
                    actuels[champ] = valeur
                else:
                    actuels.pop(champ, None)
            dossier = os.path.dirname(self.chemin)
            os.makedirs(dossier, exist_ok=True)
            descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".voix.", suffix=".tmp")
            try:
                with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                    json.dump(actuels, f, ensure_ascii=False, indent=2)
                os.replace(temporaire, self.chemin)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(temporaire)
                raise
        return actuels


def appliquer(config, registre: Registre):
    """La configuration avec les réglages enregistrés par-dessus l'environnement."""
    return dataclasses.replace(config, **registre.lire())


def decrire(config, registre: Registre) -> dict:
    effective = appliquer(config, registre)
    return {
        **{c: getattr(effective, c) for c in CHAMPS},
        "environnement": {c: getattr(config, c) for c in CHAMPS},
        "enregistres": sorted(registre.lire()),
    }


def _sonder(adresse: str, delai: float) -> dict:
    if not adresse:
        return {"configure": False, "joignable": False, "service": ""}
    morceaux = urllib.parse.urlsplit(adresse)
    port = morceaux.port or (443 if morceaux.scheme == "https" else 80)
    resultat = {"configure": True, "service": voix.service(adresse)}
    try:
        with socket.create_connection((morceaux.hostname, port), timeout=delai):
            pass
    except OSError as exc:
        return {**resultat, "joignable": False, "raison": type(exc).__name__}
    return {**resultat, "joignable": True}


def tester(config, registre: Registre, delai: float = 3.0) -> dict:
    """Joignable ou non : une connexion à l'hôte et au port, rien d'autre."""
    effective = appliquer(config, registre)
    return {
        "dictee": {"nom": voix.NOM_DICTEE, **_sonder(effective.stt_url, delai)},
        "ecoute": {"nom": voix.NOM_ECOUTE, **_sonder(effective.tts_url, delai)},
    }
