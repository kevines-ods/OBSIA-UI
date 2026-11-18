#!/usr/bin/env python3
"""Le déploiement automatique de la VM `ia` (2026-11-18, décision de Kev) :
`deploiement/deployer.sh` ne déploie que si le sommet distant de `main` diffère
du HEAD du clone de service, avance en ff-only, réinstalle les dépendances
quand `requirements.txt` change, redémarre par le lanceur, vérifie (unité
active, page en 200), et **revient en arrière** si la vérification échoue.

Tout se joue ici sans réseau : l'amont est un dépôt nu local, le lanceur et
`systemctl` sont des shims, la page est servie par un `http.server` de l'épreuve.
Le vrai script est exécuté, recopié tel quel — l'épreuve éprouve le script.
"""
import http.server
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
DEPLOYER = os.path.join(RACINE, "deploiement", "deployer.sh")

ECHECS = []


def verifier(libelle, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(libelle)
    return condition


def commander(cwd, *args, env=None):
    e = dict(os.environ)
    e.update({"GIT_AUTHOR_NAME": "epreuve", "GIT_AUTHOR_EMAIL": "e@p.re",
              "GIT_COMMITTER_NAME": "epreuve", "GIT_COMMITTER_EMAIL": "e@p.re"})
    e.update(env or {})
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("content-length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


def main():
    travail = tempfile.mkdtemp(prefix="obsia-deploiement-")
    nu = os.path.join(travail, "nu.git")
    clone = os.path.join(travail, "clone")
    poste = os.path.join(travail, "poste")
    venv = os.path.join(travail, "venv")
    trace = os.path.join(travail, "trace.md")
    shims = os.path.join(travail, "shims")
    marqueurs = os.path.join(travail, "marqueurs")
    os.makedirs(marqueurs)
    os.makedirs(shims)

    page = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{page.server_address[1]}"

    # L'amont : un dépôt nu, une première branche main.
    commander(travail, "git", "init", "--bare", "--initial-branch=main", nu)
    commander(travail, "git", "clone", nu, poste)
    with open(os.path.join(poste, "requirements.txt"), "w", encoding="utf-8") as f:
        f.write("# rien — une dépendance d'épreuve\n")
    with open(os.path.join(poste, "app.py"), "w", encoding="utf-8") as f:
        f.write("# le service d'épreuve\n")
    commander(poste, "git", "add", "-A")
    commander(poste, "git", "commit", "-m", "premier sommet")
    premier = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    commander(poste, "git", "push", "origin", "main")
    commander(travail, "git", "clone", nu, clone)
    commander(clone, "git", "config", "user.email", "e@p.re")
    commander(clone, "git", "config", "user.name", "épreuve")

    # Le venv d'épreuve : un pip factice qui journalise, pas de dépendance installée.
    os.makedirs(os.path.join(venv, "bin"))
    with open(os.path.join(venv, "bin", "pip"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/pip.log\n")
    os.chmod(os.path.join(venv, "bin", "pip"), 0o755)

    # Le lanceur factice : un redémarrage = une ligne ; il peut être prié d'échouer.
    lanceur = os.path.join(travail, "lanceur.sh")
    with open(lanceur, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"[ -f {marqueurs}/echec-lanceur ] && exit 1\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/redemarrages.log\n")
    os.chmod(lanceur, 0o755)

    # Le systemctl factice : actif tant que personne ne le contredit.
    with open(os.path.join(shims, "systemctl"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/systemctl.log\n"
                'case "$*" in *is-active*) echo active; exit 0 ;; esac\n'
                "exit 0\n")
    os.chmod(os.path.join(shims, "systemctl"), 0o755)

    verrou = os.path.join(travail, "deploiement.lock")
    env = {"OBSIA_UI_DEPOT": clone, "OBSIA_UI_LANCEUR": lanceur, "OBSIA_UI_UNIT": "obsia-ui",
           "OBSIA_UI_VENV": venv, "OBSIA_UI_URL_TEST": url, "OBSIA_UI_TRACE": trace,
           "OBSIA_UI_VERROU": verrou,
           "PATH": shims + os.pathsep + os.environ["PATH"]}

    def passer():
        return subprocess.run(["bash", DEPLOYER], env={**os.environ, **env},
                              capture_output=True, text=True, timeout=180)

    def pousser(faire):
        faire(poste)
        commander(poste, "git", "add", "-A")
        commander(poste, "git", "commit", "-m", "sommet de l'épreuve")
        commander(poste, "git", "push", "origin", "main")

    def tete():
        return commander(clone, "git", "rev-parse", "HEAD").stdout.strip()

    def trace_lue():
        try:
            with open(trace, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    t = trace_lue()
    r = passer()
    verifier("amont à jour : rien à faire, sortie 0, pas de trace",
             r.returncode == 0 and not os.path.exists(os.path.join(marqueurs, "redemarrages.log")) and trace_lue() == "",
             f"rc={r.returncode} trace={trace_lue()!r}")

    # Un verrou tenu : le passage s'en va sans rien toucher (relecture #239).
    # Deux runs qui se chevauchent feraient dire « déployé » à la trace d'un
    # état annulé par le retour arrière de l'autre.
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# deuxième état\n"))
    deuxieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    # Groupe de sa propre session : à la libération, `flock` ET son `sleep`
    # meurent ensemble — sinon l'enfant garde le descripteur et le verrou.
    teneur = subprocess.Popen(["flock", verrou, "sleep", "15"], start_new_session=True)
    time.sleep(0.5)
    r = passer()
    verifier("un déploiement en cours refuse le passage : rien ne bouge, la trace le dit",
             r.returncode == 0 and tete() == premier
             and "déjà en cours" in trace_lue()
             and not os.path.exists(os.path.join(marqueurs, "redemarrages.log")),
             f"rc={r.returncode} head={tete()[:7]} trace={trace_lue()!r}")
    os.killpg(os.getpgid(teneur.pid), signal.SIGTERM)
    teneur.wait()
    r = passer()
    verifier("un sommet nouveau se déploie : ff-only, redémarrage, trace écrite",
             r.returncode == 0 and tete() == deuxieme and "déployé" in trace_lue() and premier[:7] in trace_lue() and deuxieme[:7] in trace_lue(),
             f"rc={r.returncode} {r.stderr[-300:]}")

    pousser(lambda p: open(os.path.join(p, "requirements.txt"), "a").write("nouvelle-dependance==1\n"))
    troisieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    r = passer()
    pip = os.path.join(marqueurs, "pip.log")
    verifier("requirements.txt changé : les dépendances sont réinstallées, la trace le dit",
             r.returncode == 0 and tete() == troisieme and os.path.exists(pip)
             and " dépendances réinstallées" in trace_lue(),
             f"rc={r.returncode} pip={os.path.exists(pip)} trace={trace_lue()!r}")

    # La vérification échoue (plus de page) : retour arrière jusqu'au sommet d'avant.
    quatre_avant = tete()
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# état rompu\n"))
    rompu = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    page.shutdown()
    page.server_close()
    r = passer()
    verifier("vérification échouée : retour arrière au sommet d'avant, trace de retour",
             r.returncode == 1 and tete() == quatre_avant and "retour arrière" in trace_lue() and rompu[:7] in trace_lue(),
             f"rc={r.returncode} head={tete()[:7]} trace={trace_lue()!r}")
    page.socket.close()

    # flock absent : refus bruyant, sortie non nulle, rien tenté ni consigné
    # (relecture b de #239) — jamais un déploiement silencieusement désactivé.
    # Le PATH de l'épreuve ne contient ni le vrai flock ni git : la garde est
    # la première chose que fait « passer », elle ne peut être contournée par
    # un outil trouvé plus loin.
    sans_flock = os.path.join(travail, "sans-flock-lock")
    os.makedirs(sans_flock)
    trace_flock = trace_lue()
    r = subprocess.run([shutil.which("bash"), DEPLOYER],
                       env={**os.environ, **env, "PATH": sans_flock + os.pathsep + shims},
                       capture_output=True, text=True, timeout=120)
    verifier("flock absent : refus bruyant, sortie non nulle, pas de trace",
             r.returncode == 1 and "flock est absent" in r.stderr and trace_lue() == trace_flock,
             f"rc={r.returncode} {r.stderr[-200:]}")

    # Un arbre sale refuse de déployer — même sommet, il n'y a rien à fusionner.
    trace_avant = trace_lue()
    with open(os.path.join(clone, "app.py"), "a", encoding="utf-8") as f:
        f.write("# modification locale du clone de service\n")
    r = passer()
    verifier("un arbre sale refuse le déploiement en le disant, sans toucher à la trace",
             r.returncode == 1 and "propre" in r.stderr and trace_lue() == trace_avant,
             f"rc={r.returncode} {r.stderr[-200:]}")

    # Une autre branche refuse aussi.
    commander(clone, "git", "checkout", "-b", "hors-deploy", "-q")
    r = passer()
    verifier("hors de main, pas de déploiement",
             r.returncode == 1 and "main" in r.stderr, f"rc={r.returncode} {r.stderr[-200:]}")

    shutil.rmtree(travail, ignore_errors=True)
    print()
    if ECHECS:
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Déploiement automatique : tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

