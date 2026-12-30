"""Le cœur des commandes longues (réveil général, RG2) — `obsia_ui.commandes_longues`.

`systemd-run` et `systemctl` sont des doublures : la première lance vraiment, dans son
propre groupe ; la seconde arrête le groupe. Les vrais murs se prouvent sur la machine.

  1. lancer : la main rendue, le code et le journal retrouvés, rien sur la ligne de commande ;
  2. les quatre issues, et ce qui ne passe pas pour un code ;
  3. l'arrêt, un journal sans fin ;
  4. le dossier des journaux : à nous seuls, et masqué dans le bac.

Usage : python3 tests/test_commandes_longues.py
"""
import os
import shutil
import stat
import sys
import tempfile
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
from obsia_ui import client_mcp, commandes_longues as longues, harnais, isolation  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


T = tempfile.mkdtemp(prefix="obsia-longues-")
DONNEES, TRAVAIL, UNITES = f"{T}/donnees", f"{T}/travail", f"{T}/unites"
for d in (DONNEES, TRAVAIL, UNITES):
    os.mkdir(d)


def poser(nom, corps):
    with open(f"{T}/{nom}", "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, signal, sys\nU = {UNITES!r}\n" + corps)
    os.chmod(f"{T}/{nom}", 0o755)
    return f"{T}/{nom}"


LANCER = poser("systemd-run", """
import subprocess
i = sys.argv.index('--')
unite = next(a[7:] for a in sys.argv if a.startswith('--unit='))
open(f'{U}/{unite}.argv', 'w').write('\\n'.join(sys.argv))
p = subprocess.Popen(sys.argv[i + 1:], start_new_session=True)
open(f'{U}/{unite}', 'w').write(str(p.pid))
sys.exit(p.wait() and 1)
""")
ARRETER = poser("systemctl", """
try:
    os.killpg(int(open(f'{U}/{sys.argv[-1]}').read()), signal.SIGKILL)
except (OSError, ValueError):
    sys.exit(5)
""")
longues.SYSTEMD_RUN, longues.SYSTEMCTL = [LANCER, "--user"], [ARRETER, "--user"]
longues.DOSSIER = f"{T}/journaux"
ENV = {"PATH": "/usr/bin:/bin", "HOME": T}


def lancer(texte, **k):
    return longues.lancer(texte, TRAVAIL, DONNEES, ENV, **k)


def jouer(texte, **k):
    c = lancer(texte, **k)
    return c, longues.attendre(c, pas=0.02)


# ------------------------------------------------------------- 1. lancer
debut = time.monotonic()
c = lancer("echo un; echo deux >&2; pwd; sleep 1; exit 7")
verifier("lancer rend la main sans attendre", time.monotonic() - debut < 0.9)
r = longues.attendre(c, pas=0.02)
verifier("le vrai code et le journal, sortie et erreurs mêlées",
         (r["etat"], r["code"]) == ("finie", 7) and r["fin"].split() == ["un", "deux", TRAVAIL], r)
verifier("un succès aussi", jouer("true")[1] == {"etat": "finie", "code": 0, "raison": "", "fin": ""})
os.environ["SECRET_DE_L_INTERFACE"] = "valeur-factice"
c, r = jouer("env; tr '\\0' ' ' < /proc/$$/cmdline # MARQUE")
with open(f"{UNITES}/{longues.unite(c.identifiant)}.argv", encoding="utf-8") as f:
    argv = f.read()
verifier("rien de l'environnement de l'interface", "valeur-factice" not in r["fin"] and f"HOME={T}" in r["fin"], r)
verifier("le texte ne se lit ni dans les processus ni dans l'unité",
         "MARQUE" not in r["fin"] and "MARQUE" not in argv and "bash" in r["fin"], (r, argv))
verifier("l'unité porte l'instance, et ses bornes", f"--unit=obsia-commande-{isolation._instance(DONNEES)}" in argv
         and "MemoryMax=" in argv and "KillMode=control-group" in argv, argv)
verifier("les murs enveloppent la commande", jouer("echo $MUR", murs=["/usr/bin/env", "MUR=pose"])[1]["fin"] == "pose\n")
verifier("un jeton au journal arrive masqué", "ghp_" + "a" * 36 not in jouer("echo ghp_" + "a" * 36)[1]["fin"])
debut = time.monotonic()
r = jouer("head -c 300000 /dev/zero | tr '\\0' x; echo FIN")[1]
verifier("un journal d'une seule ligne énorme se borne, et garde la fin",
         len(r["fin"]) <= longues.FIN_MAX + 200 and r["fin"].endswith("FIN\n") and "tronqué" in r["fin"], len(r["fin"]))
verifier("… sans figer l'interface à le masquer", time.monotonic() - debut < 5, time.monotonic() - debut)
verifier("des octets illisibles ne cassent rien", jouer("printf '\\377\\n'")[1]["etat"] == "finie")

