#!/usr/bin/env python3
"""Le déploiement automatique de la VM `ia` (2026-11-18, décision de Kev) :
`deploiement/deployer.sh` ne déploie que si le sommet distant de `main` diffère
du HEAD du clone de service et si la CI GitHub de ce commit est verte, avance en ff-only, réinstalle les dépendances
quand `requirements.txt` change, redémarre par le lanceur, vérifie (unité
active, page en 200), et **revient en arrière** si la vérification échoue.

Passage du 2026-11-18 (aperçu d'installation) : le script ne devine plus rien.
L'adresse éprouvée se lit de `OBSIA_UI_URL_TEST` (prioritaire) ou du `.env` du
service ; la trace est **exigée** (`OBSIA_UI_TRACE`) — jamais une racine de
coffre déduite d'un `../../..` ; les dépendances passent par pip, uv, ou
`python -m pip`, et **refusent bruyamment** sinon — retour arrière, pas
d'échec silencieux.

Tout se joue ici sans réseau : l'amont est un dépôt nu local, le lanceur,
`systemctl` et `uv` sont des shims, la page est servie par un `http.server`.
Le vrai script est exécuté tel quel — l'épreuve éprouve le script.
"""
import http.server
import contextlib
import json
import os
import re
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
# Le git vrai pour le shim qui simule un reset refusé (relecture de #241) :
# capturé avant tout PATH modifié.
GIT_VRAI = shutil.which("git")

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


def noms_des_controles(workflow):
    """Les noms que GitHub donne aux contrôles d'un workflow : le `name:` de
    chaque tâche s'il existe, sinon son identifiant."""
    morceaux = re.split(r"^  ([A-Za-z_][A-Za-z0-9_-]*):[ ]*(?:#.*)?$", workflow.split("\njobs:\n", 1)[1], flags=re.M)
    noms = set()
    for identifiant, corps in zip(morceaux[1::2], morceaux[2::2]):
        nom = re.search(r"^    name:[ ]*(.+?)[ ]*(?: #.*)?$", corps, re.M)
        noms.add(nom.group(1).strip("\"'") if nom else identifiant)
    return noms


OCCUPATION = {"occupe": False}

# Les contrôles GitHub du commit visé, tels que l'API publique les rend :
# {nom: (status, conclusion)}. `code` ≠ 200 : GitHub refuse ou est en panne ;
# `corps` : une réponse brute, à la place du JSON composé.
CI_VERTE = {"verifier": ("completed", "success"), "couverture": ("completed", "success"),
            "systemd": ("completed", "success"), "windows-lanceur": ("completed", "success"),
            "plancher": ("completed", "skipped")}
