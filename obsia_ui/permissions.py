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


def zones_autorisees(
    chemin_coffre: str, nom_agent: str, dossier_worktrees: str = ""
) -> list[str]:
    """Chemins absolus et résolus (realpath) des zones où l'agent **écrit**,
    selon le §7.3 du contrat actuel (la mémoire vit dans le coffre parent) :

    - `0-EN-VRAC/`, `0-SAVOIRS/`, `_MAINTENANCE/`, `0-PROJETS/` (en entier,
      décision de l'utilisateur : chaque écriture lui est de toute façon
      demandée) ;
    - `0-MEMOIRES/préférences/`, `0-MEMOIRES/<nom_agent>/expériences/` (jamais
      celles d'un autre agent), `0-PERSONNELS/profil-utilisateur.md` ;
    - `OBSIA/brouillon/`, et l'ancien `OBSIA/mémoire/<nom_agent>/` tant que la
      clause de transition du contrat court ;
    - les worktrees de l'agent, `<dossier_worktrees>/<nom_agent>-*`, quand le
      dossier est configuré (`OBSIA_UI_WORKTREES`).

    `nom_agent` est celui du **tour** (`tour.agent`), jamais celui de la
    session : depuis la phase 4 (US-10), un tour né d'une délégation porte
    l'agent du délégataire, et un délégataire n'écrit que chez lui.
    """
    def r(*morceaux: str) -> str:
        return os.path.realpath(os.path.join(chemin_coffre, *morceaux))

    zones = [
        r("0-EN-VRAC"), r("0-SAVOIRS"), r("_MAINTENANCE"), r("0-PROJETS"),
        r("0-MEMOIRES", "préférences"), r("0-MEMOIRES", nom_agent, "expériences"),
        r("0-PERSONNELS", "profil-utilisateur.md"),
        r("OBSIA", "brouillon"), r("OBSIA", "mémoire", nom_agent),
    ]
    if dossier_worktrees and os.path.isdir(dossier_worktrees):
        for nom in sorted(os.listdir(dossier_worktrees)):
            if nom.startswith(nom_agent + "-"):
                zones.append(os.path.realpath(os.path.join(dossier_worktrees, nom)))
    return zones


def _dans(candidat: str, zone: str) -> bool:
    # Préfixe de **dossier**, pas de chaîne : `mémoire/assistant-2` ne passe
    # pas pour `mémoire/assistant`.
    return candidat == zone or candidat.startswith(zone + os.sep)


def chemin_autorise(
    chemin_coffre: str, nom_agent: str, chemin: str, dossier_worktrees: str = ""
) -> str:
    """Vérifie un chemin **déjà absolu** à écrire et le rend résolu, ou lève
    HorsZone. `realpath()` résout `../` et les liens avant la comparaison."""
    candidat = os.path.realpath(chemin)
    for zone in zones_autorisees(chemin_coffre, nom_agent, dossier_worktrees):
        if _dans(candidat, zone):
            return candidat
    raise HorsZone(
        f"« {chemin} » sort des zones où l'agent « {nom_agent} » écrit."
    )


def chemin_lisible(
    chemin_coffre: str, nom_agent: str, chemin: str, dossier_worktrees: str = ""
) -> str:
    """Un chemin à **lire** : tout le coffre (§7.2), et les worktrees de l'agent."""
    candidat = os.path.realpath(chemin)
    zones = [os.path.realpath(chemin_coffre)] + [
        z for z in zones_autorisees(chemin_coffre, nom_agent, dossier_worktrees)
        if dossier_worktrees and _dans(z, os.path.realpath(dossier_worktrees))
    ]
    for zone in zones:
        if _dans(candidat, zone):
            return candidat
    raise HorsZone(f"« {chemin} » sort du coffre : sa lecture ne se demande pas.")


#: Les genres ACP qui ne font que lire ; tout autre genre est jugé comme une
#: écriture — un genre inconnu ne passe pas pour inoffensif.
GENRES_QUI_LISENT = ("read", "search")
#: Les genres qui écrivent forcément un fichier : sans chemin, refus.
GENRES_QUI_ECRIVENT = ("edit", "write")


def juger(
    chemin_coffre: str,
    nom_agent: str,
    lecture_seule: bool,
    dossier_worktrees: str,
    chemins: list[str],
    genre: str,
) -> str:
    """La raison d'un refus d'office, ou `""` si la question peut être posée.

    Un seul chemin hors zone suffit à refuser. Un agent `read_only: true`
    n'écrit nulle part (§2). Une écriture qui ne nomme aucun fichier est
    refusée : accorder serait accorder à l'aveugle.
    """
    lit = genre in GENRES_QUI_LISENT
    if not chemins:
        if genre in GENRES_QUI_ECRIVENT:
            return (
                "la demande annonce une écriture sans nommer de fichier, "
                "et rien d'invérifiable ne s'accorde."
            )
        return ""
    for chemin in chemins:
        try:
            if lit:
                chemin_lisible(chemin_coffre, nom_agent, chemin, dossier_worktrees)
            elif lecture_seule:
                return f"l'agent « {nom_agent} » est en lecture seule : il n'écrit nulle part."
            else:
                chemin_autorise(chemin_coffre, nom_agent, chemin, dossier_worktrees)
        except HorsZone as exc:
            return str(exc)
    return ""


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
