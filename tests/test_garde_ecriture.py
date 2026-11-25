"""Garde d'après l'accord de `harnais.ecrire` (contre-relecture de la PR #282).

Au niveau Dangereux, une écriture hors zone vers un secret se **demande** ; la
personne peut l'accorder de bonne foi. La garde d'après l'accord doit alors
refuser comme le fait la lecture : hors des zones de la session, tout élément
caché est un secret (`~/.venv/…/sitecustomize.py` s'exécuterait au prochain
lancement). Dans une zone, rien ne change : `.venv` d'un worktree s'écrit,
`.git` non.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


base = os.path.realpath(tempfile.mkdtemp(prefix="obsia-garde-"))
coffre = os.path.join(base, "coffre")
worktrees = os.path.join(base, "worktrees")
dehors = os.path.join(base, "maison")
for d in (os.path.join(coffre, "0-PROJETS"), os.path.join(worktrees, "batisseur-x"), dehors):
    os.makedirs(d)
terminal = harnais.ContexteTerminal(dossier=coffre, zones=(coffre, worktrees))
accorde = lambda demande: True  # noqa: E731


def ecrire(chemin: str) -> str:
    import json
    return harnais.executer({"nom": "ecrire", "arguments": json.dumps({"chemin": chemin, "contenu": "x\n"})},
                            accorde, coffre, "batisseur", terminal=terminal)


for chemin in (
    os.path.join(dehors, ".venv", "lib", "sitecustomize.py"),
    os.path.join(dehors, ".cache", "obsia-ui", "mcp", "s", "package.json"),
    os.path.join(dehors, ".githooks", "pre-commit"),
):
    r = ecrire(chemin)
    verifier(f"hors zone, même accordé : refusé ({chemin})",
             r.startswith("Refusé") and not os.path.exists(chemin), r)

dans = os.path.join(worktrees, "batisseur-x", ".venv", "lib", "site.py")
r = ecrire(dans)
verifier("dans un worktree : .venv s'écrit", os.path.exists(dans), r)
git = os.path.join(worktrees, "batisseur-x", ".git", "hooks", "pre-commit")
r = ecrire(git)
verifier("dans un worktree : .git reste refusé", not os.path.exists(git), r)
ordinaire = os.path.join(dehors, "projet", "note.md")
r = ecrire(ordinaire)
verifier("hors zone, sans élément caché : l'accord vaut", os.path.exists(ordinaire), r)

print(f"\n{echecs} échec(s)." if echecs else "\nToutes les vérifications passent.")
sys.exit(1 if echecs else 0)
