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
        f"#!/usr/bin/env bash\necho \"$*\" >> {racine}/systemctl.log\n"
        f"echo 'ControlGroup={rendu}'\necho 'ExecStart={{ path={sans_clone}/lancer-obsia-ui.sh ; }}'\n", True)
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
                 "--user show -p ControlGroup -p WorkingDirectory -p ExecStart obsia-ui.service" in f.read())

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
                          "raisons": ["cgroup-illisible", "lanceur-introuvable"], "echec": None}, str(l.etat()))

    vu = os.path.join(racine, "env-systemctl.txt")
    espion = ecrire(os.path.join(racine, "systemctl-espion"), f"#!/usr/bin/env bash\nenv > {vu}\necho 'ControlGroup={CGROUP_UNITE}'\n", True)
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
        # Le refus « sans jeton » ne va qu'à la sortie d'erreur (relecture de #299, A1).
        verifier("chaque clic authentifié est consigné au fichier : cinq refus, un accord",
                 [l["issue"] for l in lignes] == ["refusé"] * 5 + ["accepté"], str(lignes))
        verifier("les raisons des refus sont nommées",
                 [l["raison"] for l in lignes[:5]] == ["méthode GET", "jeton dans l'URL", "jeton dans l'URL",
                                                       "sans confirmation", "sans confirmation"], str(lignes))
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
                                      "raisons": ["pas-une-unite-utilisateur", "lanceur-introuvable"],
                                      "echec": None}, str(c))
        st, c = requete("POST", "/mise-a-jour/redemarrage", ok)
        verifier("sans voie, le geste est refusé (409) avec les raisons",
                 st == 409 and c.get("code") == "sans-lanceur" and c.get("raisons"), (st, c))
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)


def faux_systemctl_complet(racine, nom, cgroup, repertoire, chemin_exec):
    """Un faux systemctl qui rend, comme le vrai, `Clé=valeur` par ligne —
    et le seul cgroup avec `--value` (ce que lisait le code d'avant)."""
    return ecrire(os.path.join(racine, nom), f"""#!/usr/bin/env bash
case "$*" in
  *--value*) echo '{cgroup}' ;;
  *) echo 'ExecStart={{ path={chemin_exec} ; argv[]={chemin_exec} service ; ignore_errors=no }}'
     echo 'ControlGroup={cgroup}'
     echo 'WorkingDirectory={repertoire}' ;;
esac
""", True)


