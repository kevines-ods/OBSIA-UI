#!/usr/bin/env python3
"""Les worktrees d'une conversation sont ceux de son projet (2026-12-27).

Un seul dossier de worktrees était connu (`OBSIA_UI_WORKTREES`) : ceux d'un autre
dépôt étaient jugés hors zone, et chaque lecture ou écriture posait une carte. Cette
suite prouve, avec de vrais dépôts Git :

  1. un projet qui a son dépôt (`PROJETS/<projet>/code`) ouvre ses worktrees, où qu'ils
     soient, et eux seuls : ni ceux d'un autre projet, ni ceux d'un autre agent ;
  2. sans projet, ou sans dépôt, le dossier réglé vaut comme avant ;
  3. un enregistrement périmé ou détourné n'ouvre rien ;
  4. le projet vient du carnet de la conversation, à défaut de son nom déclaré ;
  5. le sous-agent et les lectures d'un modèle direct suivent la même règle ;
  6. la porte des demandes d'une conversation lui transmet son projet.

Usage : python3 tests/test_worktrees_par_projet.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obsia_ui import niveaux, permissions  # noqa: E402
from obsia_ui.gestionnaire import commun, sessions as module_sessions  # noqa: E402
from obsia_ui.gestionnaire.agents import juge_la_demande, worktrees_ouverts  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if not condition else ""))
    echecs += 0 if condition else 1


temp = os.path.realpath(tempfile.mkdtemp(prefix="obsia-wt-projet-"))
coffre, reglage = os.path.join(temp, "coffre"), os.path.join(temp, "reglage")
NOMS = ["batisseur", "batisseur-bis", "codeur"]


def git(depot, *args):
    subprocess.run(["git", "-C", depot, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


def depot(relatif):
    chemin = os.path.join(coffre, relatif)
    os.makedirs(chemin)
    git(chemin, "init", "-q")
    git(chemin, "commit", "-q", "--allow-empty", "-m", "depart")
    return chemin


def worktree(source, dossier, nom):
    chemin = os.path.join(temp, dossier, nom)
    git(source, "worktree", "add", "-q", "-b", f"{dossier}/{nom}", chemin)
    return chemin


for nom in NOMS:
    os.makedirs(os.path.join(coffre, "OBSIA/IA/agents"), exist_ok=True)
    with open(os.path.join(coffre, f"OBSIA/IA/agents/{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: essai\nread_only: false\n---\n")
git_produit = os.path.join(coffre, "OBSIA")
git(git_produit, "init", "-q")
git(git_produit, "commit", "-q", "--allow-empty", "-m", "depart")
appli, autre = depot("PROJETS/Appli/code"), depot("PROJETS/Autre/code")
os.makedirs(os.path.join(coffre, "PROJETS/Notes/carnets"))
os.makedirs(os.path.join(coffre, "PROJETS/obsia"))
a_moi = worktree(appli, "appli-wt", "batisseur-essai")
a_lautre_agent = worktree(appli, "appli-wt", "codeur-essai")
au_nom_plus_long = worktree(appli, "appli-wt", "batisseur-bis-essai")
dautre_projet = worktree(autre, "autre-wt", "batisseur-essai")
du_produit = worktree(git_produit, "reglage", "batisseur-produit")


def categorie(chemin, projet, genre="edit", agent="batisseur", noms=NOMS):
    return permissions.classer(coffre, agent, False, reglage, [os.path.join(chemin, "docs/a.md")], genre,
                               noms_agents=noms, projet=projet)[0]


# --- 1. un projet qui a son dépôt ----------------------------------------------
verifier("projet : écrire dans son worktree est en zone", categorie(a_moi, "Appli") == "ecriture_zone")
verifier("… y lire aussi", categorie(a_moi, "Appli", "read") == "lecture_coffre")
verifier("… donc sans carte en Autonome", niveaux.decider(
    "autonome", categorie(a_moi, "Appli"), lecture_seule=False) == "accorder")
for libelle, chemin in (("d'un autre projet", dautre_projet), ("d'un autre agent", a_lautre_agent),
                        ("d'un agent au nom plus long", au_nom_plus_long), ("du dossier réglé", du_produit)):
    verifier(f"… pas dans le worktree {libelle}", categorie(chemin, "Appli") == "ecriture_hors_zone")
    verifier(f"… ni y lire sans question ({libelle})", categorie(chemin, "Appli", "read") == "lecture_hors_coffre")
verifier("… ni à côté du worktree", categorie(os.path.dirname(a_moi), "Appli") == "ecriture_hors_zone")
verifier("… ni sans la liste des agents", categorie(a_moi, "Appli", noms=None) == "ecriture_hors_zone")
verifier("un secret du worktree reste un secret", permissions.classer(
    coffre, "batisseur", False, reglage, [os.path.join(a_moi, ".env")], "read", noms_agents=NOMS,
    projet="Appli")[0] == "secret")
verifier("le dépôt du produit appartient au projet du même nom",
         categorie(du_produit, "obsia") == "ecriture_zone" and categorie(a_moi, "obsia") == "ecriture_hors_zone")

# --- 2. sans projet, sans dépôt --------------------------------------------------
for projet in ("", "Notes", "Inconnu", "../PROJETS/Appli", ".", ".."):
    verifier(f"projet « {projet} » : le dossier réglé, comme avant",
             categorie(du_produit, projet) == "ecriture_zone" and categorie(a_moi, projet) == "ecriture_hors_zone")

# --- 3. enregistrement périmé ou détourné -----------------------------------------
perime = worktree(appli, "appli-wt", "batisseur-perime")
shutil.rmtree(perime)
os.makedirs(perime)
verifier("un dossier remis à la place d'un worktree supprimé n'est pas une zone",
         categorie(perime, "Appli") == "ecriture_hors_zone")
os.rmdir(perime)
worktree(autre, "appli-wt", "batisseur-perime-2")
os.rename(os.path.join(temp, "appli-wt/batisseur-perime-2"), perime)
verifier("… ni le worktree d'un autre projet posé là", categorie(perime, "Appli") == "ecriture_hors_zone")
maison = os.path.join(temp, "maison")
os.makedirs(maison)
detourne = worktree(appli, "appli-wt", "batisseur-detourne")
shutil.rmtree(detourne)
os.symlink(maison, detourne)
with open(os.path.join(maison, ".git"), "w", encoding="utf-8") as f:
    f.write(f"gitdir: {appli}/.git/worktrees/batisseur-detourne\n")
verifier("un lien mis à sa place non plus, même s'il désigne le dépôt en retour",
         categorie(maison, "Appli") == "ecriture_hors_zone")
os.makedirs(os.path.join(temp, "batisseur-forge"))
with open(os.path.join(temp, "batisseur-forge/note"), "w", encoding="utf-8") as f:
    f.write(f"gitdir: {appli}/.git/worktrees/forge\n")
os.makedirs(os.path.join(appli, ".git/worktrees/forge"))
with open(os.path.join(appli, ".git/worktrees/forge/gitdir"), "w", encoding="utf-8") as f:
    f.write(os.path.join(temp, "batisseur-forge/note"))
verifier("ni un enregistrement qui désigne autre chose qu'un `.git`",
         categorie(os.path.join(temp, "batisseur-forge"), "Appli") == "ecriture_hors_zone")
with open(os.path.join(appli, ".git/worktrees/batisseur-perime/gitdir"), "wb") as f:
    f.write(b"\xff\x00")
verifier("un enregistrement illisible ne ferme pas les autres worktrees", categorie(a_moi, "Appli") == "ecriture_zone")

# --- 4. d'où vient le projet ------------------------------------------------------
for chantier, declare, attendu in (("PROJETS/Appli/carnets/2026-12-27-x.md", "Autre", "Appli"), ("", "Autre", "Autre"),
                                   ("", "", "")):
    trouve = commun.projet_de(SimpleNamespace(chantier=chantier, projet=declare))
    verifier(f"carnet « {chantier} », nom « {declare} » : « {attendu} »", trouve == attendu, trouve)

# --- 5. sous-agent et modèle direct -------------------------------------------------
config = SimpleNamespace(chemin_coffre=coffre, dossier_worktrees=reglage, dossier_donnees=os.path.join(temp, "donnees"))


def sous_agent(chemin, projet):
    demande = {"toolCall": {"kind": "edit", "locations": [{"path": os.path.join(chemin, "a.md")}]}}
    return juge_la_demande(config, "batisseur", "autonome", demande, projet)[0]


verifier("sous-agent : le worktree du projet, pas celui d'un autre",
         sous_agent(a_moi, "Appli") and not sous_agent(dautre_projet, "Appli") and not sous_agent(a_moi, ""))
zones = commun.zones_de_lecture(config, "batisseur", "Appli")
annonces = worktrees_ouverts(config, "batisseur", "Appli")
verifier("sous-agent : les worktrees annoncés sont ceux du projet, tous ouverts par le juge",
         os.path.realpath(a_moi) in annonces and os.path.realpath(dautre_projet) not in annonces
         and all(sous_agent(w, "Appli") for w in annonces), str(annonces))
verifier("modèle direct : lit dans le coffre et le worktree du projet, pas ailleurs",
         set(zones) == {coffre, a_moi}, zones)
verifier("… sans projet, le coffre et le dossier réglé",
         set(commun.zones_de_lecture(config, "batisseur", "")) == {coffre, reglage})

vrai_listdir = os.listdir


def listdir_refuse(chemin="."):
    if str(chemin).endswith("worktrees") or str(chemin) == reglage:
        raise PermissionError(13, "refusé", chemin)
    return vrai_listdir(chemin)


os.listdir = listdir_refuse
try:
    for projet, attendu in (("Appli", {coffre}), ("", {coffre, reglage})):
        try:
            rendu = set(commun.zones_de_lecture(config, "batisseur", projet)), categorie(a_moi, projet)
        except OSError as exc:
            rendu = repr(exc)
        verifier(f"liste des worktrees illisible, projet « {projet} » : aucun ne s'ouvre, le tour continue",
                 rendu == (attendu, "ecriture_hors_zone"), rendu)
finally:
    os.listdir = vrai_listdir

module_sessions.actions_importantes.BROUILLONS = ()  # l'épreuve vit dans /tmp
# --- 6. la porte des demandes d'une conversation ----------------------------------------
statuts = []
porte = SimpleNamespace(deps=SimpleNamespace(
    config=SimpleNamespace(**vars(config), openai_base_url="http://127.0.0.1:1/v1", delai_permission=0),
    magasin=SimpleNamespace(demander_permission=lambda s, t, p, statut, delai=None: statuts.append(statut)),
    journal_demandes=None))
module_sessions.ntfy.prevenir = lambda *a, **k: None
porte._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(porte)


def porte_rend(outil, chantier, **plus):
    session = SimpleNamespace(agent="batisseur", fournisseur="acp", niveau="autonome", chantier=chantier, projet="")
    module_sessions.SessionsMixin._demander_permission(
        porte, session, SimpleNamespace(agent="batisseur", instruction="x"),
        {"toolCall": outil, "options": [{"optionId": "o", "kind": "allow_once"}], **plus})
    return statuts[-1]


ecrit = {"kind": "edit", "title": "Écrire", "locations": [{"path": os.path.join(a_moi, "a.md")}]}
verifier("conversation du projet, en Autonome : aucune carte", porte_rend(ecrit, "PROJETS/Appli/carnets/x.md") == "acceptee_auto")
verifier("… d'un autre projet : une carte", porte_rend(ecrit, "PROJETS/Autre/carnets/x.md") == "en_attente")
efface = {"kind": "execute", "title": "Lancer", "rawInput": {"command": f"rm {a_moi}/a.md"}}
verifier("modèle direct en ligne : il supprime dans le worktree du projet sans carte",
         porte_rend(efface, "PROJETS/Appli/carnets/x.md") == "acceptee_auto")
verifier("… une carte dans un autre projet", porte_rend(efface, "PROJETS/Autre/carnets/x.md") == "en_attente")

shutil.rmtree(temp)
print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
