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
    """Le troisième argument est le **niveau** depuis le 2026-11-14 : `True`
    (l'ancien `ecrire`) vaut confiance, `False` vaut prudent."""
    niveau = ecrire if isinstance(ecrire, str) else ("confiance" if ecrire else "prudent")
    return juge_la_demande(FauxConfig(), nom, niveau, dem)[0]


chez_lui = os.path.join(worktrees, "assistant-essai")
os.makedirs(chez_lui)
# Sans la liste des agents du coffre, le juge n'ouvre aucun worktree.
os.makedirs(chemin("OBSIA", "IA", "agents"))


def au_travail(*morceaux):
    """O2 : un chemin d'un worktree de l'agent — la seule zone d'écriture."""
    return os.path.join(chez_lui, *morceaux)


# ---- avec le droit d'écrire (niveau confiance depuis le 2026-11-14) ----------
verifier(
    "écrire dans un worktree de l'agent est accordé",
    accorde(True, demande("write", au_travail("note.md"))),
)
verifier(
    "écrire dans EN-VRAC est REFUSÉ : les constats passent par le compte rendu (O2)",
    not accorde(True, demande("write", chemin("EN-VRAC", "note.md"))),
)
verifier(
    "écrire dans _MAINTENANCE est REFUSÉ (O2) : l'interface y pose ses témoins, pas le sous-agent",
    not accorde(True, demande("write", chemin("_MAINTENANCE", "2026-11-04-apercu.md"))),
)
verifier(
    "écrire dans PROJETS est REFUSÉ dans cette voie",
    not accorde(True, demande("write", chemin("PROJETS", "un-projet", "carnets", "2026-11-04-x.md"))),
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
    not accorde(True, demande("write", chemin("MEMOIRES", "un-autre", "expériences", "x.md"))),
)
verifier(
    "écrire dans les mémoires de l'agent du tour est REFUSÉ (O2)",
    not accorde(True, demande("write", chemin("MEMOIRES", "assistant", "expériences", "x.md"))),
)
# Les deux surfaces propres à la personne, communes à tous les agents : un
# délégué ne les écrit pas sans témoin jusqu'à T3b.
verifier(
    "écrire MEMOIRES/préférences/ est REFUSÉ à cette voie (surface de la personne)",
    not accorde(True, demande("write", chemin("MEMOIRES", "préférences", "2026-11-04-x.md"))),
)
verifier(
    "écrire PERSONNELS/profil-utilisateur.md est REFUSÉ à cette voie (surface de la personne)",
    not accorde(True, demande("write", chemin("PERSONNELS", "profil-utilisateur.md"))),
)
# Lire n'est pas écrire : la restriction de `PROJETS/` ne doit pas fermer la
# lecture des carnets et des plans, dont le sous-agent a besoin pour travailler.
verifier(
    "LIRE dans PROJETS reste accordé (la restriction ne parle que d'écriture)",
    accorde(True, demande("read", chemin("PROJETS", "un-projet", "carnets", "2026-11-04-x.md"))),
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
    "autonome lit hors du coffre, mais jamais les données de l'interface",
    accorde("autonome", demande("read", os.path.join(worktrees, "voisin.md")))
    and not accorde("autonome", demande("read", os.path.join(donnees, "sessions.json"))),
)
verifier(
    "un chemin relatif n'est pas jugeable : refusé",
    not accorde(True, demande("write", "EN-VRAC/relatif.md")),
)
verifier(
    "une commande reste refusée, même avec le droit d'écrire (shell est à deny)",
    not accorde(True, demande("execute", au_travail("x.md"))),
)
verifier(
    "lire dans le coffre est accordé",
    accorde(True, demande("read", chemin("SAVOIRS", "un-savoir.md"))),
)

# ---- sans le droit d'écrire -------------------------------------------------
verifier(
    "sans `ecrire` : écrire dans une zone est refusé",
    not accorde(False, demande("write", au_travail("note.md"))),
)
verifier(
    "sans `ecrire` : lire reste accordé",
    accorde(False, demande("read", chemin("SAVOIRS", "un-savoir.md"))),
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
    not accorde(True, demande("write", au_travail("x.md")), nom=""),
)

# ---- les contournements de chemin -------------------------------------------
lien = au_travail("vers-ailleurs.md")
if not os.path.islink(lien):
    os.symlink("/tmp/t3a-ailleurs.md", lien)