def tests_unite_etrangere(racine):
    """Relecture de #299 (B) : l'unité où je vis n'est pas forcément celle qui
    sert OBSIA-UI. Elle n'est retenue que si elle porte le clone."""
    base = os.path.join(racine, "etrangere")
    os.makedirs(base)
    clone = os.path.join(base, "clone")
    os.makedirs(clone)
    ecrire(os.path.join(clone, "lancer-obsia-ui.sh"), "#!/usr/bin/env bash\n", True)
    aionui = f"/user.slice/user-{UID}.slice/user@{UID}.service/app.slice/aionui-web.service"
    proc = ecrire(os.path.join(base, "cgroup"), f"0::{aionui}\n")
    sc = faux_systemctl_complet(base, "systemctl-aionui", aionui, "/home/x/.local/opt/aionui-web",
                                "/home/x/.local/bin/aionui-web-avec-jeton.sh")
    l = redemarrage.detecter(proc, sc, clone, UID)
    verifier("aionui-web.service (cgroup égal, répertoire et ExecStart étrangers) est refusée",
             l.voie is None and l.raisons == ["unite-etrangere"], str(l))
    verifier("… sans repli sur le lanceur, pourtant présent", l.commande == [], str(l.commande))

    proc = ecrire(os.path.join(base, "cgroup"), f"0::{CGROUP_UNITE}\n")
    sc = faux_systemctl_complet(base, "systemctl-repertoire", CGROUP_UNITE, clone, "/usr/bin/python3")
    l = redemarrage.detecter(proc, sc, clone, UID)
    # Contre-relecture de 68b5f45 : un hôte étranger peut travailler dans le dépôt.
    verifier("le WorkingDirectory du clone ne prouve rien à lui seul : unité étrangère",
             l.voie is None and l.raisons == ["unite-etrangere"], str(l))
    sc = faux_systemctl_complet(base, "systemctl-exec", CGROUP_UNITE, "/ailleurs",
                                os.path.join(clone, "lancer-obsia-ui.sh"))
    l = redemarrage.detecter(proc, sc, clone, UID)
    verifier("une unité dont l'ExecStart est <clone>/lancer-obsia-ui.sh est retenue", l.voie == "unite", str(l))

    sc = faux_systemctl_complet(base, "systemctl-unit", CGROUP_UNITE, clone, "/usr/bin/python3")
    os.environ["OBSIA_UI_UNIT"] = "autre-nom"
    try:
        l = redemarrage.detecter(proc, sc, clone, UID)
    finally:
        os.environ.pop("OBSIA_UI_UNIT", None)
    verifier("OBSIA_UI_UNIT déclaré et différent : unité étrangère", l.voie is None and l.raisons == ["unite-etrangere"], str(l))
    os.environ["OBSIA_UI_UNIT"] = "obsia-ui"
    try:
        l = redemarrage.detecter(proc, sc, clone, UID)
    finally:
        os.environ.pop("OBSIA_UI_UNIT", None)
    verifier("OBSIA_UI_UNIT égal (avec ou sans .service) : retenue", l.voie == "unite", str(l))
    sc = faux_systemctl_complet(base, "systemctl-nom-seul", CGROUP_UNITE, "/ailleurs", "/usr/bin/python3")
    os.environ["OBSIA_UI_UNIT"] = "obsia-ui.service"
    try:
        l = redemarrage.detecter(proc, sc, clone, UID)
    finally:
        os.environ.pop("OBSIA_UI_UNIT", None)
    verifier("OBSIA_UI_UNIT égal est une preuve, même hors du clone", l.voie == "unite", str(l))
    # 2. L'environnement se passe en paramètre.
    try:
        prouve = redemarrage.unite_porte_le_clone({"ExecStart": "{ path=/x ; }"}, "obsia-ui.service", clone,
                                                  {"OBSIA_UI_UNIT": "obsia-ui"})
    except TypeError as exc:
        prouve = repr(exc)
    verifier("unite_porte_le_clone lit l'environnement qu'on lui passe", prouve is True, str(prouve))


def tests_lanceur_relecture(racine):
    """Relecture de #299 (A2, A3) : le lanceur ne reçoit qu'une liste blanche,
    et son échec se consigne et se dit."""
    base = os.path.join(racine, "lanceur")
    os.makedirs(base)
    vu = os.path.join(base, "env.txt")
    espion = ecrire(os.path.join(base, "lancer-obsia-ui.sh"), f"#!/usr/bin/env bash\nenv > {vu}\n", True)
    os.environ.update({"UN_SECRET_SOPS": "valeur-secrete", "OBSIA_UI_ENV": "/x/.env", "OBSIA_UI_TOKEN": "jeton-x"})
    try:
        l = redemarrage.Lanceur("lanceur", [espion])
        redemarrage.lancer(l, base)
        for _ in range(50):
            if os.path.exists(vu) and os.path.getsize(vu):
                break
            time.sleep(0.1)
    finally:
        for c in ("UN_SECRET_SOPS", "OBSIA_UI_ENV", "OBSIA_UI_TOKEN"):
            os.environ.pop(c, None)
    with open(vu, encoding="utf-8") as f:
        env = f.read()
    verifier("le lanceur ne reçoit ni secret ni jeton (liste blanche)",
             "valeur-secrete" not in env and "jeton-x" not in env, env[:200])
    verifier("… mais garde PATH et ses réglages OBSIA_UI_*", "\nPATH=" in "\n" + env and "OBSIA_UI_ENV=/x/.env" in env)

    casse = ecrire(os.path.join(base, "lanceur-casse"), "#!/usr/bin/env bash\necho 'le port est pris' >&2\nexit 3\n", True)
    notes = []
    l = redemarrage.Lanceur("lanceur", [casse])
    redemarrage.lancer(l, base, noter=notes.append)
    for _ in range(50):
        if l.echec:
            break
        time.sleep(0.1)
    sortie = os.path.join(base, redemarrage.FICHIER_SORTIE)
    verifier("un lanceur en échec n'est plus muet : le code est dit, avec le chemin de sa sortie",
             l.echec and "code 3" in l.echec and sortie in l.echec, str(l.echec))
    verifier("… mais jamais le contenu de sa sortie, qui peut porter un secret",
             "le port est pris" not in (l.echec or "") and "le port est pris" not in " ".join(notes), str(l.echec))
    verifier("… consignés", notes and "code 3" in notes[0], str(notes))
    verifier("… et rendus à la page", l.etat().get("echec") == l.echec, str(l.etat()))
    verifier("la sortie du lanceur est en 0600", os.stat(sortie).st_mode & 0o777 == 0o600, oct(os.stat(sortie).st_mode))

    # 4. Le fichier de sortie qui ne s'ouvre pas : un échec dit, pas un fil mort.
    bloque = os.path.join(base, "bloque")
    os.makedirs(os.path.join(bloque, redemarrage.FICHIER_SORTIE))
    l = redemarrage.Lanceur("lanceur", [casse])
    try:
        redemarrage.lancer(l, bloque)
        leve = ""
    except Exception as exc:
        leve = repr(exc)
    verifier("une sortie impossible à ouvrir pose l'échec au lieu de lever",
             not leve and l.echec and "sortie" in l.echec, leve or str(l.echec))


