"""`systemd-run` et `systemctl` de doublure, pour les commandes longues : le premier
lance vraiment, dans son propre groupe de processus ; le second arrête ce groupe."""
import os
import sys


def poser(dossier: str) -> tuple[str, str, str]:
    """`(systemd-run, systemctl, dossier des unités)`. L'unité y laisse son numéro de
    processus, et ses arguments dans `<unité>.argv`."""
    unites = os.path.join(dossier, "unites")
    os.mkdir(unites)
    corps = {"systemd-run": """
import subprocess
i = sys.argv.index('--')
unite = next(a[7:] for a in sys.argv if a.startswith('--unit='))
open(f'{U}/{unite}.argv', 'w').write('\\n'.join(sys.argv))
p = subprocess.Popen(sys.argv[i + 1:], start_new_session=True)
open(f'{U}/{unite}', 'w').write(str(p.pid))
sys.exit(p.wait() and 1)
""", "systemctl": """
if 'list-units' in sys.argv:
    print('\\n'.join(f'{n} loaded active running essai' for n in os.listdir(U) if n.endswith('.service')))
    sys.exit()
if 'show' in sys.argv:
    # Comme le vrai : `inactive` pour une unité finie ou inconnue (`--collect`).
    try:
        os.killpg(int(open(f'{U}/{sys.argv[-1]}').read()), 0)
        print('active')
    except (OSError, ValueError):
        print('inactive')
    sys.exit()
try:
    os.killpg(int(open(f'{U}/{sys.argv[-1]}').read()), signal.SIGKILL)
except (OSError, ValueError):
    sys.exit(5)
"""}
    for nom, texte in corps.items():
        chemin = os.path.join(dossier, nom)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport os, signal, sys\nU = {unites!r}\n" + texte)
        os.chmod(chemin, 0o755)
    return os.path.join(dossier, "systemd-run"), os.path.join(dossier, "systemctl"), unites