CI = {"controles": dict(CI_VERTE), "code": 200, "corps": None, "demandes": []}


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        # 2026-11-19 : le service dit s'il est occupé — le déployeur attend.
        if self.path == "/occupation":
            corps = ('{"occupe": %s}' % ("true" if OCCUPATION["occupe"] else "false")).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
            return
        if self.path.startswith("/ci/"):
            CI["demandes"].append(self.path)
            corps = CI["corps"] if CI["corps"] is not None else json.dumps(
                {"total_count": len(CI["controles"]),
                 "check_runs": [{"name": n, "status": s, "conclusion": c}
                                for n, (s, c) in CI["controles"].items()]}).encode()
            self.send_response(CI["code"])
            self.send_header("content-length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
            return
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
    venv_uv = os.path.join(travail, "venv-uv")
    venv_muet = os.path.join(travail, "venv-muet")
    env_inconnu = os.path.join(travail, "env-inconnu")
    trace = os.path.join(travail, "trace.md")
    shims = os.path.join(travail, "shims")
    marqueurs = os.path.join(travail, "marqueurs")
    os.makedirs(marqueurs)
    os.makedirs(shims)

    page = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{page.server_address[1]}"
    port = page.server_address[1]
    # GitHub a son propre serveur : la page s'arrête avant les derniers cas.
    github = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=github.serve_forever, daemon=True).start()

    # L'amont : un dépôt nu, une première branche main.
    commander(travail, "git", "init", "--bare", "--initial-branch=main", nu)
    commander(travail, "git", "clone", nu, poste)
    with open(os.path.join(poste, "requirements.txt"), "w", encoding="utf-8") as f:
        f.write("# rien — une dépendance d'épreuve\n")
    with open(os.path.join(poste, "app.py"), "w", encoding="utf-8") as f:
        f.write("# le service d'épreuve\n")
    commander(poste, "git", "add", "-A")
    commander(poste, "git", "commit", "-m", "premier sommet")
    commander(poste, "git", "push", "origin", "main")
    commander(travail, "git", "clone", nu, clone)
    commander(clone, "git", "config", "user.email", "e@p.re")
    commander(clone, "git", "config", "user.name", "épreuve")
    premier = commander(clone, "git", "rev-parse", "HEAD").stdout.strip()

    # Le venv d'épreuve : un pip factice qui journalise, pas de dépendance installée.
    os.makedirs(os.path.join(venv, "bin"))
    with open(os.path.join(venv, "bin", "pip"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/pip.log\n")
    os.chmod(os.path.join(venv, "bin", "pip"), 0o755)
    # Le venv uv : sans pip — c'est uv qui installe dedans (aperçu d'installation).
    os.makedirs(os.path.join(venv_uv, "bin"))
    # Le venv muet : ni pip, ni python — aucun moyen d'installer.
    os.makedirs(os.path.join(venv_muet, "bin"))

    # Le lanceur factice : un redémarrage = une ligne.
    lanceur = os.path.join(travail, "lanceur.sh")
    with open(lanceur, "w", encoding="utf-8") as f:
        f.write(f'PORT="{port}"\n'
                "#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/redemarrages.log\n")
    os.chmod(lanceur, 0o755)
    # Un lanceur sans réglage de port : le déploiement doit refuser de deviner.
    lanceur_sans_port = os.path.join(travail, "lanceur-sans-port.sh")
    with open(lanceur_sans_port, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/redemarrages.log\n")
    os.chmod(lanceur_sans_port, 0o755)

    # Un sops factice, séparé des shims : l'épreuve « sops absent » garde son
    # PATH sans lui, et l'installation qui doit réussir en a un — le runner de
    # la CI n'installe pas sops, contrairement au poste de développement.
    shims_sops = os.path.join(travail, "shims-sops")
    os.makedirs(shims_sops)
    with open(os.path.join(shims_sops, "sops"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\nexit 0\n")
    os.chmod(os.path.join(shims_sops, "sops"), 0o755)

    # Le systemctl factice : actif.
    with open(os.path.join(shims, "systemctl"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/systemctl.log\n"
                'case "$*" in *is-active*) echo active; exit 0 ;; esac\n'
                "exit 0\n")
    os.chmod(os.path.join(shims, "systemctl"), 0o755)
    # Le uv factice : journalise son appel (son --python importe peu ici).
    with open(os.path.join(shims, "uv"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueurs}/uv.log\n")
    os.chmod(os.path.join(shims, "uv"), 0o755)
    # Un faux uv non exécutable : la chute de secours ne doit pas le croire là.
    uv_casse = os.path.join(travail, "uv-casse")
    with open(uv_casse, "w", encoding="utf-8") as f:
        f.write("# pas un exécutable\n")

    xdg = os.path.join(travail, "xdg")
    os.makedirs(xdg)
    env = {"OBSIA_UI_DEPOT": clone, "OBSIA_UI_LANCEUR": lanceur, "OBSIA_UI_UNIT": "obsia-ui",
           "OBSIA_UI_VENV": venv, "OBSIA_UI_URL_TEST": url, "OBSIA_UI_TRACE": trace,
           "XDG_CONFIG_HOME": xdg,
           # Relecture de la PR n°298 : le verrou et les données de l'épreuve
           # vivent dans son dossier de travail. Sans eux, elle disputait le
           # verrou du vrai timer (`$XDG_RUNTIME_DIR/obsia-ui-deploiement.lock`)
           # et, dès U3, pourrait consommer une vraie demande de mise à jour.
           "OBSIA_UI_VERROU": os.path.join(travail, "deploiement.lock"),
           "OBSIA_UI_DATA": os.path.join(travail, "donnees"),
           "OBSIA_UI_CI_API": f"http://127.0.0.1:{github.server_address[1]}/ci",
           "PATH": shims + os.pathsep + os.environ["PATH"]}

    def passer(commande=None, **variantes):
        e = {**os.environ, **env}
        for cle, valeur in variantes.items():
            if valeur is None:
                e.pop(cle, None)
            else:
                e[cle] = str(valeur)
        return subprocess.run(["bash", DEPLOYER] + ([commande] if commande else []),
                              env=e, capture_output=True, text=True, timeout=180)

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

    # -- l'épreuve est isolée du vrai timer -----------------------------------
    verifier("le verrou et les données de l'épreuve sont dans son dossier de travail",
             all(env[c].startswith(travail + os.sep) for c in ("OBSIA_UI_VERROU", "OBSIA_UI_DATA")))
    # Le vrai timer tient son verrou, au chemin par défaut du déployeur : un
    # `$XDG_RUNTIME_DIR` de l'épreuve le rejoue sans toucher au vrai. Ce
    # scénario prouve que l'épreuve ne dépend pas du verrou réel : sans
    # OBSIA_UI_VERROU, le passage ci-dessous dirait « déjà en cours ».
    runtime = os.path.join(travail, "runtime-du-vrai-timer")
    os.makedirs(runtime)
    vrai = subprocess.Popen(["flock", os.path.join(runtime, "obsia-ui-deploiement.lock"), "sleep", "15"],
                            start_new_session=True)
    time.sleep(0.5)

    # -- rien à faire --------------------------------------------------------
    r = passer(XDG_RUNTIME_DIR=runtime)
    os.killpg(os.getpgid(vrai.pid), signal.SIGTERM)
    vrai.wait()
    verifier("amont à jour : rien à faire, sortie 0, pas de trace",
             r.returncode == 0 and not os.path.exists(os.path.join(marqueurs, "redemarrages.log")) and trace_lue() == "",
             f"rc={r.returncode} trace={trace_lue()!r}")

    # -- un tour en cours retient le redémarrage (2026-11-19) ------------------
    # La fusion de #250 a coupé un tour en plein travail : le déployeur demande
    # désormais au service s'il est occupé, et reporte tant qu'il l'est — dans
    # la limite d'OBSIA_UI_ATTENTE_MAX, au-delà de laquelle il déploie quand même.
    pousser(lambda d: open(os.path.join(d, "attente.txt"), "w").write("un sommet à servir\n"))
    avant_attente = tete()
    OCCUPATION["occupe"] = True
    r = passer()
    verifier("un tour en cours : le déploiement se reporte, sortie 0, l'arbre ne bouge pas",
             r.returncode == 0 and tete() == avant_attente and "reporté" in trace_lue(),
             f"rc={r.returncode} trace={trace_lue()[-200:]!r} stderr={r.stderr[-200:]!r}")
    r = passer(OBSIA_UI_ATTENTE_MAX=0)
    verifier("attente dépassée : on déploie quand même, et on le dit",
             r.returncode == 0 and tete() != avant_attente and "attente dépassée" in trace_lue(),
             f"rc={r.returncode} trace={trace_lue()[-200:]!r} stderr={r.stderr[-200:]!r}")
    # La marque d'attente (2026-12-30) : dans les données, jamais à côté du
    # verrou, qui vit dans /tmp sans dossier de session ; et son contenu n'est
    # jamais qu'un nombre, sinon il entrerait dans un calcul du shell.
    pousser(lambda d: open(os.path.join(d, "attente.txt"), "w").write("un autre sommet\n"))
    avant_attente = tete()
    marque_attente = os.path.join(env["OBSIA_UI_DATA"], "attente-d-un-tour")
    passer()
    verifier("la marque d'attente vit dans les données, pas à côté du verrou",
             os.path.exists(marque_attente) and not os.path.exists(env["OBSIA_UI_VERROU"] + ".attente"))
    piege = os.path.join(travail, "piege")
    os.makedirs(env["OBSIA_UI_DATA"], exist_ok=True)
    for voisine in (marque_attente, env["OBSIA_UI_VERROU"] + ".attente"):
        with open(voisine, "w") as f:
            f.write(f"VERROU[$(touch {piege})]\n")
    r = passer()
    verifier("une marque illisible ne bloque pas le passage, et rien n'en est exécuté",
             r.returncode == 0 and tete() == avant_attente and not os.path.exists(piege)
             and os.path.exists(marque_attente) and open(marque_attente).read().strip().isdigit(),
             f"rc={r.returncode} exécuté={os.path.exists(piege)} stderr={r.stderr[-200:]!r}")
    with contextlib.suppress(FileNotFoundError):
        os.remove(env["OBSIA_UI_VERROU"] + ".attente")
    # Horloge reculée après l'écriture : une date à venir rendrait l'attente
    # négative, donc jamais dépassée.
    with open(marque_attente, "w") as f:
        f.write("999999999999\n")
    r = passer()
    verifier("une marque datée du futur repart de maintenant, la limite reste atteignable",
             r.returncode == 0 and tete() == avant_attente
             and int(open(marque_attente).read()) <= time.time() and "attente -" not in trace_lue(),
             f"rc={r.returncode} trace={trace_lue()[-200:]!r}")
    # Une marque qui ne s'écrit ni ne s'enlève (ici un dossier à sa place).
    os.remove(marque_attente)
    os.makedirs(marque_attente)
    r = passer()
    verifier("une marque qui ne s'écrit pas : le report dit que la limite ne compte plus",
             r.returncode == 0 and tete() == avant_attente and "marque d'attente non écrite" in trace_lue(),
             f"rc={r.returncode} trace={trace_lue()[-200:]!r}")
    r = passer(OBSIA_UI_ATTENTE_MAX=0)
    verifier("une marque qui ne s'enlève pas n'arrête pas le déploiement annoncé",
             r.returncode == 0 and tete() != avant_attente,
             f"rc={r.returncode} trace={trace_lue()[-200:]!r} stderr={r.stderr[-200:]!r}")
    os.rmdir(marque_attente)
    pousser(lambda d: open(os.path.join(d, "attente.txt"), "w").write("un troisième sommet\n"))
    avant_attente = tete()
    with open(marque_attente, "w") as f:
        f.write("1\n")
    r = passer()
    verifier("attente dépassée d'après la marque : on déploie, et la marque part",
             r.returncode == 0 and tete() != avant_attente and not os.path.exists(marque_attente),
             f"rc={r.returncode} trace={trace_lue()[-200:]!r} stderr={r.stderr[-200:]!r}")
    OCCUPATION["occupe"] = False
    # Les cas qui suivent partent du premier sommet, d'une trace et d'un
    # journal de redémarrages vides : on y ramène le clone (l'amont garde le
    # sommet servi ici, le prochain ff-only le franchira avec les autres).
    commander(clone, "git", "reset", "--hard", "-q", premier)
    CI["demandes"].clear()
    for chemin in (trace, os.path.join(marqueurs, "redemarrages.log")):
        if os.path.exists(chemin):
            os.remove(chemin)

    # -- seulement si la CI est verte (2026-12-24) ----------------------------
    def redemarrages():
        chemin = os.path.join(marqueurs, "redemarrages.log")
        return len(open(chemin, encoding="utf-8").readlines()) if os.path.exists(chemin) else 0

    def ci(code=200, corps=None, **controles):
        CI.update(code=code, corps=corps,
                  controles={**CI_VERTE, **{n.replace("_", "-"): v for n, v in controles.items()}})

    marque = os.path.join(env["OBSIA_UI_DATA"], "retenue-par-la-ci")

    def oublier_la_retenue():
        if os.path.exists(marque):
            os.remove(marque)

    def retenu(libelle, code_attendu, mot, **variantes):
        """Le passage ne déploie pas, le dit une fois dans la trace, et le
        passage suivant ne répète pas la même ligne."""
        # Chaque cas repart sans mémoire de la ligne du cas précédent.
        oublier_la_retenue()
        avant = trace_lue()
        r = passer(**variantes)
        nouvelles = trace_lue()[len(avant):]
        verifier(libelle, r.returncode == code_attendu and tete() == premier and redemarrages() == 0
                 and mot in nouvelles and vise[:7] in nouvelles,
                 f"rc={r.returncode} head={tete()[:7]} trace={nouvelles!r} stderr={r.stderr[-200:]!r}")
        avant = trace_lue()
        passer(**variantes)
        verifier("… et le passage suivant ne répète pas la ligne", trace_lue() == avant,
                 repr(trace_lue()[len(avant):]))

    vise = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    ci(verifier=("in_progress", None))
    retenu("CI en cours : rien ne bouge, sortie 0, la trace le dit", 0, "CI en cours")
    verifier("les contrôles lus sont ceux du commit visé, pas de la branche",
             CI["demandes"] and all(f"/commits/{vise}/check-runs" in d for d in CI["demandes"]), str(CI["demandes"][-1:]))
    # Les contrôles finissent un à un : le même sommet ne se redit pas.
    avant = trace_lue()
    ci(verifier=("in_progress", None), couverture=("in_progress", None))
    passer()
    verifier("la liste des contrôles en attente change : toujours une seule ligne", trace_lue() == avant,
             repr(trace_lue()[len(avant):]))
    # Une CI qui ne finit jamais ne gèle pas les déploiements en silence.
    r = passer(OBSIA_UI_CI_ATTENTE_MAX=0)
    nouvelles = trace_lue()[len(avant):]
    verifier("attente de la CI dépassée : sortie 1, une ligne distincte, rien ne bouge",
             r.returncode == 1 and "CI sans verdict" in nouvelles and vise in nouvelles and tete() == premier,
             f"rc={r.returncode} {nouvelles!r}")
    avant = trace_lue()
    r = passer(OBSIA_UI_CI_ATTENTE_MAX=0)
    verifier("… redite par la sortie 1, pas par la trace", r.returncode == 1 and trace_lue() == avant,
             f"rc={r.returncode} {trace_lue()[len(avant):]!r}")
    verifier("la mémoire de la retenue vit dans les données, pas à côté du verrou",
             os.path.exists(marque) and not os.path.exists(env["OBSIA_UI_VERROU"] + ".ci"))
    ci(verifier=("completed", "failure"))
    retenu("CI rouge : rien ne bouge, sortie 1, la trace nomme le contrôle", 1, "CI rouge (verifier")
    ci(couverture=("completed", "cancelled"))
    retenu("un contrôle annulé n'est pas vert", 1, "CI rouge (couverture")
    ci(systemd=("completed", "skipped"))
    retenu("un contrôle exigé mais sauté n'est pas vert", 1, "CI rouge (systemd")
    ci(verifier=("completed", "failure"), couverture=("in_progress", None))
    retenu("rouge et en cours à la fois : rouge", 1, "CI rouge (verifier")
    ci()
    CI["controles"] = {}
    retenu("aucun contrôle encore créé : en cours, jamais vert", 0, "CI en cours")
    CI["controles"] = {n: v for n, v in CI_VERTE.items() if n != "systemd"}
    retenu("un contrôle exigé manque à la liste : en cours, jamais vert", 0, "CI en cours")
    ci(code=403)
    retenu("GitHub refuse (limite de requêtes) : pas de déploiement, et c'est dit", 1, "CI illisible")
    ci(corps=b"<html>panne</html>")
    retenu("une réponse qui n'est pas du JSON : pas de déploiement", 1, "CI illisible")
    ci(corps=b"[1, 2]")
    retenu("un JSON d'une autre forme : pas de déploiement", 1, "CI illisible")
    ci()
    # Le port 9 (discard) n'écoute pas : la connexion est refusée.
    retenu("GitHub injoignable : pas de déploiement, et c'est dit", 1, "CI illisible",
           OBSIA_UI_CI_API="http://127.0.0.1:9/ci")
    retenu("amont hors de GitHub, sans adresse réglée : pas de déploiement", 1, "CI illisible",
           OBSIA_UI_CI_API=None)

    # L'adresse déduite de l'amont : un faux curl note l'adresse demandée.
    shims_curl = os.path.join(travail, "shims-curl")
    os.makedirs(shims_curl)
    with open(os.path.join(shims_curl, "curl"), "w", encoding="utf-8") as f:
        f.write(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> {marqueurs}/curl.log\nexit 22\n")
    os.chmod(os.path.join(shims_curl, "curl"), 0o755)
    for amont in ("https://github.com/epreuve/un.depot.git", "git@github.com:epreuve/un.depot"):
        commander(clone, "git", "config", "remote.origin.url", amont)
        commander(clone, "git", "config", f"url.{nu}.insteadOf", amont)
        passer(OBSIA_UI_CI_API=None, PATH=shims_curl + os.pathsep + env["PATH"])
        with open(os.path.join(marqueurs, "curl.log"), encoding="utf-8") as f:
            demandees = f.read()
        verifier(f"l'adresse des contrôles se déduit de l'amont {amont}",
                 f"https://api.github.com/repos/epreuve/un.depot/commits/{vise}/check-runs" in demandees, demandees)
        os.remove(os.path.join(marqueurs, "curl.log"))
        commander(clone, "git", "config", "--remove-section", f"url.{nu}")
    commander(clone, "git", "config", "remote.origin.url", nu)

    # Le passage forcé : à la main, sans lire la CI, et consigné.
    ci(verifier=("completed", "failure"))
    CI["demandes"].clear()
    r = passer("forcer")
    verifier("forcer : déploie malgré une CI rouge, sans la lire, et la trace dit « forcé »",
             r.returncode == 0 and tete() == vise and redemarrages() == 1 and not CI["demandes"]
             and f"forcé {vise}" in trace_lue() and "déployé" in trace_lue().splitlines()[-1],
             f"rc={r.returncode} trace={trace_lue()[-300:]!r} stderr={r.stderr[-200:]!r}")
    commander(clone, "git", "reset", "--hard", "-q", premier)
    os.remove(trace)
    os.remove(os.path.join(marqueurs, "redemarrages.log"))
    ci()
    r = passer()
    verifier("CI verte (plancher sauté sur main) : le sommet se déploie",
             r.returncode == 0 and tete() == vise and "déployé" in trace_lue() and "forcé" not in trace_lue(),
             f"rc={r.returncode} trace={trace_lue()!r} stderr={r.stderr[-200:]!r}")
    commander(clone, "git", "reset", "--hard", "-q", premier)
    os.remove(trace)
    os.remove(os.path.join(marqueurs, "redemarrages.log"))

    # Un contrôle ajouté ou renommé dans la CI doit l'être aussi au déployeur.
    with open(os.path.join(RACINE, ".github", "workflows", "verifier.yml"), encoding="utf-8") as f:
        workflow = f.read()
    taches = noms_des_controles(workflow)
    verifier("le nom d'un contrôle est le `name:` de sa tâche, sinon son identifiant",
             noms_des_controles("on:\n  push:\njobs:\n  a_1:\n    name: Vérifier (suites)  # note\n    steps:\n"
                                "      - name: pas\n  node20:  # note\n    steps:\n      - name: pas\n")
             == {"Vérifier (suites)", "node20"})
    with open(DEPLOYER, encoding="utf-8") as f:
        exiges = re.search(r'^CONTROLES_CI="([^"]*)"', f.read(), re.M)
    verifier("les contrôles exigés sont les tâches de verifier.yml, plancher excepté (PR seulement)",
             exiges is not None and set(exiges.group(1).split("|")) == taches - {"plancher"}, f"{exiges} {taches}")

    plancher = workflow.split("\n  plancher:\n", 1)[1]
    verifier("plancher n'est pas exigé parce qu'il ne tourne que sur les PR : sa condition le dit",
             re.search(r"^    if: github\.event_name == 'pull_request'$", plancher, re.M) is not None)
    # Une matrice nomme ses contrôles « tâche (valeur) » : l'exigé n'existerait plus.
    verifier("aucune tâche de la CI n'est une matrice, dont les noms échapperaient à la liste",
             "strategy:" not in workflow and "matrix" not in workflow)

    # -- rien ne se devine (aperçu d'installation du 2026-11-18) -----------
    r = passer(OBSIA_UI_URL_TEST=None, OBSIA_UI_ENV=env_inconnu)
    verifier("sans adresse réglée ni .env lisible : refus net, rien tenté",
             r.returncode == 1 and "adresse devinée" in r.stderr and not os.path.exists(os.path.join(marqueurs, "redemarrages.log")),
             f"rc={r.returncode} {r.stderr[-200:]}")
    r = passer(OBSIA_UI_TRACE=None)
    verifier("sans OBSIA_UI_TRACE : refus net — jamais une trace hors du coffre",
             r.returncode == 1 and "OBSIA_UI_TRACE" in r.stderr and trace_lue() == "",
             f"rc={r.returncode} {r.stderr[-200:]}")

    # -- le verrou -----------------------------------------------------------
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# deuxième état\n"))
    deuxieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    verrou = os.path.join(travail, "deploiement.lock")
    teneur = subprocess.Popen(["flock", verrou, "sleep", "15"], start_new_session=True)
    time.sleep(0.5)
    r = passer(OBSIA_UI_VERROU=verrou)
    verifier("un déploiement en cours refuse le passage : rien ne bouge, la trace le dit",
             r.returncode == 0 and tete() == premier and "déjà en cours" in trace_lue()
             and not os.path.exists(os.path.join(marqueurs, "redemarrages.log")),
             f"rc={r.returncode} head={tete()[:7]} trace={trace_lue()!r}")
    os.killpg(os.getpgid(teneur.pid), signal.SIGTERM)
    teneur.wait()

    # -- déploiement ff-only -------------------------------------------------
    r = passer(OBSIA_UI_VERROU=verrou)
    verifier("un sommet nouveau se déploie : ff-only, redémarrage, trace écrite",
             r.returncode == 0 and tete() == deuxieme and "déployé" in trace_lue() and deuxieme[:7] in trace_lue()
             and "déjà en cours" in trace_lue(),
             f"rc={r.returncode} {r.stderr[-300:]}")

    # -- requirements par pip ------------------------------------------------
    pousser(lambda p: open(os.path.join(p, "requirements.txt"), "a").write("nouvelle-dependance==1\n"))
    troisieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    r = passer()
    verifier("requirements.txt changé : dépendances réinstallées par le pip du venv, la trace le dit",
             r.returncode == 0 and tete() == troisieme and os.path.exists(os.path.join(marqueurs, "pip.log"))
             and "dépendances réinstallées" in trace_lue(),
             f"rc={r.returncode} pip={os.path.exists(os.path.join(marqueurs, 'pip.log'))}")

    # -- l'adresse depuis le .env (hôte) et du lanceur (port effectif) ------
    # Le .env porte l'hôte et PAS le port : le port effectif se lit du réglage
    # du lanceur — lire OBSIA_UI_PORT du .env ferait éprouver 8080 à un service
    # qui écoute 8081 (relecture de #240). Un .env avec un port divergent ne doit
    # pas tromper le déploiement.
    with open(os.path.join(clone, ".env"), "w", encoding="utf-8") as f:
        f.write("OBSIA_UI_HOST=127.0.0.1\nOBSIA_UI_PORT=9999\n")
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# troisième état\n"))
    quatrieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    r = passer(OBSIA_UI_URL_TEST=None, OBSIA_UI_ENV=None)
    verifier("sans surcharge : l'hôte vient du .env, le port du lanceur — jamais celui du .env",
             r.returncode == 0 and tete() == quatrieme,
             f"rc={r.returncode} {r.stderr[-300:]}")
    r = passer(OBSIA_UI_URL_TEST=None, OBSIA_UI_ENV=None, OBSIA_UI_LANCEUR=lanceur_sans_port)
    verifier("port effectif illisible du lanceur : refus net, jamais deviné",
             r.returncode == 1 and "refuse de deviner" in r.stderr and tete() == quatrieme,
             f"rc={r.returncode} {r.stderr[-200:]}")
    # Deux fichiers de réglages : même refus que le lanceur, pas de choix en silence.
    os.makedirs(os.path.join(xdg, "obsia-ui"), exist_ok=True)
    with open(os.path.join(xdg, "obsia-ui", ".env"), "w", encoding="utf-8") as f:
        f.write("OBSIA_UI_HOST=127.0.0.1\n")
    r = passer(OBSIA_UI_URL_TEST=None, OBSIA_UI_ENV=None)
    verifier("deux .env à la fois : refus, comme le lanceur qui ne choisit pas en silence",
             r.returncode == 1 and "Deux fichiers" in r.stderr and tete() == quatrieme,
             f"rc={r.returncode} {r.stderr[-200:]}")
    os.remove(os.path.join(xdg, "obsia-ui", ".env"))

    # -- requirements par uv (venv uv sans pip) ----------------------------
    pousser(lambda p: open(os.path.join(p, "requirements.txt"), "a").write("encore-une==2\n"))
    cinquieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    r = passer(OBSIA_UI_VENV=venv_uv)
    verifier("un venv uv sans pip : uv installe les dépendances dedans",
             r.returncode == 0 and tete() == cinquieme and os.path.exists(os.path.join(marqueurs, "uv.log"))
             and "dépendances réinstallées" in trace_lue(),
             f"rc={r.returncode} uv={os.path.exists(os.path.join(marqueurs, 'uv.log'))} {r.stderr[-200:]}")

    # -- aucun moyen d'installer : refus bruyant, retour arrière ------------
    sixieme_avant = tete()
    pousser(lambda p: open(os.path.join(p, "requirements.txt"), "a").write("derniere==3\n"))
    sixieme = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    r = passer(OBSIA_UI_VENV=venv_muet, OBSIA_UI_UV=uv_casse)
    verifier("ni pip, ni uv exécutable, ni python -m pip : refus bruyant et retour arrière",
             r.returncode == 1 and tete() == sixieme_avant
             and "retour arrière" in trace_lue() and "dépendances" in trace_lue().splitlines()[-1],
             f"rc={r.returncode} head={tete()[:7]} {r.stderr[-200:]}")

    # -- retour arrière sur échec de vérification ---------------------------
    # L'échec est propre au sommet déployé, pas à la page (relecture de #241 :
    # le retour arrière se vérifie lui aussi) : l'unité s'annonce inactive au
    # premier contrôle, puis redevient active — le sommet d'avant relancé
    # doit passer les deux épreuves, et la trace le dire.
    marqueur_inactive = os.path.join(marqueurs, "inactive-une-fois")
    compteur_inactive = os.path.join(marqueurs, "inactive-vu")
    with open(os.path.join(shims, "systemctl"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                'case "$*" in *is-active*) '
                f'if [ -f {marqueur_inactive} ] && [ ! -f {compteur_inactive} ]; then '
                f'touch {compteur_inactive}; echo inactive; exit 1; fi; '
                "echo active; exit 0 ;; esac\n"
                "exit 0\n")
    os.chmod(os.path.join(shims, "systemctl"), 0o755)
    avant = tete()
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# état rompu\n"))
    rompu = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    open(marqueur_inactive, "w").close()
    r = passer()
    os.remove(marqueur_inactive)
    verifier("vérification échouée : retour arrière au sommet d'avant, vérifié, trace de retour",
             r.returncode == 1 and tete() == avant and "retour arrière" in trace_lue() and rompu[:7] in trace_lue()
             and "service relancé et vérifié sur le sommet d'avant" in trace_lue().splitlines()[-1]
             and "INCOMPLET" not in trace_lue().splitlines()[-1],
             f"rc={r.returncode} head={tete()[:7]} trace={trace_lue().splitlines()[-1]!r}")
    # La suite n'a plus besoin de la page : les épreuves qui suivent échouent
    # au redémarrage, avant toute adresse éprouvée.
    page.shutdown()
    page.server_close()
    page.socket.close()

    # -- le lanceur meurt : sa sortie se voit, pas d'échec muet -----------
    # (aperçu de vérification du 2026-11-18 : sops absent du PATH de l'unité,
    # le lanceur mourait en silence — six essais pour le diagnostic.)
    guardes_avant = tete()
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# état fantôme\n"))
    fantome = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    lanceur_fantome = os.path.join(travail, "lanceur-fantome.sh")
    with open(lanceur_fantome, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                "echo 'le lanceur meurt : sops introuvable' >&2\n"
                "exit 1\n")
    os.chmod(lanceur_fantome, 0o755)
    r = passer(OBSIA_UI_LANCEUR=lanceur_fantome)
    verifier("lanceur mort : sa sortie se voit sur stderr et dans la trace — retour arrière INCOMPLET",
             r.returncode == 1 and tete() == guardes_avant
             and "relance échouée — le lanceur a dit :" in r.stderr
             and "le lanceur meurt : sops introuvable" in r.stderr
             and "INCOMPLET" in r.stderr
             and "INCOMPLET" in trace_lue().splitlines()[-1]
             and "le lanceur a dit" in trace_lue().splitlines()[-1]
             and "le lanceur meurt : sops introuvable" in trace_lue().splitlines()[-1],
             f"rc={r.returncode} head={tete()[:7]} stderr={r.stderr[-200:]!r} trace={trace_lue().splitlines()[-1]!r}")

    # Même verdict quand c'est la relance du retour arrière qui meurt :
    # la première passe relance bien, la vérification échoue, et la seconde
    # relance (celle du retour arrière) meurt — INCOMPLET, pas de silence.
    lanceur_mourant = os.path.join(travail, "lanceur-mourant.sh")
    marqueur_relances = os.path.join(marqueurs, "relances-mourant")
    with open(lanceur_mourant, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                f"mkdir -p {marqueurs}\n"
                f"printf '%s\\n' \"$*\" >> {marqueur_relances}\n"
                'if [ -f "$0.voici" ]; then echo "le retour arrière ne relance pas" >&2; exit 1; fi\n'
                f'touch "$0.voici"\n')
    os.chmod(lanceur_mourant, 0o755)
    r = passer(OBSIA_UI_LANCEUR=lanceur_mourant)
    verifier("la relance du retour arrière qui meurt : trace « INCOMPLET », sortie non nulle",
             r.returncode == 1 and "INCOMPLET" in trace_lue().splitlines()[-1]
             and "le retour arrière ne relance pas" in r.stderr,
             f"rc={r.returncode} trace={trace_lue().splitlines()[-1]!r}")

    # -- la barrière anti-secret de la trace (relecture de #241) ------------
    # La garantie que le lanceur n'imprime jamais le jeton est structurelle ;
    # la trace pose pourtant sa barrière : une valeur à forme de secret dans
    # la première ligne du lanceur s'y masque — le diagnostic ne cède pas
    # au secret, il le barre.
    apres_secret = tete()
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# état secret\n"))
    lanceur_secret = os.path.join(travail, "lanceur-secret.sh")
    with open(lanceur_secret, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                "echo 'échec : jeton ghp_abcdefghijklmnopqrstuvwxyz123456 refusé' >&2\n"
                "exit 1\n")
    os.chmod(lanceur_secret, 0o755)
    r = passer(OBSIA_UI_LANCEUR=lanceur_secret)
    verifier("une forme de secret dans la parole du lanceur se masque dans la trace — jamais recopiée",
             r.returncode == 1 and tete() == apres_secret
             and "ghp_" in r.stderr
             and "ghp_" not in trace_lue().splitlines()[-1]
             and "[secret masqué]" in trace_lue().splitlines()[-1],
             f"rc={r.returncode} trace={trace_lue().splitlines()[-1]!r}")

    # -- le reset du retour arrière échoue : rien ne se tait (relecture #241)
    # Un verrou Git sur l'index ferait échouer le reset sous set -e, sans
    # consigner — l'arbre resterait déployé et la trace muette. Le shim git
    # simule ce refus : la trace doit dire « IMPOSSIBLE » et l'état réel.
    avant_reset = tete()
    pousser(lambda p: open(os.path.join(p, "app.py"), "a").write("# état coincé\n"))
    coince = commander(poste, "git", "rev-parse", "HEAD").stdout.strip()
    git_shim = os.path.join(shims, "git")
    with open(git_shim, "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\n"
                'case "$1" in reset) echo "simulons : index verrouillé" >&2; exit 3 ;; esac\n'
                f'exec {GIT_VRAI} "$@"\n')
    os.chmod(git_shim, 0o755)
    r = passer(OBSIA_UI_LANCEUR=lanceur_fantome)
    os.remove(git_shim)
    verifier("reset du retour arrière échoué : trace « IMPOSSIBLE », sortie non nulle, état réel dit",
             r.returncode == 1 and tete() == coince
             and "IMPOSSIBLE" in trace_lue().splitlines()[-1]
             and coince[:7] in trace_lue().splitlines()[-1]
             and "l'arbre est resté sur" in trace_lue().splitlines()[-1]
             and "n'a pas rejoint" in r.stderr,
             f"rc={r.returncode} head={tete()[:7]} trace={trace_lue().splitlines()[-1]!r}")

    # -- sops absent : le timer refuse de s'installer en silence -----------
    # Le PATH de systemd --user ne voit pas ~/.local/bin : l'installation
    # doit exiger sops ici, avant d'écrire une unité condamnée. Le PATH est
    # reconstruit sans sops, où qu'il vive : un poste de développement qui
    # l'a dans /usr/bin ne doit pas faire échouer l'épreuve (relecture #306,
    # mineur 4).
    bin_sans_sops = os.path.join(travail, "bin-sans-sops")
    os.makedirs(bin_sans_sops)
    for racine in ("/usr/bin", "/bin"):
        if not os.path.isdir(racine):
            continue
        for nom in os.listdir(racine):
            cible = os.path.join(bin_sans_sops, nom)
            if nom != "sops" and not os.path.lexists(cible):
                os.symlink(os.path.join(racine, nom), cible)
    # L'épreuve dit elle-même qu'elle est hermétique : si un sops traînait
    # encore dans ce PATH, le refus éprouvé ne viendrait pas de son absence.
    path_sans_sops = shims + os.pathsep + bin_sans_sops
    verifier("le PATH de l'épreuve « sops absent » n'y contient pas sops",
             shutil.which("sops", path=path_sans_sops) is None,
             f"sops trouvé : {shutil.which('sops', path=path_sans_sops)}")
    r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                       env={**os.environ, **env,
                            "PATH": path_sans_sops},
                       capture_output=True, text=True, timeout=120)
    verifier("installer-timer sans sops dans le PATH : refus bruyant, sortie non nulle, pas d'unité écrite",
             r.returncode == 1 and "sops est absent du PATH" in r.stderr
             and not os.path.exists(os.path.join(xdg, "systemd", "user", "obsia-ui-deploiement.service")),
             f"rc={r.returncode} {r.stderr[-200:]}")

    # Le PATH porté suit le même régime que les chemins du lanceur (relecture
    # de #242) : `%` est un spécificateur systemd — un PATH qui en porte ne
    # s'écrit pas dans l'unité, l'installation le refuse bruyamment.
    stub_sops = os.path.join(travail, "sops-stub")
    os.makedirs(stub_sops)
    with open(os.path.join(stub_sops, "sops"), "w", encoding="utf-8") as f:
        f.write("#!/usr/bin/env bash\nexit 0\n")
    os.chmod(os.path.join(stub_sops, "sops"), 0o755)
    r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                       env={**os.environ, **env,
                            "PATH": shims + os.pathsep + stub_sops + os.pathsep
                                    + "/usr/bin:/bin" + os.pathsep + travail + "/cent%borne"},
                       capture_output=True, text=True, timeout=120)
    verifier("installer-timer avec un % dans le PATH : refus bruyant, pas d'unité écrite",
             r.returncode == 1 and "%" in r.stderr and "PATH" in r.stderr
             and not os.path.exists(os.path.join(xdg, "systemd", "user", "obsia-ui-deploiement.service"))
             and not os.path.exists(os.path.join(xdg, "systemd", "user", "obsia-ui-deploiement.timer")),
             f"rc={r.returncode} {r.stderr[-200:]}")

    # -- flock absent -------------------------------------------------------
    sans_flock = os.path.join(travail, "sans-flock-lock")
    os.makedirs(sans_flock)
    trace_flock = trace_lue()
    r = subprocess.run([shutil.which("bash"), DEPLOYER],
                       env={**os.environ, **env,
                            "PATH": sans_flock + os.pathsep + shims,
                            "OBSIA_UI_URL_TEST": "http://127.0.0.1:1", "OBSIA_UI_VERROU": verrou},
                       capture_output=True, text=True, timeout=120)
    verifier("flock absent : refus bruyant, sortie non nulle, pas de trace",
             r.returncode == 1 and "flock est absent" in r.stderr and trace_lue() == trace_flock,
             f"rc={r.returncode} {r.stderr[-200:]}")

    # -- arbre sale, hors de main ------------------------------------------
    with open(os.path.join(clone, "app.py"), "a", encoding="utf-8") as f:
        f.write("# modification locale du clone de service\n")
    trace_avant = trace_lue()
    r = passer()
    verifier("un arbre sale refuse le déploiement en le disant, sans toucher à la trace",
             r.returncode == 1 and "propre" in r.stderr and trace_lue() == trace_avant,
             f"rc={r.returncode} {r.stderr[-200:]}")
    commander(clone, "git", "checkout", "-b", "hors-deploy", "-q")
    r = passer()
    verifier("hors de main, pas de déploiement",
             r.returncode == 1 and "main" in r.stderr, f"rc={r.returncode} {r.stderr[-200:]}")

    # -- installer-timer : les Environment= sont quotés --------------------
    r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                       env={**os.environ, **env,
                            "OBSIA_UI_TRACE": "/srv/mon coffre/_MAINTENANCE/deploiements-$chose.md",
                            "OBSIA_UI_URL_TEST": "http://100.64.0.6:8081",
                            "PATH": shims + os.pathsep + shims_sops + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin")},
                       capture_output=True, text=True, timeout=120)
    unites = os.path.join(xdg, "systemd", "user")
    service_ecrit = os.path.join(unites, "obsia-ui-deploiement.service")
    timer_ecrit = os.path.join(unites, "obsia-ui-deploiement.timer")
    with open(service_ecrit, encoding="utf-8") as f:
        unites_contenu = f.read()
    verifier("installer-timer écrit l'unité et le timer",
             r.returncode == 0 and os.path.exists(service_ecrit) and os.path.exists(timer_ecrit),
             f"rc={r.returncode} {r.stderr[-200:]}")
    verifier("les Environment= sont quotés : un chemin avec espace et un $ échappés pour systemd",
             'Environment="OBSIA_UI_TRACE=/srv/mon coffre/_MAINTENANCE/deploiements-$$chose.md"' in unites_contenu
             and 'Environment="OBSIA_UI_URL_TEST=http://100.64.0.6:8081"' in unites_contenu,
             str([l for l in unites_contenu.splitlines() if "Environment=" in l]))
    # Le PATH du shell qui installe suit l'unité (relecture de #241) : sans lui,
    # systemd --user ne voit pas ~/.local/bin, où vit sops — le lanceur mourait
    # en silence à chaque passage (aperçu de vérification du 2026-11-18).
    lignes_path = [l for l in unites_contenu.splitlines() if l.startswith("Environment=\"PATH=")]
    path_instal = os.environ.get("PATH", "")
    # Le dossier où l'installation a trouvé sops doit y rester visible : le
    # PATH écrit est celui du shell qui vient de réussir, pas une coïncidence
    # de mise en page (relecture #306, mineur 5).
    verifier("l'unité porte le PATH de l'installation, quoté — sops y reste visible",
             len(lignes_path) == 1 and lignes_path[0].startswith("Environment=\"PATH=")
             and path_instal.split(os.pathsep)[0] in lignes_path[0]
             and shims_sops in lignes_path[0]
             and lignes_path[0].endswith('"'),
             str(lignes_path))
    # Et pas seulement par coïncidence de mise en page : le PATH embarqué,
    # extrait de l'unité, doit rendre le sops factice à qui le cherche.
    chemin_path = lignes_path[0][len('Environment="PATH='):-1]
    sops_embarque = shutil.which("sops", path=chemin_path)
    verifier("le PATH embarqué de l'unité rend le sops de l'installation",
             sops_embarque is not None and sops_embarque.startswith(shims_sops + os.sep),
             f"trouvé : {sops_embarque}")

    shutil.rmtree(travail, ignore_errors=True)
    print()
    if ECHECS:
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Déploiement automatique : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