def tests_journal_borne(racine):
    """Relecture de #299 (A1) : un POST anonyme n'écrit aucun fichier, et le
    journal des gestes ne grossit pas sans borne."""
    from obsia_ui.gestionnaire import mise_a_jour as gestion
    dossier = os.path.join(racine, "journal-borne")
    with contextlib.redirect_stderr(io.StringIO()):
        gestion.consigner_geste(dossier, "redemarrage", "refusé", "sans jeton", fichier=False)
    verifier("un refus non authentifié ne crée aucun fichier",
             not os.path.exists(os.path.join(dossier, gestion.FICHIER_GESTES)))
    os.makedirs(dossier, exist_ok=True)
    journal = os.path.join(dossier, gestion.FICHIER_GESTES)
    with open(journal, "w", encoding="utf-8") as f:
        f.write("x" * (gestion.TAILLE_MAX_JOURNAL + 1))
    with contextlib.redirect_stderr(io.StringIO()):
        gestion.consigner_geste(dossier, "redemarrage", "accepté", "unite")
    verifier("au-delà de la borne, le journal tourne : l'ancien en .1, le neuf repart petit",
             os.path.getsize(journal) < 1000 and os.path.exists(journal + ".1"), os.path.getsize(journal))


def tests_rotation_concurrente(racine):
    """Contre-relecture de 68b5f45 (5) : des gestes simultanés pendant une
    rotation — aucun n'est perdu, et l'archive .1 n'est pas écrasée."""
    from obsia_ui.gestionnaire import mise_a_jour as gestion
    dossier = os.path.join(racine, "rotation")
    os.makedirs(dossier)
    journal = os.path.join(dossier, gestion.FICHIER_GESTES)
    reel_replace = os.replace

    def replace_lent(a, b):  # élargit la fenêtre de course, sans rien changer d'autre
        time.sleep(0.05)
        return reel_replace(a, b)

    ancien = "A" * (gestion.TAILLE_MAX_JOURNAL + 1)
    with open(journal, "w", encoding="utf-8") as f:
        f.write(ancien)
    os.replace = replace_lent
    try:
        fils = [threading.Thread(target=gestion.consigner_geste, args=(dossier, "redemarrage", "refusé", f"n{i}"))
                for i in range(30)]
        with contextlib.redirect_stderr(io.StringIO()):
            for t in fils:
                t.start()
            for t in fils:
                t.join()
    finally:
        os.replace = reel_replace
    with open(journal + ".1", encoding="utf-8") as f:
        archive = f.read()
    with open(journal, encoding="utf-8") as f:
        lignes = [l for l in f if l.strip()]
    verifier("l'archive .1 garde l'ancien journal, intact", archive == ancien, f"{len(archive)} octets")
    verifier("aucun des 30 gestes simultanés n'est perdu", len(lignes) == 30, f"{len(lignes)} lignes")


if __name__ == "__main__":
    racine = tempfile.mkdtemp(prefix="obsia-redemarrage-")
    try:
        tests_detection(racine)
        tests_garde(racine)
        for epreuve in (tests_unite_etrangere, tests_lanceur_relecture, tests_journal_borne, tests_rotation_concurrente):
            try:
                epreuve(racine)
            except Exception as exc:  # une épreuve qui lève sur le code d'avant est un échec, pas un arrêt
                verifier(f"{epreuve.__name__} s'exécute", False, repr(exc))
    finally:
        shutil.rmtree(racine, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
