"""Liste blanche des commandes d'un modèle distant (2026-11-20).

Décision de l'utilisateur : au niveau autonome, une commande qu'un modèle
distant fait lancer par le harnais passe sans carte si **chacun** de ses
morceaux est sur la liste (`niveaux.GIT_SANS_CARTE`, `COMMANDES_SANS_CARTE`,
les tests du projet). SSH reste demandé. Hors liste, ou en dessous
d'autonome, rien ne change. Liste unique, verrouillée ici.

Usage : python3 tests/test_liste_blanche_commandes.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import niveaux  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


verifier("la liste git est celle décidée",
         niveaux.GIT_SANS_CARTE == ("status", "diff", "log", "show", "add", "commit", "push", "pull", "fetch"),
         str(niveaux.GIT_SANS_CARTE))
verifier("ssh n'est pas sur la liste", "ssh" not in niveaux.COMMANDES_SANS_CARTE)

PERMISES = ["git status", "git commit -m 'x'", "cd code && git diff", "ls -la", "pwd",
            "python3 tests/test_x.py", "pytest -q", "python3 -m pytest", "git push origin batisseur/x"]
DEMANDEES = ["cat .env", "ssh hote ls", "git status; rm -rf /", "git push > /tmp/x", "echo $(id)",
             "git log `id`", "FOO=1 git status", "python3 tests/../x.py", "python3 -c 'import os'",
             "git reset --hard", "git status | sh", ""]
for c in PERMISES:
    verifier(f"sans carte : {c!r}", niveaux.commande_sans_carte(c))
for c in DEMANDEES:
    verifier(f"demandée : {c!r}", not niveaux.commande_sans_carte(c))

d = lambda niveau, c, local=False, harnais=True: niveaux.decider(
    niveau, "commande", lecture_seule=False, modele_local=local, harnais=harnais, commande=c)
verifier("autonome + distant + commande de la liste : accordée", d("autonome", "git status") == niveaux.ACCORDER)
verifier("autonome + distant + hors liste : demandée", d("autonome", "cat .env") == niveaux.DEMANDER)
verifier("autonome + distant + ssh : demandée", d("autonome", "ssh hote uptime") == niveaux.DEMANDER)
verifier("confiance : la liste ne change rien", d("confiance", "git status") == niveaux.DEMANDER,
         d("confiance", "git status"))
verifier("sans le harnais (agent ACP) : inchangé", d("autonome", "cat .env", harnais=False) == niveaux.decider(
    "autonome", "commande", lecture_seule=False, modele_local=False))

print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
