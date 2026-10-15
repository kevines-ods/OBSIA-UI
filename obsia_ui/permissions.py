"""Les zones d'écriture du §2 de VAULT-CONTRACT.md — appliquées ici côté
serveur, jamais laissées à la confiance du modèle.

Point central de cette tranche (1b) : la fuite qu'AIo a connue venait de
droits posés sur l'agent, partagé entre sessions, plutôt que sur la
session elle-même. Ici, les zones se recalculent à partir de
`session.agent` à chaque vérification — rien n'est mis en cache sur un
objet partagé entre sessions.

**Phase 6** : la règle n'a pas bougé, son **entrée** si. Le chemin venait d'un
bloc ```action, relatif à la racine du coffre et vérifié *avant* d'être proposé ;
il vient désormais d'une demande de permission d'agent ACP, **absolue**
(`chemin_autorise`), et il est vérifié *avant* que la question ne soit posée à
l'utilisateur. Ce module reste le seul endroit qui décide ce qu'est une zone —
l'appelant, lui, a changé.
"""

from __future__ import annotations

import os


class HorsZone(Exception):
    """Le chemin demandé sort des zones que le §2 autorise pour cet agent."""


def zones_autorisees(chemin_coffre: str, nom_agent: str) -> list[str]:
    """Chemins absolus et résolus (realpath) des deux zones directes du §2 —
    `brouillon/` (sans restriction) et `mémoire/<nom_agent>/` (jamais un
    autre agent). `IA/skills/` (créateur-de-skill) n'entre pas dans le
    périmètre de cette tranche.

    `nom_agent` est celui du **tour** (`tour.agent`), jamais celui de la
    session : depuis la phase 4 (US-10), un tour né d'une délégation porte
    l'agent du délégataire, et un délégataire n'écrit que chez lui.
    """
    racine_obsia = os.path.join(chemin_coffre, "OBSIA")
    return [
        os.path.realpath(os.path.join(racine_obsia, "brouillon")),
        os.path.realpath(os.path.join(racine_obsia, "mémoire", nom_agent)),
    ]


def chemin_autorise(chemin_coffre: str, nom_agent: str, chemin: str) -> str:
    """Vérifie un chemin **déjà absolu** et le rend résolu, ou lève HorsZone.

    C'est la forme dont la phase 6 a besoin : la demande de permission d'un
    agent ACP porte des chemins **absolus** (`locations[].path`, et le
    `file_path` de son outil), pas un chemin relatif à la racine comme le
    faisait le bloc ```action de la phase 1. La règle, elle, ne change pas —
    `realpath()` résout `../` avant la comparaison, et la comparaison se fait
    sur un **préfixe de dossier**, pas de chaîne : `mémoire/assistant-2` ne
    doit pas passer pour `mémoire/assistant`.
    """
    candidat = os.path.realpath(chemin)
    for zone in zones_autorisees(chemin_coffre, nom_agent):
        if candidat == zone or candidat.startswith(zone + os.sep):
            return candidat
    raise HorsZone(
        f"« {chemin} » sort des zones autorisées pour l'agent "
        f"« {nom_agent} » (brouillon/, mémoire/{nom_agent}/)."
    )


def resoudre_chemin_ecriture(chemin_coffre: str, nom_agent: str, chemin_relatif: str) -> str:
    """Résout `chemin_relatif` (donné par le modèle, donc jamais fiable tel
    quel) en chemin absolu, et lève HorsZone s'il tombe hors des zones
    autorisées — traversée de répertoire (`../`) comprise, puisque
    realpath() la résout avant la comparaison.
    """
    racine_obsia = os.path.join(chemin_coffre, "OBSIA")
    return chemin_autorise(
        chemin_coffre, nom_agent, os.path.join(racine_obsia, chemin_relatif)
    )


#: Les clés sous lesquelles un agent ACP a été vu nommer le fichier qu'il
#: s'apprête à écrire dans `rawInput`. `file_path` est celle qu'un vrai agent a
#: produite (docs/ACP.md, relevé du 2026-10-15) ; les deux autres sont les
#: écritures voisines du même mot, gardées parce qu'un autre agent les
#: emploiera sans que rien ne l'en empêche. En ajouter une n'affaiblit rien :
#: tout chemin trouvé est **vérifié**, et c'est `locations[].path` qui fait foi
#: quand il est là.
_CLES_DE_CHEMIN = ("file_path", "filePath", "path")


def chemins_demandes(demande: dict) -> list[str]:
    """Les chemins qu'une demande de permission veut toucher, sans doublon.

    Lit `toolCall.locations[].path` (le protocole y met les fichiers concernés)
    **et** les clés de `toolCall.rawInput` : la première forme est la bonne, la
    seconde existe parce qu'un agent qui oublie `locations` ne doit pas se
    retrouver, pour autant, au-dessus de la règle des zones. Une demande qui
    ne nomme **aucun** chemin ne touche aucun fichier connu : c'est à
    l'appelant de dire ce qu'il en fait (cf. server.py) — cette fonction ne
    juge pas.
    """
    outil = (demande or {}).get("toolCall") or {}
    if not isinstance(outil, dict):
        return []
    trouves: list[str] = []
    lieux = outil.get("locations")
    if isinstance(lieux, list):
        for lieu in lieux:
            chemin = lieu.get("path") if isinstance(lieu, dict) else None
            if isinstance(chemin, str) and chemin and chemin not in trouves:
                trouves.append(chemin)
    entree = outil.get("rawInput")
    if isinstance(entree, dict):
        for cle in _CLES_DE_CHEMIN:
            chemin = entree.get(cle)
            if isinstance(chemin, str) and chemin and chemin not in trouves:
                trouves.append(chemin)
    return trouves


def apercu_de_la_demande(demande: dict) -> str:
    """Le texte que l'agent a mis dans sa demande, borné.

    Sert à montrer **ce qui sera écrit** avant l'accord : un agent qui écrit
    un fichier joint un diff (`content` de type `diff`) ou le contenu brut.
    On ne compose rien, on ne juge rien — on borne, parce que ce texte vient
    de l'agent et part dans un écran.
    """
    outil = (demande or {}).get("toolCall") or {}
    if not isinstance(outil, dict):
        return ""
    morceaux = outil.get("content")
    if isinstance(morceaux, dict):
        morceaux = [morceaux]
    if not isinstance(morceaux, list):
        return ""
    for morceau in morceaux:
        if not isinstance(morceau, dict):
            continue
        for cle in ("newText", "text"):
            texte = morceau.get(cle)
            if isinstance(texte, str) and texte:
                return texte[:1000]
    return ""
