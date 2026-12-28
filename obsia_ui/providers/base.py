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

    #: Le code HTTP, quand le serveur a répondu par un refus.
    code_http: int | None = None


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


#: Octets lus au plus dans le corps d'une erreur : assez pour qu'un JSON
#: d'erreur bavard se lise encore en entier (relecture de #258, constat 8).
LECTURE_CORPS = 16384


def _message_json(donnees) -> str | None:
    """Le message d'un corps d'erreur JSON, pris **dans ses seuls champs de
    message** (`error`, `error.message`, `detail`, `detail[].msg`, `message`) :
    jamais le JSON entier, qui peut recopier la requête et le prompt (FastAPI,
    `detail[].input`). `None` : pas de message reconnu."""
    if not isinstance(donnees, dict):
        return None
    erreur = donnees.get("error")
    if isinstance(erreur, str):
        return erreur
    if isinstance(erreur, dict) and isinstance(erreur.get("message"), str):
        return erreur["message"]
    detail = donnees.get("detail")
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        msgs = [d["msg"] for d in detail if isinstance(d, dict) and isinstance(d.get("msg"), str)]
        return " ; ".join(msgs) or None
    return donnees["message"] if isinstance(donnees.get("message"), str) else None


def _raison_du_serveur(exc: BaseException, cle: str = "") -> dict | str:
    """Ce que le corps d'une erreur HTTP dit de sa cause : le dict de l'erreur
    s'il s'agit d'un contexte dépassé, sinon son message — masqué (la clé de
    l'appelant comprise, quelle que soit sa forme) **avant** d'être mis sur
    une ligne et coupé à `LONGUEUR_RAISON`. Rien (`""`) si illisible ou si un
    JSON ne porte aucun message reconnu. La réponse est fermée après lecture."""
    try:
        brut = exc.read(LECTURE_CORPS).decode("utf-8", "replace").strip()
    except Exception:
        return ""
    finally:
        try:
            exc.close()
        except Exception:
            pass
    try:
        donnees = json.loads(brut)
    except ValueError:
        texte = brut
    else:
        erreur = donnees.get("error") if isinstance(donnees, dict) else None
        if isinstance(erreur, dict) and erreur.get("type") == "exceed_context_size_error":
            return erreur
        texte = _message_json(donnees) or ""
    if cle:
        texte = texte.replace(cle, "[masqué : clé du fournisseur]")
    texte = " ".join(masquer(texte)[0].split())
    return texte if len(texte) <= LONGUEUR_RAISON else texte[:LONGUEUR_RAISON] + "…"


def serveur_muet(adresse: str, exc: BaseException, modele: str = "", cle: str = "") -> FournisseurInjoignable:
    """Le message lisible d'un serveur de modèles qui ne répond pas (phase 18) :
    l'adresse, puis la cause en mots — jamais `<urlopen error [Errno 111] …>`.
    `cle` : la clé d'API de l'appelant, masquée si le serveur la recopie."""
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
        dit = _raison_du_serveur(exc, cle)
        if isinstance(dit, dict) and code != 400:
            dit = ""  # contexte dépassé hors 400 : le sens du code prime
        if isinstance(dit, dict):
            # llama.cpp : la conversation (prompt système, outils, lectures
            # comprises) ne tient plus dans la fenêtre du modèle (2026-11-20).
            n, ctx = dit.get("n_prompt_tokens"), dit.get("n_ctx")
            jetons = (f" ({n} jetons pour {ctx})"
                      if type(n) is int and type(ctx) is int and n > 0 and ctx > 0 else "")
            sens = (f"la conversation dépasse le contexte du modèle{jetons} — ouvrez une nouvelle "
                    "conversation, ou demandez des lectures plus courtes")
        elif dit:
            sens += f" — le serveur dit : « {dit} »"
        refus = FournisseurInjoignable(f"Le serveur de modèles sur {adresse} a répondu HTTP {code}{pour} : {sens}.")
        refus.code_http = code
        return refus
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
