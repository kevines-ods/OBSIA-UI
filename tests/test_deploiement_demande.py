#!/usr/bin/env python3
"""Tranche U3 — le déployeur en mode manuel, et la demande de mise à jour
(cadrage du menu « Mise à jour », M2 et M3).

Tout se joue sans réseau et sans rien toucher du vrai service : un amont nu
local, un clone, un lanceur, un `systemctl` et une page factices ; le verrou,
les données, la trace et le fichier de réglages vivent dans le dossier de
l'épreuve. Le vrai script est exécuté tel quel.

  1. auto (par défaut) : un sommet nouveau se déploie, comme avant ;
  2. manuel sans demande : rien ne bouge, aucun redémarrage ;
  3. manuel avec une demande : elle est consommée juste après le verrou, le
     déploiement a lieu, la trace porte son identifiant, rien ne reste ;
  4. demande et déjà à jour : la trace le dit, avec l'identifiant ;
  5. demande et fetch en échec : capturé, consigné avec l'identifiant, sortie 1 ;
  6. verrou pris : la demande n'est pas lue, elle reste pour le passage suivant ;
  7. demande ou « …en-cours » de plus de 24 h : balayés et consignés ;
  8. demande et retour arrière : la trace porte l'identifiant et le verdict ;
  9. CI en cours : la demande reste en place ; CI rouge : elle est consommée,
     la trace porte son identifiant ; forcer passe outre le mode manuel ;
 10. installer-timer reprend OBSIA_UI_ENV de l'unité de l'interface et pose
     OBSIA_UI_DATA=$DEPOT/data et OBSIA_UI_TRACE dans l'unité du déployeur.

Usage : python3 tests/test_deploiement_demande.py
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


def commander(cwd, *args):
    e = dict(os.environ, GIT_AUTHOR_NAME="epreuve", GIT_AUTHOR_EMAIL="e@p.re",
             GIT_COMMITTER_NAME="epreuve", GIT_COMMITTER_EMAIL="e@p.re")
    return subprocess.run(args, cwd=cwd, env=e, capture_output=True, text=True, timeout=120)


PAGE = {"code": 200, "occupe": False}
#: L'état des contrôles GitHub du commit visé : (status, conclusion).
CI = {"etat": ("completed", "success")}
CONTROLES = ("verifier", "couverture", "systemd", "windows-lanceur")


class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/ci/"):
            corps = json.dumps({"check_runs": [{"name": n, "status": CI["etat"][0], "conclusion": CI["etat"][1]}
                                               for n in CONTROLES]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
            return
        corps = (b'{"occupe": true}' if PAGE["occupe"] else b'{"occupe": false}') if self.path == "/occupation" else b""
        self.send_response(PAGE["code"])
        self.send_header("content-length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *a):
        pass


def ecrire(chemin, texte, executable=False):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    if executable:
        os.chmod(chemin, 0o755)
    return chemin


def main():
    travail = tempfile.mkdtemp(prefix="obsia-deploiement-demande-")
    nu, clone, poste = (os.path.join(travail, n) for n in ("nu.git", "clone", "poste"))
    marqueurs = os.path.join(travail, "marqueurs")
    shims = os.path.join(travail, "shims")
    donnees = os.path.join(travail, "donnees")
    for d in (marqueurs, shims, donnees):
        os.makedirs(d)
    trace = os.path.join(travail, "trace.md")
    reglages = os.path.join(travail, "reglages.env")
    verrou = os.path.join(travail, "deploiement.lock")
    demande = os.path.join(donnees, "demande-de-mise-a-jour")

    page = http.server.HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()
    port = page.server_address[1]

    commander(travail, "git", "init", "--bare", "--initial-branch=main", nu)
    commander(travail, "git", "clone", nu, poste)
    ecrire(os.path.join(poste, "requirements.txt"), "# rien\n")
    ecrire(os.path.join(poste, "app.py"), "# le service d'épreuve\n")
    commander(poste, "git", "add", "-A")
    commander(poste, "git", "commit", "-m", "premier sommet")
    commander(poste, "git", "push", "origin", "main")
    commander(travail, "git", "clone", nu, clone)

    lanceur = ecrire(os.path.join(travail, "lanceur.sh"),
                     f'PORT="{port}"\n#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> {marqueurs}/redemarrages.log\n', True)
    ecrire(os.path.join(shims, "systemctl"),
           "#!/usr/bin/env bash\n"
           f"printf '%s\\n' \"$*\" >> {marqueurs}/systemctl.log\n"
           'case "$*" in\n'
           "  *is-active*) echo active; exit 0 ;;\n"
           "  *'show -p Environment'*) echo 'OBSIA_UI_ENV=\"/srv/un coffre/obsia-ui.env\" AUTRE=1' ;;\n"
           "esac\nexit 0\n", True)
    ecrire(os.path.join(shims, "sops"), "#!/usr/bin/env bash\nexit 0\n", True)
    ecrire(reglages, "OBSIA_UI_HOST=127.0.0.1\n")
    xdg = os.path.join(travail, "xdg")
    os.makedirs(xdg)
    env = {"OBSIA_UI_DEPOT": clone, "OBSIA_UI_LANCEUR": lanceur, "OBSIA_UI_UNIT": "obsia-ui-essai-u3",
           "OBSIA_UI_VENV": os.path.join(travail, "venv"), "OBSIA_UI_TRACE": trace,
           "OBSIA_UI_ENV": reglages, "OBSIA_UI_DATA": donnees, "OBSIA_UI_VERROU": verrou,
           "OBSIA_UI_CI_API": f"http://127.0.0.1:{port}/ci",
           "XDG_CONFIG_HOME": xdg, "PATH": shims + os.pathsep + os.environ["PATH"]}

    def passer(commande=None, **variantes):
        e = {**os.environ, **env}
        e.pop("OBSIA_UI_URL_TEST", None)  # l'adresse se lit du lanceur, sauf variante
        for cle, valeur in variantes.items():
            if valeur is None:
                e.pop(cle, None)
            else:
                e[cle] = str(valeur)
        return subprocess.run(["bash", DEPLOYER] + ([commande] if commande else []),
                              env=e, capture_output=True, text=True, timeout=180)

    def pousser(nom):
        ecrire(os.path.join(poste, nom), nom + "\n")
        commander(poste, "git", "add", "-A")
        commander(poste, "git", "commit", "-m", nom)
        commander(poste, "git", "push", "origin", "main")
        return commander(poste, "git", "rev-parse", "HEAD").stdout.strip()

    def tete():
        return commander(clone, "git", "rev-parse", "HEAD").stdout.strip()

    def trace_lue():
        try:
            with open(trace, encoding="utf-8") as f:
                return f.read()
        except FileNotFoundError:
            return ""

    def redemarrages():
        try:
            with open(os.path.join(marqueurs, "redemarrages.log"), encoding="utf-8") as f:
                return len(f.read().splitlines())
        except FileNotFoundError:
            return 0

    def deposer(identifiant, age=0):
        ecrire(demande, f"id={identifiant}\ndate=2026-11-28T10:00:00+01:00\n")
        if age:
            os.utime(demande, (time.time() - age, time.time() - age))

    def mode(valeur):
        ecrire(reglages, "OBSIA_UI_HOST=127.0.0.1\n" + (f"OBSIA_UI_MISE_A_JOUR={valeur}\n" if valeur else ""))

    try:
        # 1. auto (par défaut) : comme avant.
        sommet = pousser("a.txt")
        r = passer()
        verifier("auto (par défaut) : un sommet nouveau se déploie, comme avant",
                 r.returncode == 0 and tete() == sommet and "déployé" in trace_lue(), f"rc={r.returncode} {r.stderr[-300:]}")

        # 2. manuel sans demande : rien ne bouge.
        mode("manuel")
        avant, n = tete(), redemarrages()
        sommet = pousser("b.txt")
        r = passer()
        verifier("manuel sans demande : rien ne bouge, aucun redémarrage",
                 r.returncode == 0 and tete() == avant and redemarrages() == n, f"rc={r.returncode} {r.stderr[-300:]}")

        # 3. manuel avec une demande : consommée, déployée, tracée.
        deposer("dem-001")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-001" in l]
        verifier("manuel avec une demande : le sommet se déploie",
                 r.returncode == 0 and tete() == sommet, f"rc={r.returncode} {r.stderr[-300:]}")
        verifier("… la trace porte l'identifiant de la demande et le verdict",
                 lignes and "déployé" in lignes[-1], str(lignes))
        verifier("… et rien ne reste de la demande", not os.path.exists(demande)
                 and not os.path.exists(demande + ".en-cours"))

        # 4. déjà à jour.
        deposer("dem-002")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-002" in l]
        verifier("demande et déjà à jour : la trace le dit, avec l'identifiant",
                 r.returncode == 0 and lignes and "déjà à jour" in lignes[-1] and not os.path.exists(demande + ".en-cours"),
                 str(lignes))

        # 5. fetch en échec.
        commander(clone, "git", "remote", "set-url", "origin", os.path.join(travail, "absent.git"))
        deposer("dem-003")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-003" in l]
        verifier("demande et fetch en échec : capturé, consigné avec l'identifiant, sortie 1",
                 r.returncode == 1 and lignes and "fetch en échec" in lignes[-1]
                 and not os.path.exists(demande + ".en-cours"), f"rc={r.returncode} {lignes}")
        commander(clone, "git", "remote", "set-url", "origin", nu)

        # 6. verrou pris : la demande reste.
        sommet = pousser("c.txt")
        deposer("dem-004")
        teneur = subprocess.Popen(["flock", verrou, "sleep", "15"], start_new_session=True)
        time.sleep(0.5)
        try:
            r = passer()
        finally:
            os.killpg(os.getpgid(teneur.pid), signal.SIGTERM)
            teneur.wait()
        verifier("verrou pris : la demande n'est pas lue, elle reste pour le passage suivant",
                 r.returncode == 0 and os.path.exists(demande) and "déjà en cours" in trace_lue()
                 and tete() != sommet, f"rc={r.returncode}")
        r = passer()
        verifier("… et le passage suivant la sert", tete() == sommet
                 and any("dem-004" in l and "déployé" in l for l in trace_lue().splitlines()))

        # 7. balayage au-delà de 24 h.
        sommet = pousser("d.txt")
        deposer("dem-005", age=25 * 3600)
        avant = tete()
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-005" in l]
        verifier("une demande de plus de 24 h est balayée et consignée, jamais servie",
                 lignes and "expirée" in lignes[-1] and not os.path.exists(demande) and tete() == avant, str(lignes))
        ecrire(demande + ".en-cours", "id=dem-006\n")
        os.utime(demande + ".en-cours", (time.time() - 25 * 3600,) * 2)
        r = passer()
        verifier("un « …en-cours » de plus de 24 h (passage tué) est balayé et consigné",
                 not os.path.exists(demande + ".en-cours")
                 and any("dem-006" in l and "expirée" in l for l in trace_lue().splitlines()))

        # 8. retour arrière, avec l'identifiant.
        deposer("dem-007")
        PAGE["code"] = 500
        try:
            r = passer()
        finally:
            PAGE["code"] = 200
        lignes = [l for l in trace_lue().splitlines() if "dem-007" in l]
        verifier("demande et retour arrière : la trace porte l'identifiant et le verdict",
                 r.returncode == 1 and tete() == avant and lignes and "retour arrière" in lignes[-1]
                 and not os.path.exists(demande + ".en-cours"), f"rc={r.returncode} {lignes}")

        # Un mode illisible ne se change pas en automatique.
        mode("peut-etre")
        sommet = pousser("e.txt")
        avant = tete()
        r = passer()
        verifier("un mode illisible vaut manuel : rien ne se déploie seul, et c'est dit",
                 tete() == avant and "OBSIA_UI_MISE_A_JOUR" in r.stderr, f"rc={r.returncode} {r.stderr[-200:]}")
        mode(None)
        r = passer()
        verifier("sans réglage, le mode est auto", tete() == sommet, r.stderr[-200:])

        # 9. la CI du sommet visé.
        mode("manuel")
        sommet = pousser("ci.txt")
        avant = tete()
        deposer("dem-ci1")
        CI["etat"] = ("in_progress", None)
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-ci1" in l]
        verifier("demande et CI en cours : la demande reste, reprise au passage suivant",
                 r.returncode == 0 and tete() == avant and os.path.exists(demande)
                 and lignes and "CI en cours" in lignes[-1] and "reprise au passage suivant" in lignes[-1], str(lignes))
        r = passer(OBSIA_UI_CI_ATTENTE_MAX=0)
        lignes = [l for l in trace_lue().splitlines() if "dem-ci1" in l]
        verifier("demande et CI sans verdict : refusée, consignée avec l'identifiant, rien ne reste",
                 r.returncode == 1 and tete() == avant and lignes and "CI sans verdict" in lignes[-1]
                 and not os.path.exists(demande) and not os.path.exists(demande + ".en-cours"), str(lignes))
        deposer("dem-ci1")
        CI["etat"] = ("completed", "failure")
        r = passer()
        lignes = [l for l in trace_lue().splitlines() if "dem-ci1" in l]
        verifier("demande et CI rouge : refusée, consignée avec l'identifiant, rien ne reste",
                 r.returncode == 1 and tete() == avant and lignes and "CI rouge" in lignes[-1]
                 and not os.path.exists(demande) and not os.path.exists(demande + ".en-cours"), str(lignes))
        r = passer("forcer")
        verifier("forcer, en manuel et sans demande : déploie", r.returncode == 0 and tete() == sommet,
                 f"rc={r.returncode} {r.stderr[-200:]}")
        CI["etat"] = ("completed", "success")
        mode(None)

        # 10. installer-timer : les mêmes chemins pour les deux unités.
        r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                           env={**os.environ, **env, "OBSIA_UI_DEPLOIEMENT": "obsia-ui-essai-u3-deploiement"},
                           capture_output=True, text=True, timeout=120)
        service = os.path.join(xdg, "systemd", "user", "obsia-ui-essai-u3-deploiement.service")
        contenu = open(service, encoding="utf-8").read() if os.path.exists(service) else ""
        verifier("installer-timer porte le nom d'unité réglé (jamais le vrai déployeur en épreuve)",
                 r.returncode == 0 and os.path.exists(service), f"rc={r.returncode} {r.stderr[-300:]}")
        verifier("… y reprend OBSIA_UI_ENV lu dans l'environnement de l'unité de l'interface",
                 'Environment="OBSIA_UI_ENV=/srv/un coffre/obsia-ui.env"' in contenu, contenu)
        verifier("… et y pose OBSIA_UI_DATA=$DEPOT/data et OBSIA_UI_TRACE",
                 f'Environment="OBSIA_UI_DATA={clone}/data"' in contenu and f'Environment="OBSIA_UI_TRACE={trace}"' in contenu,
                 contenu)
        with open(os.path.join(marqueurs, "systemctl.log"), encoding="utf-8") as f:
            verifier("… lu par systemctl --user show -p Environment de l'unité de l'interface",
                     "--user show -p Environment --value obsia-ui-essai-u3.service" in f.read())
        # --- Relecture de #301 -------------------------------------------
        # B. Un report (un tour en cours) remet la demande en place.
        mode("manuel")
        sommet = pousser("f.txt")
        avant = tete()
        deposer("dem-008")
        PAGE["occupe"] = True
        try:
            r = passer()
        finally:
            PAGE["occupe"] = False
        lignes = [l for l in trace_lue().splitlines() if "dem-008" in l]
        verifier("un report remet la demande en place, la trace dit « reprise au passage suivant »",
                 r.returncode == 0 and tete() == avant and os.path.exists(demande) and not os.path.exists(demande + ".en-cours")
                 and lignes and "reprise au passage suivant" in lignes[-1], f"{lignes} demande={os.path.exists(demande)}")
        r = passer()
        verifier("… et le passage suivant la sert, en manuel", tete() == sommet
                 and any("dem-008" in l and "déployé" in l for l in trace_lue().splitlines()), r.stderr[-200:])

        # D. Un fichier de réglages qui ne se résout pas : le repli en auto se consigne.
        mode(None)
        xdg_env = os.path.join(xdg, "obsia-ui")
        os.makedirs(xdg_env, exist_ok=True)
        ecrire(os.path.join(xdg_env, ".env"), "OBSIA_UI_MISE_A_JOUR=manuel\n")
        ecrire(os.path.join(clone, ".env"), "OBSIA_UI_MISE_A_JOUR=manuel\n")
        avant_trace = trace_lue()
        r = passer(OBSIA_UI_ENV=None, OBSIA_UI_URL_TEST=f"http://127.0.0.1:{port}")
        nouvelles = trace_lue()[len(avant_trace):]
        verifier("deux fichiers de réglages : le repli du mode en auto est consigné dans la trace",
                 "mode" in nouvelles and "auto" in nouvelles, repr(nouvelles) + r.stderr[-200:])
        os.remove(os.path.join(xdg_env, ".env"))
        os.remove(os.path.join(clone, ".env"))

        # A. installer-timer sans python3 : jamais une sortie muette.
        sans_python = os.path.join(travail, "bin-sans-python")
        os.makedirs(sans_python)
        for dossier in ("/usr/bin", "/bin"):
            for nom in os.listdir(dossier):
                cible = os.path.join(sans_python, nom)
                # lexists, pas exists : un lien cassé de /usr/bin (le runner de
                # la CI en a) existe sans être suivable, et le symlinker
                # soulèverait FileExistsError. Ubuntu, elle, lie /bin à
                # /usr/bin : le second passage passe par le même dossier.
                if not nom.startswith("python") and not os.path.lexists(cible):
                    os.symlink(os.path.join(dossier, nom), cible)
        venv_vide = os.path.join(travail, "venv-vide")
        os.makedirs(os.path.join(venv_vide, "bin"))
        r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                           env={**os.environ, **env, "OBSIA_UI_DEPLOIEMENT": "obsia-ui-essai-u3-sans-python",
                                "OBSIA_UI_VENV": venv_vide, "PATH": shims + os.pathsep + sans_python},
                           capture_output=True, text=True, timeout=120)
        verifier("installer-timer sans python (ni venv, ni python3) refuse bruyamment",
                 r.returncode != 0 and "python" in r.stderr, f"rc={r.returncode} stderr={r.stderr[-300:]!r}")
        os.symlink(shutil.which("python3"), os.path.join(venv_vide, "bin", "python"))
        r = subprocess.run(["bash", DEPLOYER, "installer-timer"],
                           env={**os.environ, **env, "OBSIA_UI_DEPLOIEMENT": "obsia-ui-essai-u3-venv",
                                "OBSIA_UI_VENV": venv_vide, "PATH": shims + os.pathsep + sans_python},
                           capture_output=True, text=True, timeout=120)
        service_venv = os.path.join(xdg, "systemd", "user", "obsia-ui-essai-u3-venv.service")
        contenu = open(service_venv, encoding="utf-8").read() if os.path.exists(service_venv) else ""
        verifier("… et, sans python3 dans le PATH, se sert du python du venv",
                 r.returncode == 0 and 'Environment="OBSIA_UI_ENV=/srv/un coffre/obsia-ui.env"' in contenu,
                 f"rc={r.returncode} {r.stderr[-200:]}")
    finally:
        page.shutdown()
        shutil.rmtree(travail, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Déployeur, mode et demande : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
