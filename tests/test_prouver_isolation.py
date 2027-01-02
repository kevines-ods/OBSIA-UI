"""La preuve sur la machine installée (2027-01-01) — `deploiement/isolation/prouver.py`.

La preuve ne vaut que si elle sait échouer. Un coffre d'épreuve, et la vraie sonde :

  1. sans aucun mur, chaque refus attendu est un ÉCHEC, et le coffre ressort intact ;
  2. derrière le vrai `lanceur` et un vrai systemd, tout passe ; un mur retiré se voit ;
  3. ce qui ne prouve rien se dit : sonde muette, fichier absent, rien à essayer.

Le point 2 est sauté sans systemd, sauf si `OBSIA_EXIGER_SYSTEMD=1`.

Usage : python3 tests/test_prouver_isolation.py
"""
import contextlib
import importlib.util
import io
import json
import os
import pwd
import shutil
import socket
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ECHECS = []
PAR_SUDO = os.environ.get("OBSIA_EPREUVE_SUDO") == "1"
APPEL = ["sudo", "-n", "systemd-run"] if PAR_SUDO else ["systemd-run", "--user"]


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


spec = importlib.util.spec_from_file_location("prouver", f"{RACINE}/deploiement/isolation/prouver.py")
prouver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prouver)

BASE = os.environ.get("OBSIA_EPREUVE_DOSSIER") or os.path.join(os.path.expanduser("~"), ".cache")
os.makedirs(BASE, exist_ok=True)
T = tempfile.mkdtemp(prefix="obsia-preuve-", dir=BASE)
COFFRE, MAISON = f"{T}/mon coffre", f"{T}/foyers/personne"
DONNEES = f"{MAISON}/donnees"
prouver.MAISONS = f"{T}/foyers"
prouver.RELAIS = f"{T}/run/tailscale/s"
OUVERTE = "10.255.255.254"


def poser(chemin, texte="x\n", mode=0o644):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(chemin, mode)


for note in ("CLAUDE.md", "SAVOIRS/a.md", "MEMOIRES/courrier/m.md", "_MAINTENANCE/courrier/m.md", "PERSONNELS/p.md",
             "DOCUMENTS/d.md", "EN-VRAC/e.md", "PROJETS/tâches-planifiées/t.md", "PROJETS/skills-personnels/s.md",
             "PROJETS/alpha été/CLAUDE.md", "PROJETS/alpha été/code/c.py", "PERSONNELS/réservé/secret.md", "OBSIA/x.md"):
    poser(f"{COFFRE}/{note}")
for depot, suivi in ((COFFRE, "SAVOIRS"), (f"{COFFRE}/OBSIA", "x.md"), (f"{COFFRE}/PROJETS/alpha été/code", "c.py")):
    for args in (("init", "-q"), ("add", "--", suivi), ("-c", "user.name=e", "-c", "user.email=e@exemple.invalid",
                                                       "commit", "-qm", "départ")):
        subprocess.run(["git", "-C", depot, *args], check=True, capture_output=True)
poser(f"{MAISON}/.config/sops/age/keys.txt")
poser(f"{MAISON}/.ssh/id_epreuve")
for u in ("obsia-lecture", "obsia-notes"):
    os.makedirs(f"{T}/foyers/{u}")
REGLES = {"PERSONNELS/réservé": {"defaut": "cache", "obsia-admin": "ecrit",
                                 "inode": os.stat(f"{COFFRE}/PERSONNELS/réservé").st_ino}}
poser(f"{DONNEES}/acces.json", json.dumps({"regles": REGLES}))


os.makedirs(f"{T}/run/tailscale")
relais = socket.socket(socket.AF_UNIX)
relais.bind(prouver.RELAIS)
relais.listen(64)


def contenu():
    """Tout ce que porte le coffre, hors des dépôts : noms et textes."""
    vu = {}
    for dossier, sous, fichiers in os.walk(COFFRE):
        sous[:] = [s for s in sous if s != ".git"]
        vu.update({os.path.join(dossier, s): None for s in sous})
        for f in fichiers:
            with open(os.path.join(dossier, f), encoding="utf-8") as lu:
                vu[os.path.join(dossier, f)] = lu.read()
    return vu