# ------------------------------------------------------------- 2. les issues
verifier("tuée sans qu'on l'ait demandé : interrompue", jouer("echo a; kill -9 $PPID")[1]["etat"] == "interrompue")
shutil.rmtree(TRAVAIL)
r = jouer("echo parti")[1]
verifier("un dossier disparu : non partie, et la raison", r["etat"] == "non_partie" and r["raison"] and not r["fin"], r)
os.mkdir(TRAVAIL)
c = lancer("true")
c.processus.wait()
for brut, attendu in {'{"code": 0}': 0, 'sudo: un avertissement\n{"code": 4}': 4, '{"code": true}': None,
                      '{"code": -1}': None, '{"code": 300}': None, '{"code": 0, "x": 1}': None, '[0]': None,
                      '{"code": 0}\nreste': None, '{"code": "0"}': None}.items():
    with open(c.resultat, "w", encoding="utf-8") as f:
        f.write(brut)
    r = longues.issue(c)
    verifier(f"lecture stricte du résultat : {brut!r}",
             r["code"] == attendu and r["etat"] == ("non_partie" if attendu is None else "finie"), r)
gardes = longues.SYSTEMD_RUN
longues.SYSTEMD_RUN = [f"{T}/absent"]
try:
    lancer("true")
    verifier("sans systemd-run, un refus dit", False)
except longues.RefusCommande as exc:
    verifier("sans systemd-run, un refus dit", "ne part pas" in str(exc), exc)
longues.SYSTEMD_RUN = gardes
verifier("… et aucun fichier laissé", len(os.listdir(longues.DOSSIER)) % 2 == 0
         and not [n for n in os.listdir(longues.DOSSIER) if os.path.getsize(f"{longues.DOSSIER}/{n}") == 0
                  and not os.path.exists(f"{UNITES}/{longues.unite(n.split('.')[0])}")])

# ------------------------------------------------------------- 3. l'arrêt
c = lancer("echo parti; sleep 60 & wait")
time.sleep(0.4)
verifier("l'arrêt aboutit", longues.arreter(c) and c.processus.poll() is not None)
r = longues.attendre(c, pas=0.02)
verifier("… et se dit arrêtée, journal gardé", (r["etat"], r["fin"]) == ("arretee", "parti\n"), r)
c = lancer("exit 5")
c.processus.wait()
longues.arreter(c)
verifier("arrêtée après sa fin, elle garde son vrai code", longues.issue(c)["code"] == 5)
c = lancer("sleep 60")
verifier("arrêtée aussitôt lancée, avant que systemd la connaisse", longues.arreter(c)
         and longues.attendre(c, pas=0.02)["etat"] == "arretee")
garde, longues.JOURNAL_MAX = longues.JOURNAL_MAX, 100_000
r = jouer("yes")[1]
longues.JOURNAL_MAX = garde
verifier("un journal sans fin arrête la commande, et la raison le dit", r["etat"] == "arretee" and "journal" in r["raison"], r)
appels = []
vrai, isolation.arreter_commande = isolation.arreter_commande, lambda i: appels.append(i) or True
c = lancer("sleep 0.3")
c.isolee = True
longues.arreter(c)
isolation.arreter_commande = vrai
verifier("une commande isolée s'arrête par le lanceur", appels and set(appels) == {c.identifiant}, appels)

# ------------------------------------------------------------- 4. le dossier
modes = {stat.S_IMODE(os.stat(p).st_mode) for p in (c.journal, c.resultat)}
verifier("dossier et fichiers à nous seuls", modes == {0o600} and stat.S_IMODE(os.stat(longues.DOSSIER).st_mode) == 0o700, modes)
argv = harnais.argv_du_bac("/usr/bin/bwrap", TRAVAIL, "")
i = argv.index(longues.DOSSIER) if longues.DOSSIER in argv else 0
verifier("le bac d'une commande ne voit pas les journaux des autres",
         i and argv[i - 1] == "--tmpfs" and i > argv.index("--ro-bind"), argv)
argv = client_mcp.argv_du_bac("/usr/bin/bwrap", "essai", {"ecriture": [], "lecture": []}, f"{T}/s.sock", "")
verifier("… ni celui d'un serveur MCP", ["--tmpfs", longues.DOSSIER] in [argv[n:n + 2] for n in range(len(argv))], argv)
longues.oublier(c)
verifier("oublier retire les deux fichiers", not os.path.exists(c.journal) and not os.path.exists(c.resultat))
vrai = longues.DOSSIER
os.symlink(TRAVAIL, f"{T}/lien")
os.mkdir(f"{T}/ouvert")
os.chmod(f"{T}/ouvert", 0o777)
for nom, chemin in {"un lien": f"{T}/lien", "un dossier ouvert aux autres": f"{T}/ouvert"}.items():
    longues.DOSSIER = chemin
    try:
        lancer("true")
        verifier(f"le dossier des journaux refuse {nom}", False)
    except longues.RefusCommande:
        verifier(f"le dossier des journaux refuse {nom}", not os.listdir(chemin))
longues.DOSSIER = vrai

shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
