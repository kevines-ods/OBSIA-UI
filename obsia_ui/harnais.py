"""Le harnais d'outils des modèles directs — tranche H1, lire (2026-11-15).

Un modèle servi par une API compatible OpenAI n'a aucun outil : l'interface
lui en offre, et les exécute elle-même. Ce module tient la boucle d'un tour :
le modèle répond ; s'il appelle un outil, l'appel passe par **la même
décision** qu'une demande d'agent ACP (`demander`, que la session fournit :
classement des chemins, niveau, pupitre), puis s'exécute, et son résultat
revient au modèle, qui reprend — jusqu'à une réponse sans appel.

Ce que ce module garde, et qui est le sujet :

- **un seul jeu de règles** : il ne juge rien lui-même, sauf la garde des
  secrets (`chemin_lisible`), reposée après l'accord — une lecture accordée
  par erreur n'ouvre toujours pas `~/.ssh` ;
- **le niveau ne part jamais au modèle** : il reçoit le contenu, ou
  « Refusé » avec une raison qui ne nomme pas le niveau ;
- **les appels d'un message passent un par un**, dans l'ordre : un appel qui
  attend une décision suspend les suivants ;
- **une lecture est bornée**, et la troncature se dit.

Ce module ne connaît ni HTTP ni la session : un fournisseur, une décision et
la racine du coffre lui suffisent.
"""
from __future__ import annotations

import json
import os
from typing import Callable, Iterator

from . import masquage
from .permissions import HorsZone, chemin_lisible
from .providers.base import Morceau

#: Ce qu'une lecture rend au plus, en caractères.
LIMITE_LECTURE = 64_000
#: Appels d'outils permis par tour (le « continuer » est H5).
PLAFOND_DEFAUT = 25

OUTILS = [
    {
        "type": "function",
        "function": {
            "name": "lire",
            "description": "Lit un fichier texte et rend son contenu. "
                           "Chemin absolu, ou relatif à la racine du coffre.",
            "parameters": {
                "type": "object",
                "properties": {"chemin": {"type": "string", "description": "Le fichier à lire."}},
                "required": ["chemin"],
            },
        },
    },
]

#: Les options d'une demande : un accord valable une fois, ou un refus.
_OPTIONS = [
    {"optionId": "allow_once", "name": "Autoriser une fois", "kind": "allow_once"},
    {"optionId": "reject_once", "name": "Refuser", "kind": "reject_once"},
]


def _absolu(chemin_coffre: str, chemin: str) -> str:
    chemin = os.path.expanduser(chemin)
    return os.path.normpath(chemin if os.path.isabs(chemin) else os.path.join(chemin_coffre, chemin))


def lire(arguments: str, demander: Callable[[dict], bool | None], chemin_coffre: str) -> str:
    """Le résultat d'un appel `lire`, tel qu'il part au modèle."""
    try:
        valeurs = json.loads(arguments or "{}")
    except ValueError:
        return "Erreur : les arguments ne sont pas du JSON valide."
    chemin = valeurs.get("chemin") if isinstance(valeurs, dict) else None
    if not isinstance(chemin, str) or not chemin.strip():
        return "Erreur : l'argument « chemin » manque."
    cible = _absolu(chemin_coffre, chemin.strip())
    demande = {
        "toolCall": {
            "kind": "read",
            "title": f"Lire {cible}",
            "rawInput": {"path": cible},
            "locations": [{"path": cible}],
        },
        "options": _OPTIONS,
    }
    if demander(demande) is not True:
        return f"Refusé : la lecture de « {cible} » n'a pas été accordée."
    try:
        cible = chemin_lisible(chemin_coffre, cible)
    except HorsZone as exc:
        return f"Refusé : {exc}"
    if os.path.isdir(cible):
        return f"Erreur : « {cible} » est un dossier."
    try:
        with open(cible, encoding="utf-8", errors="replace") as fichier:
            contenu = fichier.read(LIMITE_LECTURE + 1)
    except FileNotFoundError:
        return f"Erreur : « {cible} » n'existe pas." + _voisins(chemin_coffre, cible)
    except OSError as exc:
        return f"Erreur : « {cible} » ne se lit pas ({exc.strerror or exc})."
    if len(contenu) > LIMITE_LECTURE:
        contenu = contenu[:LIMITE_LECTURE] + f"\n[… tronqué : au-delà de {LIMITE_LECTURE} caractères]"
    return contenu


