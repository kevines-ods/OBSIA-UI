"""La section « Tests » — `deploiement/tester.sh`, passé de bout en bout
(cadrage du menu « Tests », M4).

Tout se joue sans réseau et sans rien toucher de la vraie unité : un amont nu
local, un clone de service, un clone de tests, un `python3`, un `systemctl` et
un `sops` factices ; le verrou, les données et la trace vivent dans le dossier
de l'épreuve. Le vrai script est exécuté tel quel.

  1. installer-timer pose l'unité, clone les tests, et porte OBSIA_UI_DATA_TESTS
     (le dossier des demandes) en plus des chemins ;
  2. un passage sans demande ni nouveau sommet reste muet ;
  3. une demande et déjà au sommet : la trace le dit, avec l'identifiant ;
  4. une demande et un sommet nouveau : avance, tourne les suites (factices),
     trace « testé » puis « demande <id> : réussi … » ;
  5. une demande et fetch en échec : capturé, consigné avec l'identifiant,
     sortie 1 ;
  6. une demande et clone absent : consigné avec l'identifiant, sortie 1 ;
  7. verrou pris : la demande n'est pas lue, elle reste pour le passage suivant.

Usage : python3 tests/test_tests_passer.py
"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
TESTER = os.path.join(RACINE, "deploiement", "tester.sh")

ECHECS = []


def verifier(libelle, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(libelle)
    return condition


def commander(cwd, *args):
    e = dict(os.environ, GIT_AUTHOR_NAME="epreuve", GIT_AUTHOR_EMAIL="e@p.re",
             GIT_COMMITTER_NAME="epreuve", GIT_COMMITTER_EMAIL="e@p.re")
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


def ecrire(chemin, texte, executable=False):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    if executable:
        os.chmod(chemin, 0o755)
    return chemin


def main():
    travail = tempfile.mkdtemp(prefix="obsia-tests-passer-")
    nu, poste, clone_tests = (os.path.join(travail, n) for n in ("nu.git", "poste", "clone-tests"))
    marqueurs = os.path.join(travail, "marqueurs")
    shims = os.path.join(travail, "shims")
    donnees = os.path.join(travail, "donnees")
    for d in (marqueurs, shims, donnees):
        os.makedirs(d)
    trace = os.path.join(travail, "trace.md")
    verrou = os.path.join(travail, "tests.lock")
    demande = os.path.join(donnees, "demande-de-tests")

    commander(travail, "git", "init", "--bare", "--initial-branch=main", nu)
    commander(travail, "git", "clone", nu, poste)
    ecrire(os.path.join(poste, "requirements.txt"), "# rien\n")
    ecrire(os.path.join(poste, "app.py"), "# le service d'épreuve\n")
    commander(poste, "git", "add", "-A")
    commander(poste, "git", "commit", "-m", "premier sommet")
    commander(poste, "git", "push", "origin", "main")

    # python3 factice : satisfait « import segno » (le garde des suites) et rend
    # un bloc de suites trivial à l'extracteur du workflow (jamais lu en vrai).
    ecrire(os.path.join(shims, "python3"),
           "#!/usr/bin/env bash\n"
           "case \"$*\" in\n"
           "  *\"import segno\"*) exit 0 ;;\n"
           "esac\n"
           "if [ \"$1\" = \"-\" ]; then\n"
           "  echo 'echo \"Toutes les suites ont réussi (1)\"'\n"
           "  exit 0\n"
           "fi\n"
           "exit 0\n", True)
    ecrire(os.path.join(shims, "systemctl"),
           "#!/usr/bin/env bash\n"
           f"printf '%s\\n' \"$*\" >> {marqueurs}/systemctl.log\n"
           "exit 0\n", True)
    ecrire(os.path.join(shims, "sops"), "#!/usr/bin/env bash\nexit 0\n", True)
    xdg = os.path.join(travail, "xdg")
    os.makedirs(xdg)
    env = {"OBSIA_UI_DEPOT": poste, "OBSIA_UI_CLONE_TESTS": clone_tests, "OBSIA_UI_TRACE_TESTS": trace,
           "OBSIA_UI_DATA_TESTS": donnees, "OBSIA_UI_VERROU_TESTS": verrou,
           "XDG_CONFIG_HOME": xdg, "PATH": shims + os.pathsep + os.environ["PATH"]}

    def passer(commande="passer", **variantes):
        e = {**os.environ, **env}
        for cle, valeur in variantes.items():
            if valeur is None:
                e.pop(cle, None)
            else:
                e[cle] = str(valeur)
        return subprocess.run(["bash", TESTER, commande], env=e, capture_output=True, text=True, timeout=180)

    def pousser(nom):
        ecrire(os.path.join(poste, nom), nom + "\n")
        commander(poste, "git", "add", "-A")
        commander(poste, "git", "commit", "-m", nom)
        commander(poste, "git", "push", "origin", "main")
        return commander(poste, "git", "rev-parse", "HEAD").stdout.strip()

    def tete():
        return commander(clone_tests, "git", "rev-parse", "HEAD").stdout.strip()

    def trace_lue():
        try:
            with open(trace, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def deposer(identifiant):
        ecrire(demande, f"id={identifiant}\ndate=2026-11-28T10:00:00+01:00\n")

    try:
        # 1. installer-timer.
        r = passer("installer-timer")
        verifier("installer-timer : l'unité se pose, le clone de tests se crée",
                 r.returncode == 0 and os.path.isdir(os.path.join(clone_tests, ".git")),
                 f"rc={r.returncode} {r.stderr[-300:]}")
        with open(os.path.join(marqueurs, "systemctl.log"), encoding="utf-8") as f:
            journal = f.read()
        verifier("… daemon-reload puis enable --now du timer",
                 "daemon-reload" in journal and "enable --now obsia-ui-tests.timer" in journal, journal)
        with open(os.path.join(xdg, "systemd", "user", "obsia-ui-tests.service"), encoding="utf-8") as f:
            unite = f.read()
        verifier("… l'unité porte le dossier des demandes (OBSIA_UI_DATA_TESTS) en plus des chemins",
                 f"OBSIA_UI_DATA_TESTS={donnees}" in unite and f"OBSIA_UI_CLONE_TESTS={clone_tests}" in unite
                 and f"OBSIA_UI_TRACE_TESTS={trace}" in unite, unite)

        # 2. sans demande ni nouveau sommet : un passage muet.
        r = passer()
        verifier("sans demande ni nouveau sommet : rien ne se trace, sortie 0",
                 r.returncode == 0 and trace_lue() == "", f"rc={r.returncode} {trace_lue()[-200:]}")

        # 3. une demande et déjà au sommet.
        deposer("aaaaaaaaaaaa")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "demande aaaaaaaaaaaa" in l]
        verifier("demande et déjà au sommet : la trace le dit, avec l'identifiant",
                 r.returncode == 0 and lignes and "déjà au sommet" in lignes[-1]
                 and not os.path.exists(demande) and not os.path.exists(demande + ".en-cours"), str(lignes))

        # 4. une demande et un sommet nouveau : avance, tourne, réussi.
        sommet = pousser("a.txt")
        deposer("bbbbbbbbbbbb")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "demande bbbbbbbbbbbb" in l]
        verifier("demande et sommet nouveau : le clone avance et les suites tournent",
                 r.returncode == 0 and tete() == sommet, f"rc={r.returncode} {r.stderr[-300:]}")
        verifier("… la trace porte le passage « testé » puis le verdict sous l'identifiant",
                 any("testé" in l for l in trace_lue().splitlines()) and lignes and "réussi" in lignes[-1],
                 str(lignes))

        # 5. fetch en échec.
        commander(clone_tests, "git", "remote", "set-url", "origin", os.path.join(travail, "absent.git"))
        deposer("cccccccccccc")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "demande cccccccccccc" in l]
        verifier("demande et fetch en échec : capturé, consigné avec l'identifiant, sortie 1",
                 r.returncode == 1 and lignes and "fetch refusé" in lignes[-1]
                 and not os.path.exists(demande + ".en-cours"), f"rc={r.returncode} {lignes}")
        commander(clone_tests, "git", "remote", "set-url", "origin", nu)

        # 6. clone absent.
        vide = os.path.join(travail, "sans-clone")
        os.makedirs(vide)
        deposer("dddddddddddd")
        r = passer(OBSIA_UI_CLONE_TESTS=vide)
        lignes = [l for l in trace_lue().splitlines() if "demande dddddddddddd" in l]
        verifier("demande et clone absent : consigné avec l'identifiant, sortie 1",
                 r.returncode == 1 and lignes and "clone absent" in lignes[-1]
                 and not os.path.exists(demande + ".en-cours"), f"rc={r.returncode} {lignes}")

        # 7. verrou pris : la demande reste.
        deposer("eeeeeeeeeeee")
        teneur = subprocess.Popen(["flock", verrou, "sleep", "15"], start_new_session=True)
        time.sleep(0.5)
        try:
            r = passer()
        finally:
            os.killpg(os.getpgid(teneur.pid), signal.SIGTERM)
            teneur.wait()
        verifier("verrou pris : la demande n'est pas lue, elle reste pour le passage suivant",
                 r.returncode == 0 and os.path.exists(demande) and "passage sauté" in trace_lue(),
                 f"rc={r.returncode}")
        r = passer()
        verifier("… et le passage suivant la sert",
                 r.returncode == 0 and any("demande eeeeeeeeeeee" in l and "déjà au sommet" in l
                                           for l in trace_lue().splitlines()))
    finally:
        shutil.rmtree(travail, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        verifier("l'épreuve s'exécute", False, repr(exc))
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
