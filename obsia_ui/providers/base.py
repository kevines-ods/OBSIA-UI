"""Contrat commun à tout fournisseur de modèle : l'API compatible OpenAI et
les agents ACP le tiennent (Ollama, le premier, est retiré en phase 27) —
c'est tout l'intérêt de ce contrat étroit.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Iterator, Literal

from ..masquage import masquer


class FournisseurInjoignable(Exception):
    """Le modèle est arrêté ou injoignable — message distinct exigé (US-7),
    nommant le modèle en cause. Ne jamais confondre avec une panne de
    l'outil lui-même.
    """


class FournisseurMalConfigure(Exception):
    """Une information nécessaire (clé, URL) manque — levée AVANT toute
    tentative de connexion (Phase 2, docs/PLAN.md) : ne jamais confondre
    « je n'ai pas essayé » avec « j'ai essayé et ça a échoué ».
    """


@dataclass(frozen=True)
class Morceau:
    # « avis » (phase 18, tranche E) : ce que l'interface doit **dire** du tour
    # sans que ce soit la parole de l'agent — un modèle refusé par le pont.
    # « outil » et « usage » (phase 22, tranche B2) : le suivi en direct d'un
    # sous-agent — un outil appelé (ou sa mise à jour), la consommation du
    # modèle. Ce ne sont **ni** du raisonnement **ni** de la réponse : aucun
    # consommateur ne doit les prendre pour du texte de l'agent.
    # « appel » (harnais d'outils, H1) : les appels d'outils qu'un modèle
    # direct a demandés, assemblés en fin de flux — la boucle du harnais les
    # consomme, ils ne sortent jamais vers l'écran tels quels.
    type: Literal["raisonnement", "reponse", "avis", "outil", "usage", "appel"]
    texte: str
    #: Les champs structurés d'un morceau « outil » ou « usage » (kind, status,
    # title, chemin, used, size…) — `None` pour les autres types.
    donnees: dict | None = None


class Fournisseur:
    def repondre(
        self, prompt_systeme: str, instruction: str, historique: list[dict] | None = None
    ) -> Iterator[Morceau]:
        """Doit lever FournisseurInjoignable si le modèle ne répond pas —
        jamais laisser une exception réseau brute remonter telle quelle.

        `historique` (phase 18, US-46) : les tours précédents de la session,
        en messages `user`/`assistant` alternés, à placer entre le message
        système et la nouvelle instruction. Un fournisseur qui garde lui-même
        la conversation (ACP) l'ignore.
        """
        raise NotImplementedError

    def nouveau_tour(self) -> None:
        """Phase 29 : prépare un tour neuf — oublie l'arrêt du précédent."""

    def annuler(self) -> None:
        """Arrête le tour en cours (phase 29, US-86) — appelé d'un **autre** fil
        que celui qui lit `repondre`. Le tour doit alors revenir vite, sans que
        le fournisseur invente une erreur. Ne lève jamais : arrêter un tour déjà
        fini n'est pas une faute."""

    def modeles(self) -> list[str]:
        """Les modèles que le serveur annonce, dans son ordre (phase 18) — pour
        choisir un modèle par défaut **réellement disponible** plutôt qu'un nom
        écrit dans le dépôt. Lève FournisseurInjoignable si le serveur ne
        répond pas. Un fournisseur qui n'annonce pas ses modèles (ACP, où le
        « modèle » est l'agent lancé) rend une liste vide : l'appelant le dit
        alors au lieu d'en inventer un."""
        return []


#: Longueur au-delà de laquelle la raison citée d'un refus est coupée.
LONGUEUR_RAISON = 300


def _raison_du_serveur(exc: BaseException) -> dict | str:
    """Ce que le corps d'une erreur HTTP dit de sa cause : le dict de l'erreur
    s'il s'agit d'un contexte dépassé, sinon son message — lu au plus sur
    4 Kio, masqué, borné à `LONGUEUR_RAISON`. Rien (`""`) si illisible."""
    try:
        brut = exc.read(4096).decode("utf-8", "replace").strip()
    except Exception:
        return ""
    texte = brut
    try:
        erreur = json.loads(brut).get("error")
        if isinstance(erreur, dict):
            if erreur.get("type") == "exceed_context_size_error":
                return erreur
            texte = str(erreur.get("message") or brut)
        elif isinstance(erreur, str):
            texte = erreur
    except (ValueError, AttributeError):
        pass
    texte = masquer(" ".join(texte.split()))[0]
    return texte if len(texte) <= LONGUEUR_RAISON else texte[:LONGUEUR_RAISON] + "…"


def serveur_muet(adresse: str, exc: BaseException, modele: str = "") -> FournisseurInjoignable:
    """Le message lisible d'un serveur de modèles qui ne répond pas (phase 18) :
    l'adresse, puis la cause en mots — jamais `<urlopen error [Errno 111] …>`."""
    pour = f" (modèle « {modele} »)" if modele else ""
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        # Une erreur HTTP est une **réponse** : le serveur est là, c'est la
        # demande qui ne lui convient pas (relecture de la PR #57, constat n°3).
        # Dire « ne répond pas » enverrait chercher une panne qui n'existe pas.
        if code in (401, 403):
            sens = "la clé est refusée"
        elif code == 404:
            sens = "ce modèle ou cette route n'existe pas chez lui — le fournisseur choisi correspond-il à ce serveur ?"
        elif code >= 500:
            sens = "il est en difficulté (surcharge ou erreur interne) — réessayez dans un instant"
        else:
            sens = "la demande a été refusée"
        dit = _raison_du_serveur(exc)
        if isinstance(dit, dict):
            # llama.cpp : la conversation (prompt système, outils, lectures
            # comprises) ne tient plus dans la fenêtre du modèle (2026-11-20).
            jetons = (f" ({dit['n_prompt_tokens']} jetons pour {dit['n_ctx']})"
                      if dit.get("n_prompt_tokens") and dit.get("n_ctx") else "")
            sens = (f"la conversation dépasse le contexte du modèle{jetons} — ouvrez une nouvelle "
                    "conversation, ou demandez des lectures plus courtes")
        elif dit:
            sens += f" — le serveur dit : « {dit} »"
        return FournisseurInjoignable(f"Le serveur de modèles sur {adresse} a répondu HTTP {code}{pour} : {sens}.")
    cause = getattr(exc, "reason", exc)
    if isinstance(cause, ConnectionRefusedError):
        texte = "connexion refusée (rien n'écoute à cette adresse)"
    elif isinstance(cause, TimeoutError) or "timed out" in str(cause):
        texte = "pas de réponse dans le délai"
    else:
        texte = getattr(cause, "strerror", None) or str(cause)
    return FournisseurInjoignable(f"Le serveur de modèles ne répond pas sur {adresse}{pour} — {texte}.")


def coupure(adresse: str, modele: str, delai: float, exc: BaseException) -> FournisseurInjoignable:
    """Le message lisible d'une réponse interrompue en cours de route : un
    silence plus long que le délai réglé, ou une connexion fermée."""
    if isinstance(exc, TimeoutError) or "timed out" in str(exc):
        return FournisseurInjoignable(
            f"Le modèle « {modele} » ({adresse}) s'est tu au milieu de sa réponse : aucun "
            f"nouveau morceau dans le délai de {delai:g} s (OBSIA_UI_DELAI_MODELE)."
        )
    cause = getattr(exc, "strerror", None) or str(exc)
    return FournisseurInjoignable(f"Le modèle « {modele} » ({adresse}) a coupé la connexion en cours de réponse — {cause}.")
