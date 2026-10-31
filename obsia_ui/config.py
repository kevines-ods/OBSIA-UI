"""Configuration lue depuis l'environnement — jamais depuis le dépôt (§3/§4
du contrat OBSIA). Voir .env.example pour la liste des variables et leur
rôle.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    jeton: str
    hote: str
    port: int
    chemin_coffre: str
    dossier_donnees: str
    hote_public: str
    openai_base_url: str
    openai_cle_api: str
    # La voix (phase 16) : deux adresses de services du réseau privé. Vides par
    # défaut, et **c'est l'état normal** tant que le chantier « Voix et dictée »
    # du homelab n'est pas fait — l'absence d'adresse retire les commandes de
    # l'écran, elle ne casse rien (voix.py, critère 12).
    stt_url: str = ""
    tts_url: str = ""
    stt_modele: str = "whisper-1"
    tts_modele: str = "tts-1"
    tts_voix: str = ""
    # Un service vocal local est rapide ; un service qui ne répond pas en 30 s
    # ne répondra pas, et l'écran ne doit pas rester bloqué dessus.
    voix_delai: float = 30.0
    # Le terminal (US-16) ouvre un shell sur la machine à quiconque tient le
    # jeton : il est **éteint par défaut** et ne s'allume que par
    # `OBSIA_UI_TERMINAL=1` (US-47). Éteint, ses routes répondent 404 et la
    # page ne montre pas son bouton.
    terminal_actif: bool = False
    # Le dossier des worktrees (`OBSIA_UI_WORKTREES`) : un agent y écrit dans
    # les siens, `<agent>-*`. Vide, aucun worktree n'est une zone.
    dossier_worktrees: str = ""
    # Combien de secondes on attend un morceau de réponse d'un fournisseur direct
    # avant de dire qu'il ne répond pas (phase 18). Sur une machine sans carte
    # graphique, un modèle met plusieurs dizaines de secondes à se charger à sa
    # première activation : l'ancien délai figé à 10 s faisait échouer chaque
    # premier envoi. `OBSIA_UI_DELAI_MODELE`.
    delai_modele: float = 45.0
    # Le modèle d'une session ouverte sans en préciser un, avant « le premier
    # que le serveur annonce » — qui peut être le plus lourd de la machine.
    # `OBSIA_UI_MODELE_PAR_DEFAUT`, vide par défaut.
    modele_par_defaut: str = ""


def charger() -> Config:
    jeton = os.environ.get("OBSIA_UI_TOKEN", "")
    if not jeton:
        print(
            "OBSIA_UI_TOKEN n'est pas défini — exporter les variables "
            "d'environnement avant de démarrer (export OBSIA_UI_TOKEN=…, ou "
            "set -a puis . ./.env). Le serveur ne lit pas .env lui-même : "
            "seul le shell le source.",
            file=sys.stderr,
        )
        sys.exit(1)

    chemin_coffre = os.environ.get("OBSIA_VAULT_PATH", "")
    if not chemin_coffre:
        print(
            "OBSIA_VAULT_PATH n'est pas défini — pointer vers la racine du "
            "coffre parent (le dossier qui contient OBSIA/).",
            file=sys.stderr,
        )
        sys.exit(1)

    brut = os.environ.get("OBSIA_UI_DELAI_MODELE", "").strip()
    try:
        delai_modele = float(brut) if brut else 45.0
    except ValueError:
        delai_modele = -1.0
    # `nan` et `inf` se lisent comme des nombres, mais aucun socket ne les
    # accepte : refusés ici plutôt qu'au premier envoi (relecture de la PR #59).
    if not math.isfinite(delai_modele) or delai_modele <= 0:
        print(
            f"OBSIA_UI_DELAI_MODELE vaut {brut!r} : il faut un nombre de secondes "
            "plus grand que zéro (45 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)

    return Config(
        jeton=jeton,
        hote=os.environ.get("OBSIA_UI_HOST", "127.0.0.1"),
        port=int(os.environ.get("OBSIA_UI_PORT", "8080")),
        chemin_coffre=chemin_coffre,
        dossier_donnees=os.environ.get("OBSIA_UI_DATA", "data"),
        # l'adresse à laquelle le TÉLÉPHONE peut joindre ce service — pas
        # forcément la même que OBSIA_UI_HOST (0.0.0.0 n'est pas une
        # adresse qu'un autre appareil peut composer). À défaut, on
        # retombe sur OBSIA_UI_HOST : correct en local, à corriger dans
        # l'environnement pour un vrai appairage depuis le téléphone
        # (README).
        hote_public=os.environ.get(
            "OBSIA_UI_PUBLIC_HOST", os.environ.get("OBSIA_UI_HOST", "127.0.0.1")
        ),
        # second fournisseur (Phase 2) — optionnels au démarrage : l'absence
        # de clé ne bloque que la CRÉATION d'une session sur ce fournisseur,
        # jamais le démarrage du service (FournisseurMalConfigure, levée à
        # ce moment-là seulement, providers/openai_compat.py).
        openai_base_url=os.environ.get("OBSIA_UI_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        openai_cle_api=os.environ.get("OBSIA_UI_OPENAI_API_KEY", ""),
        terminal_actif=os.environ.get("OBSIA_UI_TERMINAL", "") == "1",
        dossier_worktrees=os.path.expanduser(os.environ.get("OBSIA_UI_WORKTREES", "").strip()),
        delai_modele=delai_modele,
        modele_par_defaut=os.environ.get("OBSIA_UI_MODELE_PAR_DEFAUT", "").strip(),
        stt_url=os.environ.get("OBSIA_UI_STT_URL", ""),
        tts_url=os.environ.get("OBSIA_UI_TTS_URL", ""),
        stt_modele=os.environ.get("OBSIA_UI_STT_MODELE", "whisper-1"),
        tts_modele=os.environ.get("OBSIA_UI_TTS_MODELE", "tts-1"),
        tts_voix=os.environ.get("OBSIA_UI_TTS_VOIX", ""),
        voix_delai=float(os.environ.get("OBSIA_UI_VOIX_DELAI", "30")),
    )
