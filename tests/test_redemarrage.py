"""Tranche U2 — Redémarrer, et la garde des gestes (cadrage M3, M4).

La détection se joue sur un **faux /proc/self/cgroup** et un **faux
systemctl** (un script qui rend le `ControlGroup` qu'on lui dit) ; la garde,
sur le vrai serveur, avec un **faux lanceur** qui ne fait qu'écrire un témoin.
Jamais le vrai geste : le processus qui lance cette suite peut lui-même vivre
dans une unité utilisateur, que la vraie détection désignerait.

  1. détection : unité utilisateur reconnue (cgroup = ControlGroup) ; une
     session-N.scope, une unité système, un cgroup qui ne correspond pas,
     un systemctl absent ne la font pas retenir — et le lanceur à côté du
     clone prend le relais, sinon rien (grisé, avec les raisons) ;
  2. systemctl est résolu en chemin absolu, la commande est `restart --no-block` ;
  3. garde : GET refusé (405), jeton dans l'URL refusé, sans jeton refusé,
     sans confirmation refusé ; chaque refus et chaque accord consigné, sans
     le jeton ;
  4. accepté : 202 **avant** le geste, puis le geste, une fois ;
  5. sans voie de redémarrage : 409 avec les raisons ;
  6. le GET de la section dit si le bouton est disponible, et pourquoi pas.

Usage : python3 tests/test_redemarrage.py
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import redemarrage  # noqa: E402

ECHECS = []
UID = 1000
CGROUP_UNITE = f"/user.slice/user-{UID}.slice/user@{UID}.service/app.slice/obsia-ui.service"


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def ecrire(chemin, texte, executable=False):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    if executable:
        os.chmod(chemin, 0o755)
    return chemin


def tests_detection(racine):
    proc = lambda contenu: ecrire(os.path.join(racine, "cgroup"), contenu)  # noqa: E731
    faux_systemctl = lambda rendu: ecrire(  # noqa: E731
        os.path.join(racine, "systemctl"),
        f"#!/usr/bin/env bash\necho \"$*\" >> {racine}/systemctl.log\necho '{rendu}'\n", True)
    sans_clone = os.path.join(racine, "sans-lanceur")
    os.makedirs(sans_clone, exist_ok=True)
    avec_clone = os.path.join(racine, "avec-lanceur")
    os.makedirs(avec_clone, exist_ok=True)
    lanceur = ecrire(os.path.join(avec_clone, "lancer-obsia-ui.sh"), "#!/usr/bin/env bash\n", True)

    l = redemarrage.detecter(proc(f"0::{CGROUP_UNITE}\n"), faux_systemctl(CGROUP_UNITE), sans_clone, UID)
    verifier("une unité utilisateur dont le ControlGroup est le cgroup du processus est retenue",
             l.voie == "unite" and l.unite == "obsia-ui.service", str(l))
    verifier("la commande est systemctl absolu, --user restart --no-block <unité>",
             os.path.isabs(l.commande[0]) and l.commande[1:] == ["--user", "restart", "--no-block", "obsia-ui.service"],
             str(l.commande))
    with open(os.path.join(racine, "systemctl.log"), encoding="utf-8") as f:
        verifier("la vérification passe par systemctl --user show -p ControlGroup",
                 "--user show -p ControlGroup --value obsia-ui.service" in f.read())

    scope = f"/user.slice/user-{UID}.slice/session-3.scope"
    l = redemarrage.detecter(proc(f"0::{scope}\n"), faux_systemctl(scope), sans_clone, UID)
    verifier("une session-N.scope (un terminal) n'est pas une unité : grisé, raison dite",
             l.voie is None and l.raisons == ["pas-une-unite-utilisateur", "lanceur-introuvable"], str(l))

    systeme = "/system.slice/obsia-ui.service"
    l = redemarrage.detecter(proc(f"0::{systeme}\n"), faux_systemctl(systeme), sans_clone, UID)
    verifier("une unité système n'est pas retenue", l.voie is None and "pas-une-unite-utilisateur" in l.raisons, str(l))

    autre_uid = CGROUP_UNITE.replace(f"user@{UID}", "user@1001")
    l = redemarrage.detecter(proc(f"0::{autre_uid}\n"), faux_systemctl(autre_uid), sans_clone, UID)
    verifier("l'unité d'un autre utilisateur n'est pas retenue", l.voie is None, str(l))

    l = redemarrage.detecter(proc(f"0::{CGROUP_UNITE}\n"),
                             faux_systemctl(CGROUP_UNITE.replace("obsia-ui", "autre")), sans_clone, UID)
    verifier("un cgroup qui ne correspond pas au ControlGroup de l'unité : refus nommé",
             l.voie is None and "cgroup-ne-correspond-pas" in l.raisons, str(l))

    l = redemarrage.detecter(proc(f"0::{CGROUP_UNITE}\n"), os.path.join(racine, "pas-de-systemctl"), sans_clone, UID)
    verifier("systemctl absent : refus nommé", l.voie is None and "systemctl-introuvable" in l.raisons, str(l))
    l = redemarrage.detecter(proc(f"0::{CGROUP_UNITE}\n"), "", sans_clone, UID)
    verifier("systemctl hors du PATH : même refus", "systemctl-introuvable" in l.raisons, str(l))

    l = redemarrage.detecter(proc(f"0::{scope}\n"), faux_systemctl(scope), avec_clone, UID)
    verifier("hors unité, le lanceur à côté du clone prend le relais, la raison gardée",
             l.voie == "lanceur" and l.commande == [lanceur] and l.raisons == ["pas-une-unite-utilisateur"], str(l))

    l = redemarrage.detecter(os.path.join(racine, "pas-de-proc"), faux_systemctl(CGROUP_UNITE), sans_clone, UID)
    verifier("un /proc illisible se dit", l.raisons == ["cgroup-illisible", "lanceur-introuvable"], str(l))
    verifier("l'état rendu à la page dit disponible ou non, et pourquoi",
             l.etat() == {"disponible": False, "voie": None, "unite": None,
                          "raisons": ["cgroup-illisible", "lanceur-introuvable"]}, str(l.etat()))

    vu = os.path.join(racine, "env-systemctl.txt")
    espion = ecrire(os.path.join(racine, "systemctl-espion"), f"#!/usr/bin/env bash\nenv > {vu}\necho '{CGROUP_UNITE}'\n", True)
    os.environ["OBSIA_UI_TOKEN"] = "secret-u2"
    try:
        redemarrage.detecter(proc(f"0::{CGROUP_UNITE}\n"), espion, sans_clone, UID)
    finally:
        os.environ.pop("OBSIA_UI_TOKEN", None)
    with open(vu, encoding="utf-8") as f:
        verifier("systemctl ne reçoit pas le jeton de l'interface", "secret-u2" not in f.read())


def tests_garde(racine):
    coffre = os.path.join(racine, "coffre")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
           "---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
    donnees = os.path.join(racine, "donnees")
    os.environ.update({"OBSIA_UI_TOKEN": "jeton-u2", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "OBSIA_UI_TERMINAL": ""})
    from obsia_ui import config, server
    from obsia_ui.gestionnaire import mise_a_jour as gestion
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    # Jamais la vraie voie : un faux lanceur qui laisse un témoin daté.
    temoin = os.path.join(racine, "temoin")
    faux = ecrire(os.path.join(racine, "faux-restart"), f"#!/usr/bin/env bash\ndate +%s.%N >> {temoin}\n", True)
    srv.dependances.redemarrage = redemarrage.Lanceur("unite", [faux], "essai.service", [])
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def requete(methode, chemin, corps=None, entete=True):
        donnees_corps = json.dumps(corps).encode() if corps is not None else None
        req = urllib.request.Request(base + chemin, data=donnees_corps, method=methode,
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": "Bearer jeton-u2"} if entete else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def journal():
        try:
            with open(os.path.join(donnees, gestion.FICHIER_GESTES), encoding="utf-8") as f:
                return [json.loads(l) for l in f]
        except FileNotFoundError:
            return []

    ok = {"confirmation": "redemarrer"}
    try:
        st, _ = requete("GET", "/mise-a-jour/redemarrage")
        verifier("un GET du geste est refusé (405)", st == 405, st)
        st, c = requete("POST", "/mise-a-jour/redemarrage?token=jeton-u2", ok, entete=False)
        verifier("le jeton dans l'URL est refusé, même juste", st == 400 and c.get("code") == "jeton-dans-url", (st, c))
        st, c = requete("POST", "/mise-a-jour/redemarrage?token=jeton-u2", ok)
        verifier("… même accompagné du bon en-tête", st == 400 and c.get("code") == "jeton-dans-url", (st, c))
        st, _ = requete("POST", "/mise-a-jour/redemarrage", ok, entete=False)
        verifier("sans jeton : refusé (401)", st == 401, st)
        st, c = requete("POST", "/mise-a-jour/redemarrage", {})
        verifier("sans confirmation : refusé", st == 400 and c.get("code") == "confirmation", (st, c))
        st, c = requete("POST", "/mise-a-jour/redemarrage", {"confirmation": "oui"})
        verifier("une confirmation qui n'est pas le mot du geste : refusé", st == 400, (st, c))
        time.sleep(gestion.DELAI_AVANT_GESTE + 0.5)
        verifier("aucun refus n'a lancé le geste", not os.path.exists(temoin))

        avant = time.time()
        st, c = requete("POST", "/mise-a-jour/redemarrage", ok)
        repondu = time.time()
        verifier("accepté : 202, la voie dite", st == 202 and c == {"redemarrage": "en-cours", "voie": "unite",
                                                                   "unite": "essai.service"}, (st, c))
        verifier("la réponse est partie avant le geste", not os.path.exists(temoin))
        time.sleep(gestion.DELAI_AVANT_GESTE + 1.0)
        with open(temoin, encoding="utf-8") as f:
            lances = [float(x) for x in f.read().split()]
        verifier("puis le geste est lancé, une fois, après la réponse",
                 len(lances) == 1 and lances[0] >= repondu > avant, str(lances))

        lignes = journal()
        verifier("chaque clic est consigné : six refus, un accord",
                 [l["issue"] for l in lignes] == ["refusé"] * 6 + ["accepté"], str(lignes))
        verifier("les raisons des refus sont nommées",
                 [l["raison"] for l in lignes[:6]] == ["méthode GET", "jeton dans l'URL", "jeton dans l'URL",
                                                       "sans jeton", "sans confirmation",
                                                       "sans confirmation"], str(lignes))
        with open(os.path.join(donnees, gestion.FICHIER_GESTES), encoding="utf-8") as f:
            verifier("le journal ne porte jamais le jeton", "jeton-u2" not in f.read())

        st, c = requete("GET", "/mise-a-jour")
        verifier("le GET de la section dit que le bouton est disponible, et par quelle voie",
                 st == 200 and c.get("redemarrage", {}).get("disponible") is True
                 and c["redemarrage"]["voie"] == "unite", str(c.get("redemarrage")))

        srv.dependances.redemarrage = redemarrage.Lanceur(None, [], None, ["pas-une-unite-utilisateur",
                                                                          "lanceur-introuvable"])
        st, c = requete("GET", "/mise-a-jour")
        verifier("sans voie, le GET le dit, avec les raisons",
                 c["redemarrage"] == {"disponible": False, "voie": None, "unite": None,
                                      "raisons": ["pas-une-unite-utilisateur", "lanceur-introuvable"]}, str(c))
        st, c = requete("POST", "/mise-a-jour/redemarrage", ok)
        verifier("sans voie, le geste est refusé (409) avec les raisons",
                 st == 409 and c.get("code") == "sans-lanceur" and c.get("raisons"), (st, c))
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)


if __name__ == "__main__":
    racine = tempfile.mkdtemp(prefix="obsia-redemarrage-")
    try:
        tests_detection(racine)
        tests_garde(racine)
    finally:
        shutil.rmtree(racine, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
