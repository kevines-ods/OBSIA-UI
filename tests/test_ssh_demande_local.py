"""SSH demandé aussi pour un modèle local (2026-11-20).

Décision de l'utilisateur : en autonome, une commande qui ouvre un accès à une
autre machine — ssh, scp, sftp, rsync, sshfs, mosh — se demande. Depuis le
2026-12-27 (`actions_importantes`), la règle vaut pour tout agent, et la
commande se lit comme bash la découpe : le mot en argument ne pose plus de
carte pour rien. Dangereux : rien ne change.

Usage : python3 tests/test_ssh_demande_local.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import actions_importantes, niveaux  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def local(commande, niveau="autonome", harnais=True, modele_local=True):
    return niveaux.decider(niveau, "commande", lecture_seule=False, modele_local=modele_local,
                           harnais=harnais, commande=commande,
                           important=actions_importantes.juger(commande, dossier="/tmp/x") is not None)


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
#: Le mot paraît en argument : plus de carte pour rien.
EN_ARGUMENT = ["git commit -m \"fix ssh config\"", "grep ssh notes.md", "ls docs/ssh/", "cat ssh-notes.md"]
LOCALES = ["git status", "ls -la", "python3 tests/test_x.py", "ls ~/.ssh",
           "grep -r sshd_config docs", "git push origin batisseur/x", "echo rsynchro"]

for c in DISTANTES:
    verifier(f"local, autonome : demandée — {c}", local(c) == D, local(c))
for c in EN_ARGUMENT:
    verifier(f"le mot en argument : accordée — {c}", local(c) == A, local(c))
for c in LOCALES:
    verifier(f"local, autonome : accordée — {c}", local(c) == A, local(c))

verifier("local, dangereux : ssh accordé", local("ssh hote", "dangereux") == A)
verifier("local, confiance : ssh demandé (comme avant)", local("ssh hote", "confiance") == D)
verifier("hors harnais (ACP) : demandé aussi", local("ssh hote", harnais=False, modele_local=False) == D)
verifier("distant, autonome : ssh toujours demandé", local("ssh hote", modele_local=False) == D)
print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
