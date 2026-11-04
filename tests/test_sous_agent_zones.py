#!/usr/bin/env python3
"""T3a — le sous-agent n'écrit que dans les zones du §7.3, pas « dans le coffre ».

Le rappel de permission du sous-agent n'accordait que ce qui est **dans le
coffre** : `OBSIA/` — le contrat, l'index des agents, les fiches — passait donc
pour une zone d'écriture. Le contrat `AGENTS.md` est bien chargé dans son dossier,
mais un contrat qu'on peut ignorer n'est pas une barrière : l'interface doit
refuser ce qu'un écrivain à la main n'aurait pas le droit d'écrire.

La règle n'est pas réécrite ici : `juge_la_demande` appelle
`permissions.classer`, **le même juge que la boucle principale**. Ce qui change
d'une voie à l'autre est seulement quelles catégories celle-ci accepte. Cette
suite tient donc aussi la non-divergence : une catégorie refusée à la boucle
principale est refusée au sous-agent.

Usage : python3 tests/test_sous_agent_zones.py
"""

from __future__ import annotations

import os
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui.gestionnaire.agents import juge_la_demande  # noqa: E402

echecs = 0
coffre = tempfile.mkdtemp(prefix="obsia-t3a-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-t3a-donnees-")
worktrees = tempfile.mkdtemp(prefix="obsia-t3a-wt-")


class FauxConfig:
    """Ce que `juge_la_demande` lit d'une configuration."""

    chemin_coffre = coffre
    dossier_donnees = donnees
    dossier_worktrees = worktrees


def chemin(*morceaux):
    return os.path.join(coffre, *morceaux)


def demande(kind, *chemins, brut=None):
    outil = {"kind": kind, "locations": [{"path": c} for c in chemins]}
    if brut is not None:
        outil["rawInput"] = brut
    return {"toolCall": outil}


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


def accorde(ecrire, dem, nom="assistant"):
    return juge_la_demande(FauxConfig(), nom, ecrire, dem)[0]


# ---- avec le droit d'écrire (version `ecrire`) ------------------------------
verifier(
    "écrire dans 0-EN-VRAC est accordé",
    accorde(True, demande("write", chemin("0-EN-VRAC", "note.md"))),
)
verifier(
    "écrire dans _MAINTENANCE est accordé (preview et copies datées y vivent)",
    accorde(True, demande("write", chemin("_MAINTENANCE", "2026-11-04-apercu.md"))),
)
verifier(
    "écrire dans 0-PROJETS est REFUSÉ dans cette voie : la boucle principale y "
    "écrit avec Kev qui valide, ici personne ne le fait (viendra avec T3b)",
    not accorde(True, demande("write", chemin("0-PROJETS", "un-projet", "carnets", "2026-11-04-x.md"))),
)
verifier(
    "écrire dans le brouillon de OBSIA/ est refusé aussi",
    not accorde(True, demande("write", chemin("OBSIA", "brouillon", "idee.md"))),
)
verifier(
    "écrire dans OBSIA/ est REFUSÉ — c'est le défaut d'avant",
    not accorde(True, demande("write", chemin("OBSIA", "IA", "agents", "assistant.md"))),
)
verifier(
    "écrire le contrat OBSIA/AGENTS.md est refusé",
    not accorde(True, demande("edit", chemin("OBSIA", "AGENTS.md"))),
)
verifier(
    "écrire dans les mémoires d'un autre agent est refusé",
    not accorde(True, demande("write", chemin("0-MEMOIRES", "un-autre", "expériences", "x.md"))),
)
verifier(
    "écrire dans les mémoires de l'agent du tour est accordé",
    accorde(True, demande("write", chemin("0-MEMOIRES", "assistant", "expériences", "x.md"))),
)
verifier(
    "écrire hors du coffre est refusé",
    not accorde(True, demande("write", "/tmp/ailleurs.md")),
)
verifier(
    "écrire dans les données de l'interface est refusé, même dans un dossier voisin",
    not accorde(True, demande("write", os.path.join(donnees, "sessions.json"))),
)
verifier(
    "un chemin relatif n'est pas jugeable : refusé",
    not accorde(True, demande("write", "0-EN-VRAC/relatif.md")),
)
verifier(
    "une commande reste refusée, même avec le droit d'écrire (shell est à deny)",
    not accorde(True, demande("execute", chemin("0-EN-VRAC", "x.md"))),
)
verifier(
    "lire dans le coffre est accordé",
    accorde(True, demande("read", chemin("0-SAVOIRS", "un-savoir.md"))),
)

# ---- sans le droit d'écrire -------------------------------------------------
verifier(
    "sans `ecrire` : écrire dans une zone est refusé",
    not accorde(False, demande("write", chemin("0-EN-VRAC", "note.md"))),
)
verifier(
    "sans `ecrire` : lire reste accordé",
    accorde(False, demande("read", chemin("0-SAVOIRS", "un-savoir.md"))),
)
verifier(
    "sans `ecrire` : lire hors du coffre est refusé",
    not accorde(False, demande("read", "/etc/passwd")),
)

# ---- le même juge que la boucle principale ----------------------------------
verifier(
    "une demande informe (aucun chemin) n'accorde rien",
    not accorde(True, {"toolCall": {"kind": "write"}}),
)
verifier(
    "un contenu joint à une lecture est traité comme une écriture, et jugé aux zones",
    not accorde(True, demande("read", chemin("OBSIA", "IA", "x.md"), brut={"content": "..."})),
)
verifier(
    "un nom d'agent invalide ne donne aucune zone : refus d'écriture",
    not accorde(True, demande("write", chemin("0-EN-VRAC", "x.md")), nom=""),
)

# ---- les contournements de chemin -------------------------------------------
os.makedirs(chemin("0-EN-VRAC"), exist_ok=True)
lien = chemin("0-EN-VRAC", "vers-ailleurs.md")
if not os.path.islink(lien):
    os.symlink("/tmp/t3a-ailleurs.md", lien)
verifier(
    "un lien symbolique posé dans une zone ne mène pas hors de la zone",
    not accorde(True, demande("write", lien)),
)
verifier(
    "`..` dans un chemin de zone ne ressort pas de la zone",
    not accorde(True, demande("write", chemin("0-EN-VRAC", "..", "OBSIA", "AGENTS.md"))),
)
verifier(
    "un déplacement dont la destination sort de la zone est refusé",
    not accorde(True, demande("move", chemin("0-EN-VRAC", "a.md"), "/tmp/b.md")),
)
verifier(
    "un déplacement de zone à zone est accordé",
    accorde(True, demande("move", chemin("0-EN-VRAC", "a.md"), chemin("_MAINTENANCE", "a.md"))),
)

print()
if echecs:
    print(f"{echecs} vérification(s) en échec.")
    sys.exit(1)
print("Toutes les vérifications passent.")
