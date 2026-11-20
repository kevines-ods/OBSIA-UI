"""SSH demandé aussi pour un modèle local (2026-11-20).

Décision de l'utilisateur : en autonome, un modèle **local** lance ses
commandes sans carte (le tableau), sauf celles qui ouvrent un accès à une
autre machine — ssh, scp, sftp, rsync, sshfs, mosh — qui se demandent,
comme pour un modèle distant. Le mot se cherche dans toute la commande
(`bash -c "ssh …"` compris) ; une commande chiffrée ou fabriquée lui échappe
(détection lexicale, limite assumée). Dangereux : rien ne change.

Usage : python3 tests/test_ssh_demande_local.py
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


def local(commande, niveau="autonome", harnais=True):
    return niveaux.decider(niveau, "commande", lecture_seule=False, modele_local=True,
                           harnais=harnais, commande=commande)


A, D = niveaux.ACCORDER, niveaux.DEMANDER

DISTANTES = ["ssh hote ls", "ssh -p 22 root@10.0.0.2", "scp a.txt hote:/tmp", "sftp hote",
             "rsync -a code/ hote:/srv/", "sshfs hote:/ /mnt", "mosh hote",
             "cd code && ssh hote", "bash -c \"ssh hote uptime\"", "/usr/bin/ssh hote",
             "git status; ssh hote", "env ssh hote",
             # Relecture adverse de #259 :
             "ssh-copy-id hote", "ssh-keyscan hote", "autossh -M 0 hote", "sshuttle -r hote 0/0",
             "pssh -h hotes uptime", "ansible all -m ping", "ansible-playbook site.yml",
             "git -c core.sshCommand='ssh -i k' fetch", "GIT_SSH_COMMAND='ssh -i k' git push",
             "GIT_SSH=/tmp/x git fetch", "git -c core.sshCommand=/tmp/x fetch",
             "GIT_SSH_COMMAND=/tmp/x git push"]
#: Faux positifs assumés : le mot paraît en argument, la carte se pose pour
#: rien — préféré à une détection par position, que `bash -c` contourne.
FAUX_POSITIFS = ["git commit -m \"fix ssh config\"", "grep ssh notes.md", "ls docs/ssh/", "cat ssh-notes.md"]
LOCALES = ["git status", "ls -la", "python3 tests/test_x.py", "ls ~/.ssh",
           "grep -r sshd_config docs", "git push origin main", "echo rsynchro"]

for c in DISTANTES:
    verifier(f"local, autonome : demandée — {c}", local(c) == D, local(c))
for c in FAUX_POSITIFS:
    verifier(f"faux positif assumé : demandée — {c}", local(c) == D, local(c))
for c in LOCALES:
    verifier(f"local, autonome : accordée — {c}", local(c) == A, local(c))

verifier("local, dangereux : ssh accordé", local("ssh hote", "dangereux") == A)
verifier("local, confiance : ssh demandé (comme avant)", local("ssh hote", "confiance") == D)
verifier("hors harnais (ACP) : rien ne change",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=True,
                         harnais=False, commande="ssh hote") == A)
verifier("distant, autonome : ssh toujours demandé",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=False,
                         harnais=True, commande="ssh hote") == D)
verifier("filtre git exécutant : ssh d'un local reste demandé",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=True,
                         harnais=True, commande="ssh hote", git_executant=True) == D)
verifier("filtre git exécutant : pas de liste blanche pour un distant",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=False,
                         harnais=True, commande="git status", git_executant=True) == D)
verifier("filtre git exécutant : git status d'un local reste accordé",
         niveaux.decider("autonome", "commande", lecture_seule=False, modele_local=True,
                         harnais=True, commande="git status", git_executant=True) == A)
verifier("liste unique des commandes distantes",
         sorted(niveaux.COMMANDES_ACCES_DISTANT) == ["ansible", "autossh", "mosh", "pssh", "rsync", "scp",
                                                     "sftp", "ssh", "sshfs", "sshuttle"],
         str(getattr(niveaux, "COMMANDES_ACCES_DISTANT", None)))

print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