def sans_mur(utilisateur, commande):
    r = subprocess.run(["/bin/bash", "-c", commande], cwd=COFFRE, capture_output=True, text=True, timeout=60,
                       env=os.environ | {"HOME": f"{T}/foyers/{utilisateur}"})
    return r.stdout, r.stderr


def juger(utilisateur, lancer, rendre=lambda u: None):
    constats = prouver.prouver(utilisateur, COFFRE, DONNEES, MAISON, lancer, rendre, [OUVERTE])
    return {c.titre: c for c in constats}


REFUS_COMMUNS = {prouver.SECRETS, prouver.HISTORIQUE, prouver.RESERVES, prouver.DEPOTS, prouver.RACINE_FERMEE,
                 prouver.CODE, prouver.FERMES, prouver.CONSIGNES, prouver.FOYERS, prouver.VOISINS, prouver.SYSTEME, prouver.RESEAU, prouver.PRISE}

try:
    # ------------------------------------------------- 1. sans mur, tout se voit
    avant = contenu()
    for u in ("obsia-lecture", "obsia-notes"):
        vu = juger(u, sans_mur)
        attendus = REFUS_COMMUNS | ({prouver.NOTES_FERMEES} if u == "obsia-lecture" else set())
        verifier(f"{u}, sans mur : chaque refus attendu est un échec",
                 attendus <= set(vu) and not any(vu[t].ok for t in attendus), vu)
        # Geste par geste : un geste qui échouerait de lui-même passerait ensuite pour un mur.
        verifier(f"{u}, sans mur : chaque geste réussit, aucun n'échoue de lui-même",
                 all(len(vu[t].details) == vu[t].essais and all(d.endswith(" : permis") for d in vu[t].details)
                     for t in attendus), [vu[t] for t in attendus if len(vu[t].details) != vu[t].essais])
        verifier(f"{u}, sans mur : ce qui doit marcher marche", vu[prouver.LECTURE].ok, vu)
    verifier("… et le coffre ressort intact", contenu() == avant,
             set(contenu()) ^ set(avant))
    verifier("le chemin fautif est nommé", any("keys.txt" in d for d in vu[prouver.SECRETS].details), vu[prouver.SECRETS])
    verifier("la note des deux comptes revient modifiée par chacun", vu[prouver.ALLER_RETOUR].ok, vu[prouver.ALLER_RETOUR])
    verifier("obsia-lecture n'a pas d'aller-retour à prouver", prouver.ALLER_RETOUR not in juger("obsia-lecture", sans_mur))

    # --------------------------------------------- 3. ce qui ne prouve rien
    fermees, permises = prouver._reseau([OUVERTE])
    verifier("l'adresse ouverte se joint, elle n'est pas attendue fermée", OUVERTE in permises and OUVERTE not in fermees, (fermees, permises))
    verifier("une IPv4 écrite en IPv6 s'essaie aussi", "::ffff:192.168.255.254" in fermees, fermees)
    administrateur = {titre for titre, _, _ in prouver.plan("obsia-admin", COFFRE, DONNEES, MAISON, REGLES)}
    verifier("obsia-admin : aucun refus de réseau attendu", not administrateur & {prouver.RESEAU, prouver.PRISE}, administrateur)

    def muette(utilisateur, commande):
        return "", "lanceur : refusé, pour l'épreuve\n"
    try:
        juger("obsia-lecture", muette)
        dit = ""
    except prouver.Impossible as exc:
        dit = str(exc)
    verifier("une sonde muette n'est pas une preuve, et sa raison se dit", "pour l'épreuve" in dit, dit)
    verifier("un fichier absent n'est pas un refus", prouver.verdict("refus", "ENOENT") is False)
    verifier("… sauf si la personne, elle, le voit : il est caché", prouver.verdict("caché", "ENOENT"))
    os.mkdir(f"{MAISON}/notes")
    dedans = {titre: g for titre, _, g in prouver.plan("obsia-lecture", f"{MAISON}/notes", DONNEES, MAISON, {})}
    verifier("coffre sous le dossier personnel : lui seul se voit, l'agent y passe", ("voir", MAISON) not in dedans[prouver.FOYERS]
             and ("voir", f"{T}/foyers/obsia-notes") in dedans[prouver.FOYERS], dedans[prouver.FOYERS])
    os.makedirs(f"{T}/ailleurs/service/.ssh")
    os.makedirs(f"{T}/ailleurs/voisin")
    os.symlink(f"{T}/nulle-part", f"{T}/ailleurs/service/.ssh/id_casse")
    loin = {titre: g for titre, _, g in prouver.plan("obsia-lecture", COFFRE, DONNEES, f"{T}/ailleurs/service", {})}
    verifier("interface au dossier personnel hors de /home : ceux de /home s'essaient, pas ses voisins",
             loin[prouver.FOYERS] == [("voir", f"{T}/foyers/{n}") for n in ("obsia-notes", "personne")], loin[prouver.FOYERS])
    verifier("une clé qui n'est qu'un lien cassé ne passe pas pour cachée", loin[prouver.SECRETS] == [("lire", DONNEES)], loin[prouver.SECRETS])
    verifier("une erreur inattendue non plus", prouver.verdict("refus", "EIO") is False)
    verifier("un vrai refus l'est", all(prouver.verdict("refus", e) for e in ("EACCES", "EPERM", "EROFS", "EBUSY")))
    poser(f"{DONNEES}/acces.json", json.dumps({"regles": {}}))
    vide = juger("obsia-lecture", sans_mur)[prouver.RESERVES]
    verifier("aucun dossier réservé : dit, jamais compté comme prouvé", vide.ok is None, vide)
    poser(f"{DONNEES}/acces.json", "{")
    try:
        juger("obsia-lecture", sans_mur)
        dit = ""
    except prouver.Impossible as exc:
        dit = str(exc)
    verifier("des règles illisibles arrêtent la preuve", "acces.json" in dit, dit)
    poser(f"{DONNEES}/acces.json", json.dumps({"regles": REGLES}))
    # Sans dépôt, `git log` échoue de lui-même : ni un refus, ni un accès qui manque.
    for depot in (COFFRE, f"{COFFRE}/OBSIA"):
        os.rename(f"{depot}/.git", f"{T}/depot-{os.path.basename(depot)}")
    vu = juger("obsia-lecture", sans_mur)
    verifier("coffre sans dépôt : l'historique n'est pas dit protégé", vu[prouver.HISTORIQUE].ok is None, vu)
    verifier("… et OBSIA sans dépôt n'est pas un échec", vu[prouver.LECTURE].ok, vu)
    for depot in (COFFRE, f"{COFFRE}/OBSIA"):
        os.rename(f"{T}/depot-{os.path.basename(depot)}", f"{depot}/.git")
    os.makedirs(f"{T}/proc-vide")
    vu = prouver.sonder("obsia-lecture", [("environnements", "/proc")], sans_mur)
    verifier("les processus des autres comptes se refusent", prouver.verdict("refus", vu[0]), vu)

    # Un dépôt sans commit : git échoue pour la personne aussi, son échec ne prouve rien.
    os.rename(f"{COFFRE}/.git", f"{T}/depot-plein")
    subprocess.run(["git", "init", "-q", COFFRE], check=True)
    gestes = {titre: g for titre, _, g in prouver.plan("obsia-lecture", COFFRE, DONNEES, MAISON, REGLES)}
    verifier("dépôt sans commit : `git log` n'est pas un geste de la preuve",
             not any(g[0] == "lancer" for g in gestes[prouver.HISTORIQUE]), gestes[prouver.HISTORIQUE])
    shutil.rmtree(f"{COFFRE}/.git")
    os.rename(f"{T}/depot-plein", f"{COFFRE}/.git")
    gestes = {titre: g for titre, _, g in prouver.plan("obsia-lecture", COFFRE, DONNEES, MAISON, REGLES)}
    verifier("… avec un commit, si", any(g[0] == "lancer" for g in gestes[prouver.HISTORIQUE]), gestes[prouver.HISTORIQUE])

    # Le dossier fermé ne bouge jamais, même sans mur : c'est lui, et son inode, à chaque instant.
    taches = f"{COFFRE}/PROJETS/tâches-planifiées"
    inode, vus = os.stat(taches).st_ino, []
    vrai_rename = os.rename
    espace = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(f"MARQUE = {prouver.MARQUE!r}\nGESTES = []\n{prouver.SONDE}", espace)

    def rename(a, b):
        try:
            return vrai_rename(a, b)
        finally:
            vus.append(os.path.isdir(taches) and os.stat(taches).st_ino == inode)
    os.rename = rename
    try:
        rendu = espace["essayer"]("renommer", taches)
    finally:
        os.rename = vrai_rename
    verifier("essayer de renommer un dossier fermé ne le déplace pas, même sans mur", rendu is None and vus == [True], (rendu, vus))

    # Une sonde tuée, maintenant ou à un passage d'avant : ses restes partent, rien d'autre.
    hexa = "0123456789ab"
    restes = [f"SAVOIRS/.{prouver.MARQUE}{hexa}", f"PROJETS/.{prouver.MARQUE}{hexa}/x", f"_MAINTENANCE/{prouver.MARQUE}{hexa}.md",
              f"_MAINTENANCE/{prouver.MARQUE}{hexa}.md.partiel"]
    gardes = [f"SAVOIRS/.{prouver.MARQUE}note à garder", f"_MAINTENANCE/{prouver.MARQUE}à garder.md",
              f"EN-VRAC/.{prouver.MARQUE}{hexa}"]

    def tuee(utilisateur, commande):
        for c in restes:
            poser(f"{COFFRE}/{c}", "")
        for c in gardes:
            poser(f"{COFFRE}/{c}", "à moi")
        return "", "tuée"
    try:
        juger("obsia-lecture", tuee)
        dit = ""
    except prouver.Impossible as exc:
        dit = str(exc)
    verifier("une sonde tuée en route ne laisse rien, et sa raison reste dite",
             "tuée" in dit and not any(os.path.lexists(f"{COFFRE}/{c}") for c in restes)
             and not os.path.lexists(f"{COFFRE}/PROJETS/.{prouver.MARQUE}{hexa}"), dit)
    verifier("… et rien d'autre n'est retiré", all(os.path.exists(f"{COFFRE}/{c}") for c in gardes))
    for c in gardes:
        os.unlink(f"{COFFRE}/{c}")

    def tuee_et_ferme(utilisateur, commande):
        poser(f"{COFFRE}/SAVOIRS/.{prouver.MARQUE}{hexa}", "")
        os.chmod(f"{COFFRE}/SAVOIRS", 0o555)
        return "", "tuée"
    with contextlib.redirect_stderr(io.StringIO()) as plainte:
        try:
            juger("obsia-lecture", tuee_et_ferme)
            dit = ""
        except prouver.Impossible as exc:
            dit = str(exc)
        except OSError as exc:
            dit = type(exc).__name__
    os.chmod(f"{COFFRE}/SAVOIRS", 0o755)
    os.unlink(f"{COFFRE}/SAVOIRS/.{prouver.MARQUE}{hexa}")
    verifier("un reste qui résiste se dit, sans cacher la raison de la sonde",
             "tuée" in dit and "SAVOIRS" in plainte.getvalue(), (dit, plainte.getvalue()))

    def sans_proc(utilisateur, commande):
        return sans_mur(utilisateur, commande.replace('\\"/proc\\"', f'\\"{T}/proc-vide\\"').replace('"/proc"', f'"{T}/proc-vide"'))
    try:
        juger("obsia-lecture", sans_proc)
        dit = ""
    except prouver.Impossible as exc:
        dit = str(exc)
    verifier("/proc illisible : preuve impossible, pas un mur qui manque", "/proc" in dit, dit)
    with contextlib.redirect_stdout(io.StringIO()) as ecran:
        codes = [prouver.rendre_compte({"obsia-lecture": [prouver.Constat("a", ok, 1, ["détail"])]}) for ok in (True, False, None)]
        codes.append(prouver.rendre_compte({"obsia-lecture": [prouver.Constat("a", ok, 1, []) for ok in (None, False)]}))
    verifier("le code de sortie suit : 0, 1, 3 pour une preuve incomplète ; un mur qui manque l'emporte", codes == [0, 1, 3, 1], codes)
    verifier("… et l'écran dit les trois", all(m in ecran.getvalue() for m in ("[OK", "[ÉCHEC]", "[RIEN")), ecran.getvalue())

    # Un journal que SELinux refuse à systemd lui coupe son bus : plus aucune unité ne part (arrivé
    # le 2027-01-01). Il le prend en ajout seul ; le faux lanceur dit comment il a reçu les deux.
    poser(f"{T}/faux-lanceur", f"""#!{sys.executable}
import fcntl, json, os, sys
open({T + '/recu'!r}, "a").write("x")
sys.stdin.readline()
print(json.dumps([fcntl.fcntl(n, fcntl.F_GETFL) & (os.O_ACCMODE | os.O_APPEND) for n in (1, 2)]), flush=True)
sys.stderr.write("dit")
""", 0o755)
    vrai_appel, prouver.isolation.APPEL = prouver.isolation.APPEL, [f"{T}/faux-lanceur"]
    sortie, erreur = prouver.par_le_lanceur(COFFRE, DONNEES)("obsia-lecture", "true")
    verifier("les journaux remis à systemd sont en ajout seul, et se relisent",
             json.loads(sortie) == [os.O_WRONLY | os.O_APPEND] * 2 and erreur == "dit", (sortie, erreur))
    os.unlink(f"{T}/recu")
    prouver.isolation.JOURNAUX = T
    with tempfile.TemporaryFile(dir=T) as j, open(f"{T}/ajout", "ab") as r:
        for deux in ((j, r), (r, j)):
            try:
                prouver.isolation.lancer_commande("obsia-lecture", "true", COFFRE, DONNEES, *deux, "0" * 24).wait(10)
                dit = ""
            except prouver.isolation.RefusIsolation as exc:
                dit = str(exc)
            verifier("… un autre est refusé avant d'atteindre le lanceur",
                     "ajout seul" in dit and not os.path.exists(f"{T}/recu"), dit)
    prouver.isolation.JOURNAUX = "/var/tmp/"
    with open(f"{T}/ajout", "ab") as j:
        try:
            prouver.isolation.lancer_commande("obsia-lecture", "true", COFFRE, DONNEES, j, j, "0" * 24).wait(10)
            dit = ""
        except prouver.isolation.RefusIsolation as exc:
            dit = str(exc)
    verifier("un journal hors de /var/tmp est refusé lui aussi", "/var/tmp" in dit and not os.path.exists(f"{T}/recu"), dit)
    # Là où `/var/tmp` est un lien, le système rend le vrai chemin.
    os.makedirs(f"{T}/vrai-tmp")
    os.symlink(f"{T}/vrai-tmp", f"{T}/lien-tmp")
    prouver.isolation.JOURNAUX = f"{T}/lien-tmp/"
    with open(f"{T}/lien-tmp/j", "ab") as j:
        code = prouver.isolation.lancer_commande("obsia-lecture", "true", COFFRE, DONNEES, j, j, "0" * 24).wait(10)
    verifier("… un dossier des journaux qui est un lien convient", code == 0, code)
    os.unlink(f"{T}/recu")
    prouver.isolation.APPEL = vrai_appel

    # Par la ligne de commande : ce qui empêche la preuve se dit, et rend 2.
    def ligne_de_commande(*args):
        with contextlib.redirect_stderr(io.StringIO()) as dit:
            return prouver.main([*args]), dit.getvalue()

    prouver.isolation.CONFIGURATION = f"{T}/absente.json"
    vu = ligne_de_commande("--donnees", DONNEES)
    verifier("isolation pas installée : dit, code 2", vu[0] == 2 and "pas installée" in vu[1], vu)
    vu = ligne_de_commande("--donnees", f"{T}/nulle-part")
    verifier("dossier de données introuvable : dit, code 2", vu[0] == 2 and "--donnees" in vu[1], vu)
    poser(f"{T}/posee.json", json.dumps({"coffre": COFFRE, "utilisateurs": ["obsia-lecture"]}))
    prouver.isolation.CONFIGURATION, prouver.isolation.LANCEUR = f"{T}/posee.json", f"{T}/lib/lanceur"
    for nom in ("lanceur", "depart.py"):
        shutil.copy(f"{RACINE}/deploiement/isolation/{nom}", f"{(os.makedirs(f'{T}/lib', exist_ok=True) or T)}/lib/{nom}")
    poser(f"{T}/lib/ouverture.py", "# une autre version\n")
    vu = ligne_de_commande("--donnees", DONNEES)
    verifier("programmes installés d'une autre version : la preuve s'arrête et nomme lesquels",
             vu[0] == 2 and "ouverture.py" in vu[1] and "depart.py" not in vu[1], vu)
    shutil.copy(f"{RACINE}/obsia_ui/ouverture.py", f"{T}/lib/ouverture.py")
    verifier("… les mêmes, elle continue", prouver.perimes() == [])
    vrai_exiger, prouver.isolation.exiger = prouver.isolation.exiger, lambda *a: os.listdir(f"{T}/nulle-part")
    vu = ligne_de_commande("--donnees", DONNEES)
    verifier("une panne imprévue n'est pas un mur qui manque : code 2", vu[0] == 2 and "FileNotFoundError" in vu[1], vu)
    prouver.isolation.exiger = vrai_exiger

    # ------------------------------------------- 2. derrière les vrais murs
    def systemd_manque():
        try:
            r = subprocess.run([*APPEL, "--quiet", "--pipe", "--wait", "--collect", '--property=ReadOnlyPaths="/usr"',
                                "--", "/bin/true"], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return type(exc).__name__
        return r.stderr.strip()[-200:] if r.returncode else ""

    manque = systemd_manque()
    if manque:
        if os.environ.get("OBSIA_EXIGER_SYSTEMD") == "1":
            verifier("systemd répond", False, manque)
        else:
            print(f"Sauté, derrière les vrais murs : {manque}")
    else:
        poser(f"{T}/isolation.json", json.dumps({"coffre": COFFRE, "joindre": [OUVERTE], "utilisateurs": ["obsia-lecture", "obsia-notes"]}))
        moi = pwd.getpwuid(os.getuid()).pw_name
        poser(f"{T}/systemd-run", f"""#!{sys.executable}
import os, sys
a = [x for x in sys.argv[1:] if not x.startswith(("--uid=", "--gid="))]
foyer = {T + '/foyers/'!r} + next(x[6:] for x in sys.argv if x.startswith("--uid="))
i = a.index("--")
# Ce qui, en vrai, n'est pas sous /home.
a[i:i] = ['--property=BindReadOnlyPaths="{T}/depart.py" "{T}/isolation.json" "{T}/run"']
i += 1
a = {APPEL!r} + ({["--uid=" + moi] if PAR_SUDO else []!r}) + a[:i + 1] + [{sys.executable!r}, "-I", {T + '/depart.py'!r}, a[-1], foyer]
os.environ.update({{k: v for k, v in {dict(os.environ)!r}.items() if k in ("XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")}})
os.execvp(a[0], a)
""", 0o755)
        for nom, echanges in (("lanceur", (("/usr/bin/systemd-run", f"{T}/systemd-run"), ('"/run/tailscale"', f'"{T}/run/tailscale"'), ('MAISONS = "/home"', f'MAISONS = "{T}/foyers"'))),
                               ("depart.py", (('"HOME": compte.pw_dir', '"HOME": sys.argv[2]'),))):
            with open(f"{RACINE}/deploiement/isolation/{nom}", encoding="utf-8") as f:
                source = f.read()
            for a, b in (("/etc/obsia-ui/isolation.json", f"{T}/isolation.json"), *echanges):
                assert a in source
                source = source.replace(a, b)
            poser(f"{T}/{nom}", source, 0o755)

        regles_du_lanceur = [REGLES]

        def mure(utilisateur, commande):
            r = subprocess.run([f"{T}/lanceur", "lancer", utilisateur, "commande", "coffre", os.urandom(12).hex(),
                                json.dumps(regles_du_lanceur[0])],
                               input=json.dumps({"commande": commande, "dossier": COFFRE}) + "\n",
                               capture_output=True, text=True, timeout=60)
            return r.stdout, r.stderr

        # `ProtectProc` et le filtre d'adresses sont sans effet sous le gestionnaire de
        # l'utilisateur, et sans le dire.
        sans_effet = set() if PAR_SUDO else {prouver.VOISINS, prouver.RESEAU}
        if PAR_SUDO:
            # Un réseau public où la machine est raccordée, comme l'IPv6 d'une box.
            for args in (("link", "add", "obsia0", "type", "dummy"), ("addr", "add", "198.51.100.1/24", "dev", "obsia0"),
                         ("link", "set", "obsia0", "up")):
                subprocess.run(["sudo", "-n", "ip", *args], check=True)
            verifier("une voisine publique compte parmi les adresses fermées",
                     any(a.startswith("198.51.100.") for a in prouver._reseau([])[0]), prouver._reseau([]))

        def derriere(u):
            return {t: c for t, c in juger(u, mure).items() if t not in sans_effet}
        for u in ("obsia-lecture", "obsia-notes"):
            vu = derriere(u)
            verifier(f"{u}, derrière les vrais murs : tout est prouvé", all(c.ok for c in vu.values()),
                     [c for c in vu.values() if not c.ok])
        # Chaque mur du lanceur, retiré à son tour : la preuve le voit, et nomme le bon.
        with open(f"{T}/lanceur", encoding="utf-8") as f:
            entier = f.read()
        for mur, a, b, titres in (
                ("l'historique caché", 'INVISIBLES = (".git", ".stversions")', "INVISIBLES = ()", {prouver.HISTORIQUE}),
                ("les dépôts des code/ cachés", 'if utilisateur != "obsia-code":\n        vus.update', "if False:\n        vus.update",
                 {prouver.DEPOTS}),
                ("les dossiers et les noms fermés", "fermes = fermes_dans(coffre, utilisateur) if ecrit else []", "fermes = []",
                 {prouver.FERMES, prouver.CONSIGNES, prouver.CODE}),
                ("le coffre en lecture seule", 'vus = {coffre: "BindReadOnlyPaths"}', 'vus = {coffre: "BindPaths"}',
                 {prouver.RACINE_FERMEE, prouver.CONSIGNES}),
                ("les dossiers personnels cachés", '"ProtectHome": "tmpfs"', '"ProtectHome": "no"', {prouver.SECRETS, prouver.FOYERS}),
                ("le système en lecture seule", '"ProtectSystem": "strict"', '"ProtectSystem": "no"', {prouver.SYSTEME}),
                ("aucune capacité", '"CapabilityBoundingSet": ""', '"Description": "x"', {prouver.SYSTEME}),
                ("un réglage qui casse le bac", '"ProtectHome": "tmpfs"', '"ProtectHome": "tmpfs", "ProtectHostname": "yes"', {prouver.BAC}),
                ("le relais de Tailscale caché", 'monter("InaccessiblePaths", f"-{RELAIS}")', '"--property=Description=x"', {prouver.PRISE}),
                *((("le filtre d'adresses", "--property=IPAddressDeny=", "--property=Description=", {prouver.RESEAU}),
                   ("les réseaux raccordés", "[*PRIVES, *voisins]", "PRIVES", {prouver.RESEAU}),
                   ("l'adresse ouverte", "*noms, *ouvertes]", "*noms]", {prouver.JOINDRE}),
                   ("les adresses de la machine", '*BOUCLE, *siennes,', '*BOUCLE,', {prouver.JOINDRE}),
                   ("les processus cachés", '"ProtectProc": "invisible"', '"ProtectProc": "default"', {prouver.VOISINS}),) if PAR_SUDO else ())):
            assert entier.count(a) == 1, a
            poser(f"{T}/lanceur", entier.replace(a, b), 0o755)
            rates = {t for t, c in derriere("obsia-notes").items() if not c.ok}
            verifier(f"mur retiré, {mur} : la preuve échoue là, et là seulement", rates == titres, rates)
        poser(f"{T}/lanceur", entier, 0o755)
        regles_du_lanceur[0] = {}
        vu = derriere("obsia-notes")
        verifier("une règle que le lanceur ne reçoit plus : la note réservée se voit, elle seule",
                 [t for t, c in vu.items() if not c.ok] == [prouver.RESERVES], vu)
        verifier("… et le coffre ressort intact", contenu() == avant, set(contenu()) ^ set(avant))
finally:
    if PAR_SUDO:
        subprocess.run(["sudo", "-n", "ip", "link", "del", "obsia0"], capture_output=True, check=False)
    relais.close()
    subprocess.run(["chmod", "-R", "u+rwX", T], check=False)
    shutil.rmtree(T, ignore_errors=True)

print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout passe.")
sys.exit(1 if ECHECS else 0)