verifier(
    "un lien symbolique posé dans une zone ne mène pas hors de la zone",
    not accorde(True, demande("write", lien)),
)
verifier(
    "`..` dans un chemin de zone ne ressort pas de la zone",
    not accorde(True, demande("write", au_travail("..", "..", "AGENTS.md"))),
)
verifier(
    "un déplacement dont la destination sort de la zone est refusé",
    not accorde(True, demande("move", au_travail("a.md"), "/tmp/b.md")),
)
verifier(
    "un déplacement de zone à zone est accordé",
    accorde(True, demande("move", au_travail("a.md"), au_travail("docs", "a.md"))),
)
# Un `apply_patch` arrive avec `kind = "edit"` et **deux** lieux : le fichier et,
# pour une mise à jour qui déplace, `movePath`. La destination doit être jugée.
verifier(
    "un patch de zone vers PROJETS est refusé (la destination movePath est jugée)",
    not accorde(True, demande("edit", au_travail("a.md"),
                              chemin("PROJETS", "p", "carnets", "a.md"))),
)
verifier(
    "un patch de zone vers zone est accordé",
    accorde(True, demande("edit", au_travail("a.md"), au_travail("docs", "a.md"))),
)

# opencode v2.0.32 nomme les deux lieux ; un agent qui ne nommerait la destination
# que dans `rawInput`, à la racine ou fichier par fichier, est jugé pareil.
for niveau in ("confiance", "autonome"):
    for cle in ("movePath", "move_path"):
        for legende, brut in (
            ("à la racine", lambda vise: {"filePath": au_travail("a.md"), cle: vise}),
            ("dans files[]", lambda vise: {"files": [{"filePath": au_travail("c.md")},
                                                     {"filePath": au_travail("a.md"), cle: vise}]}),
        ):
            for ou, vise in (("le coffre", chemin("SAVOIRS", "a.md")), ("ailleurs", "/tmp/ailleurs.md")):
                verifier(
                    f"{niveau} : déplacer vers {ou} est refusé ({cle} {legende})",
                    not accorde(niveau, demande("edit", au_travail("a.md"), brut=brut(vise))),
                )
            verifier(
                f"{niveau} : déplacer dans le worktree reste accordé ({cle} {legende})",
                accorde(niveau, demande("edit", au_travail("a.md"), brut=brut(au_travail("b.md")))),
            )

# ---- la barrière doit régler TOUTES les catégories d'écriture ----------------
# opencode v2.0.32 range apply_patch dans une catégorie `patch`, distincte de
# write/edit : laissée non réglée, elle écrivait et déplaçait sans demande.
# `kind` vaut « edit » côté ACP, donc le juge l'accepterait — mais il ne serait
# jamais appelé.
import json  # noqa: E402
import obsia_ui.sous_agents as sous_agents  # noqa: E402


def permission_posee(environnement):
    return json.loads(environnement["OPENCODE_CONFIG_CONTENT"]).get("permission") or {}


ecriture = permission_posee(sous_agents.barriere_ecriture_opencode({}))
verifier(
    "la barrière d'écriture règle aussi `patch` à ask (apply_patch a sa propre catégorie)",
    ecriture.get("patch") == "ask",
    f"{ecriture}",
)
lecture = permission_posee(sous_agents.barriere_opencode({}))
verifier(
    "la barrière de lecture seule règle `patch` à deny",
    lecture.get("patch") == "deny",
    f"{lecture}",
)

# opencode v2.0.32 expose `execute` (Code Mode, qui appelle d'autres outils par
# `tools[...]`) et le barème par défaut est `allow` pour toute action non nommée.
# Aucune voie mesurée aujourd'hui (le catalogue Code Mode est vide quand les MCP
# sont coupés, et la voie déléguée n'en transmet aucun), donc c'est de la
# défense en profondeur : la clé doit être là, et le juge refuse déjà le genre.
for nom, permission in (("écriture", ecriture), ("lecture seule", lecture)):
    verifier(
        f"la barrière de {nom} ferme aussi `execute` (Code Mode) : deny",
        permission.get("execute") == "deny",
        f"{permission}",
    )

# ---- la voie déléguée n'accepte qu'un accord valable pour CETTE demande -----
from obsia_ui.providers.acp import _option_de, _resultat_de_permission  # noqa: E402

toujours = [{"optionId": "always-1", "kind": "allow_always"},
            {"optionId": "reject-always", "kind": "reject_always"}]
une_fois = [{"optionId": "once-1", "kind": "allow_once"},
            {"optionId": "reject-once", "kind": "reject_once"}]
verifier(
    "en voie déléguée, un agent qui n'offre que allow_always obtient un refus, pas un laissez-passer",
    _option_de("allow", toujours, une_seule_fois=True) is None,
)
verifier(
    "en voie déléguée, l'accord « une fois » reste pris quand il est offert",
    _option_de("allow", une_fois, une_seule_fois=True) == "once-1",
)
verifier(
    "en voie déléguée, la réponse à un agent qui n'offre que always est `cancelled`",
    _resultat_de_permission({"options": toujours}, lambda d: True, une_seule_fois=True)
    == {"outcome": {"outcome": "cancelled"}},
)
verifier(
    "dans la boucle principale, allow_always reste accepté (Kev l'a choisi sur la carte)",
    _option_de("allow", toujours) == "always-1",
)

print()
if echecs:
    print(f"{echecs} vérification(s) en échec.")
else:
    print("Toutes les vérifications passent.")
sys.exit(1 if echecs else 0)
