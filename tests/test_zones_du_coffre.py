"""Les zones de permission suivent le contrat actuel (retour d'usage, 2026-10-31).

Les zones étaient figées sur l'ancien contrat (`OBSIA/brouillon/`,
`OBSIA/mémoire/<agent>/`) et s'appliquaient à toute demande, lecture comprise :
lire un carnet de `0-PROJETS/`, ou écrire dans un worktree, était refusé
d'office, sans que la question soit posée. Ce que cette suite prouve, sur la
fonction que le serveur appelle (`permissions.juger`) :

  1. une lecture est jugée recevable partout dans le coffre, jamais hors ;
  2. une écriture l'est dans les zones du contrat — `0-EN-VRAC/`, `0-SAVOIRS/`,
     `_MAINTENANCE/`, `0-PROJETS/`, `0-MEMOIRES/préférences/`, les
     `expériences/` de son seul agent, le profil, `OBSIA/brouillon/`, l'ancien
     `OBSIA/mémoire/<agent>/` (transition) et les worktrees `<agent>-*` ;
  3. hors de ces zones, ou pour un autre agent, ou pour un agent en lecture
     seule, l'écriture est refusée — `../` et liens symboliques résolus avant ;
  4. une écriture qui ne nomme aucun fichier reste refusée.

« Recevable » veut dire que la question est posée : l'accord reste humain.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui.permissions import juger  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


base = tempfile.mkdtemp(prefix="obsia-zones-")
coffre = os.path.join(base, "coffre")
worktrees = os.path.join(base, "worktrees")
for d in ("0-PROJETS/demo/carnets", "0-MEMOIRES/préférences", "0-MEMOIRES/batisseur/expériences",
          "0-MEMOIRES/assistant/expériences", "0-PERSONNELS", "0-DOCUMENTS", "OBSIA/IA/agents",
          "OBSIA/brouillon", "0-EN-VRAC", "0-SAVOIRS", "_MAINTENANCE"):
    os.makedirs(os.path.join(coffre, d), exist_ok=True)
for d in ("batisseur-demo", "assistant-demo"):
    os.makedirs(os.path.join(worktrees, d), exist_ok=True)
dehors = os.path.join(base, "dehors")
os.makedirs(dehors)
os.symlink(dehors, os.path.join(coffre, "0-PROJETS", "lien-dehors"))


def c(*morceaux: str) -> str:
    return os.path.join(coffre, *morceaux)


def j(chemin, genre="edit", agent="batisseur", lecture_seule=False, chemins=None):
    return juger(coffre, agent, lecture_seule, worktrees,
                 [chemin] if chemins is None else chemins, genre)


# --- 1. lecture --------------------------------------------------------------
for chemin in (c("0-PROJETS", "demo", "carnets", "x.md"), c("0-PERSONNELS", "note.md"),
               c("OBSIA", "IA", "agents", "batisseur.md"), c("0-MEMOIRES", "assistant", "expériences", "x.md")):
    verifier(f"lecture recevable : {os.path.relpath(chemin, coffre)}", j(chemin, "read") == "", j(chemin, "read"))
verifier("lecture d'un worktree de son agent recevable",
         j(os.path.join(worktrees, "batisseur-demo", "a.py"), "read") == "")
verifier("lecture hors du coffre refusée", j("/etc/passwd", "read") != "")
verifier("lecture par un lien qui sort du coffre refusée",
         j(c("0-PROJETS", "lien-dehors", "x"), "read") != "")
verifier("lecture d'un agent en lecture seule recevable",
         j(c("0-PROJETS", "demo", "x.md"), "read", lecture_seule=True) == "")

# --- 2. écriture dans les zones ----------------------------------------------
for morceaux in (("0-EN-VRAC", "n.md"), ("0-SAVOIRS", "n.md"), ("_MAINTENANCE", "n.md"),
                 ("0-PROJETS", "demo", "carnets", "c.md"), ("0-PROJETS", "demo", "code", "a.py"),
                 ("0-MEMOIRES", "préférences", "p.md"), ("0-MEMOIRES", "batisseur", "expériences", "e.md"),
                 ("0-PERSONNELS", "profil-utilisateur.md"), ("OBSIA", "brouillon", "b.md"),
                 ("OBSIA", "mémoire", "batisseur", "m.md")):
    chemin = c(*morceaux)
    verifier(f"écriture recevable : {'/'.join(morceaux)}", j(chemin) == "", j(chemin))
verifier("écriture dans un worktree de son agent recevable",
         j(os.path.join(worktrees, "batisseur-demo", "a.py")) == "")

# --- 3. écriture refusée -----------------------------------------------------
for morceaux in (("0-MEMOIRES", "assistant", "expériences", "e.md"), ("0-PERSONNELS", "autre.md"),
                 ("0-DOCUMENTS", "d.md"), ("OBSIA", "IA", "agents", "batisseur.md"),
                 ("OBSIA", "mémoire", "assistant", "m.md"), ("0-MEMOIRES", "batisseur", "autre.md"),
                 ("0-PROJETS", "demo", "..", "..", "0-DOCUMENTS", "d.md"),
                 ("0-PROJETS", "lien-dehors", "x")):
    chemin = c(*morceaux)
    verifier(f"écriture refusée : {'/'.join(morceaux)}", j(chemin) != "")
verifier("écriture dans le worktree d'un autre agent refusée",
         j(os.path.join(worktrees, "assistant-demo", "a.py")) != "")
verifier("écriture hors du coffre refusée", j("/etc/passwd") != "")
verifier("écriture d'un agent en lecture seule refusée, même en zone",
         j(c("0-PROJETS", "demo", "x.md"), lecture_seule=True) != "")
verifier("sans dossier de worktrees configuré, un worktree est refusé",
         juger(coffre, "batisseur", False, "", [os.path.join(worktrees, "batisseur-demo", "a")], "edit") != "")
verifier("genre inconnu jugé comme une écriture",
         j(c("0-DOCUMENTS", "d.md"), "delete") != "" and j(c("0-PROJETS", "x"), "delete") == "")
verifier("un seul chemin hors zone suffit à refuser",
         j(None, chemins=[c("0-PROJETS", "a"), c("0-DOCUMENTS", "b")]) != "")

# --- 4. écriture sans fichier ------------------------------------------------
verifier("écriture qui ne nomme aucun fichier refusée", j(None, chemins=[]) != "")
verifier("exécution sans fichier : rien à juger", j(None, "execute", chemins=[]) == "")

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