#: Noms rendus au plus quand une lecture échoue.
LIMITE_VOISINS = 50


def _voisins(chemin_coffre: str, cible: str) -> str:
    """Les fichiers du dossier parent, pour qu'un petit modèle corrige un nom
    mal recopié (tiret long, accents) sans quatrième outil. Le dossier passe la
    garde des secrets et reste dans le coffre ; les éléments cachés ne sont
    jamais nommés."""
    parent = os.path.dirname(cible)
    try:
        parent = chemin_lisible(chemin_coffre, parent)
        racine = os.path.realpath(chemin_coffre)
        # Hors du coffre, aucun nom ne part : lire un fichier accordé
        # n'accorde pas l'inventaire de son dossier (revue #206).
        if os.path.commonpath([racine, os.path.realpath(parent)]) != racine:
            return ""
        noms = sorted(n for n in os.listdir(parent) if not n.startswith("."))
    except (HorsZone, OSError):
        return ""
    if not noms:
        return ""
    reste = f" (et {len(noms) - LIMITE_VOISINS} autres)" if len(noms) > LIMITE_VOISINS else ""
    return "\nFichiers de ce dossier : " + ", ".join(noms[:LIMITE_VOISINS]) + reste


def executer(appel: dict, demander, chemin_coffre: str) -> str:
    if appel.get("nom") == "lire":
        return lire(appel.get("arguments", ""), demander, chemin_coffre)
    return f"Erreur : outil inconnu « {appel.get('nom')} »."


def boucle(fournisseur, prompt_systeme: str, instruction: str, historique: list[dict],
           demander: Callable[[dict], bool | None], chemin_coffre: str,
           plafond: int = PLAFOND_DEFAUT, masquer: bool = True) -> Iterator[Morceau]:
    """Les morceaux d'un tour avec outils : le texte du modèle sort, ses appels
    s'exécutent ici et ne sortent pas tels quels. `masquer` (H2) : pour un
    modèle distant, ce qu'un outil rend part masqué, et l'écran dit combien —
    dans le doute, on masque."""
    suite: list[dict] = []
    faits = 0
    while True:
        appels: list[dict] = []
        texte = []
        for morceau in fournisseur.repondre(prompt_systeme, instruction, historique,
                                            outils=OUTILS, suite=suite):
            if morceau.type == "appel":
                appels = (morceau.donnees or {}).get("appels") or []
                continue
            if morceau.type == "reponse":
                texte.append(morceau.texte)
            yield morceau
        if not appels:
            return
        suite.append({
            "role": "assistant",
            "content": "".join(texte),
            "tool_calls": [
                {"id": a.get("id", ""), "type": "function",
                 "function": {"name": a.get("nom", ""), "arguments": a.get("arguments", "")}}
                for a in appels
            ],
        })
        for appel in appels:
            faits += 1
            if faits > plafond:
                yield Morceau(type="avis", texte=f"Plafond de {plafond} appels d'outils atteint : tour arrêté.")
                return
            resultat = executer(appel, demander, chemin_coffre)
            if masquer:
                resultat, compte = masquage.masquer(resultat)
                if compte:
                    yield Morceau(type="avis", texte=(
                        f"{compte} valeur{'s' if compte > 1 else ''} à forme de secret "
                        f"masquée{'s' if compte > 1 else ''} avant l'envoi au modèle distant."))
            suite.append({"role": "tool", "tool_call_id": appel.get("id", ""), "content": resultat})
