"""Le cœur des commandes longues (réveil général, RG2) — `obsia_ui.commandes_longues`.

`systemd-run` et `systemctl` sont des doublures : la première lance vraiment, dans son
propre groupe ; la seconde arrête le groupe. Les vrais murs se prouvent sur la machine.

  1. lancer : la main rendue, le code et le journal retrouvés, rien sur la ligne de commande ;
  2. les quatre issues, et ce qui ne passe pas pour un code ;
  3. l'arrêt, un journal sans fin, l'échéance et le silence (RG4) ;
  4. le dossier des journaux : à nous seuls, et masqué dans le bac.

Usage : python3 tests/test_commandes_longues.py
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, "tests")]
import faux_systemd  # noqa: E402
from obsia_ui import client_mcp, commandes_longues as longues, harnais, isolation  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


T = tempfile.mkdtemp(prefix="obsia-longues-")
DONNEES, TRAVAIL = f"{T}/donnees", f"{T}/travail"
for d in (DONNEES, TRAVAIL):
    os.mkdir(d)


LANCER, ARRETER, UNITES = faux_systemd.poser(T)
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
presents = set(os.listdir(longues.DOSSIER))
try:
    lancer("true")
    verifier("sans systemd-run, un refus dit", False)
except longues.RefusCommande as exc:
    verifier("sans systemd-run, un refus dit", "ne part pas" in str(exc), exc)
longues.SYSTEMD_RUN = gardes
verifier("… et aucun fichier laissé", set(os.listdir(longues.DOSSIER)) == presents)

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
# Un premier arrêt raté ne fait pas abandonner le garde-fou.
gardes = longues.JOURNAL_MAX, longues.DELAI_ARRET, longues.SYSTEMCTL
longues.JOURNAL_MAX, longues.DELAI_ARRET, longues.SYSTEMCTL = 100_000, 0.3, ["/bin/false"]
c = lancer("head -c 200000 /dev/zero; sleep 60")
fil = threading.Thread(target=longues.attendre, args=(c, 0.02), daemon=True)
fil.start()
time.sleep(1.2)
tournait = c.processus.poll() is None and bool(c.arret)
longues.JOURNAL_MAX, longues.DELAI_ARRET, longues.SYSTEMCTL = 100_000, gardes[1], gardes[2]
fil.join(5)
longues.JOURNAL_MAX = gardes[0]
verifier("un arrêt raté pour journal trop gros se retente", tournait and c.processus.poll() is not None)
longues.arreter(c)
appels = []
vrai, isolation.arreter_commande = isolation.arreter_commande, lambda i: appels.append(i) or True
c = lancer("sleep 0.3")
c.isolee = True
longues.arreter(c)
isolation.arreter_commande = vrai
verifier("une commande isolée s'arrête par le lanceur", appels and set(appels) == {c.identifiant}, appels)

# RG4 : l'échéance arrête, le silence prévient.
signaux = []
c = lancer("echo parti; sleep 60")
c.limite = time.monotonic() + 0.5
r = longues.attendre(c, 0.02, signaux.append)
verifier("à l'échéance, la commande s'arrête, le dit, et garde son journal",
         (r["etat"], r["fin"]) == ("echeance", "parti\n") and c.processus.poll() is not None, r)
verifier("… l'appelant l'apprend avant l'arrêt, une fois", signaux == [longues.ECHEANCE], signaux)
c = lancer("exit 4")
c.processus.wait()
c.limite = 0.0
verifier("finie à l'instant de l'échéance, elle garde son vrai code", longues.attendre(c, pas=0.02)["code"] == 4)
c = lancer("sleep 60")
longues.arreter(c)
c.limite = 0.0
verifier("arrêtée par la personne, l'échéance n'y change rien", longues.attendre(c, pas=0.02)["etat"] == "arretee")
gardes = longues.DELAI_ARRET, longues.SYSTEMCTL
longues.DELAI_ARRET, longues.SYSTEMCTL = 0.3, ["/bin/false"]
c = lancer("sleep 60")
c.limite = 0.0
fil = threading.Thread(target=longues.attendre, args=(c, 0.02), daemon=True)
fil.start()
time.sleep(1.0)
tournait = c.processus.poll() is None
longues.DELAI_ARRET, longues.SYSTEMCTL = gardes
fil.join(5)
verifier("un arrêt raté à l'échéance se retente", tournait and c.processus.poll() is not None)
longues.arreter(c)
garde, longues.SILENCE = longues.SILENCE, 0.5
signaux.clear()
verifier("muette, elle se signale une seule fois et continue jusqu'à son code",
         longues.attendre(lancer("sleep 2; exit 3"), 0.02, signaux.append)["code"] == 3 and signaux == [longues.MUETTE], signaux)
signaux.clear()
longues.attendre(lancer("for i in 1 2 3 4 5 6 7; do echo $i; sleep 0.2; done"), 0.02, signaux.append)
verifier("bavarde, elle ne se signale pas", signaux == [], signaux)


def signal_casse(_):
    raise OSError("disque plein")


verifier("un signal qui échoue ne fait pas perdre la commande",
         longues.attendre(lancer("sleep 1; exit 6"), 0.02, signal_casse)["code"] == 6)
horloge, time.time = time.time, lambda: horloge() + 10 * 86400
signaux.clear()
c = lancer("echo a; sleep 0.3; exit 2")
c.limite = time.monotonic() + 60
r = longues.attendre(c, 0.02, signaux.append)
time.time = horloge
verifier("l'horloge avancée de dix jours n'arrête ni ne signale rien", r["code"] == 2 and signaux == [], (r, signaux))
longues.SILENCE = garde

c, autre = lancer("sleep 60"), longues.lancer("sleep 60", TRAVAIL, T, ENV)
while not all(os.path.exists(f"{UNITES}/{longues.unite(x.identifiant)}") for x in (c, autre)):
    time.sleep(0.02)
arretees = longues.arreter_les_restantes(DONNEES)
c.processus.wait(timeout=5)
verifier("au démarrage, ce qui reste de cette interface s'arrête et s'efface, et elle seule",
         arretees >= 1 and not os.path.exists(c.journal) and autre.processus.poll() is None
         and os.path.exists(autre.journal), arretees)
longues.arreter(autre)

# ------------------------------------------------------------- 4. le dossier
c = lancer("true")
c.processus.wait()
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

# Windows n'a pas `os.getuid` : l'interface s'y importe et y démarre quand même.
r = subprocess.run([sys.executable, "-c", "import os; del os.getuid; import obsia_ui.commandes_longues"],
                   cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), capture_output=True, text=True, timeout=30)
verifier("sans `os.getuid` (Windows), le module s'importe", r.returncode == 0, r.stderr[-300:])

# L'interface remet elle-même ses journaux au lanceur des agents isolés, qui refuse les autres.
with open(f"{T}/faux-lanceur", "w", encoding="utf-8") as f:
    f.write("#!/bin/sh\ncat > /dev/null\necho parti\nprintf '{\"code\": 5}' >&2\n")
os.chmod(f"{T}/faux-lanceur", 0o755)
isolation.APPEL, isolation.JOURNAUX = [f"{T}/faux-lanceur"], os.path.realpath(T)
c = lancer("true", utilisateur="obsia-notes")
r = longues.attendre(c, pas=0.02)
verifier("une commande isolée part avec les journaux que l'interface ouvre", r["code"] == 5, r)

shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
