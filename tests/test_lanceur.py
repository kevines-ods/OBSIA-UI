"""Le lanceur multiplateforme `lancer.py` (tranche T1.5 de l'all-in-one).

Ce que ces tests prouvent : les réglages viennent de `<config>/obsia/obsia-ui.env`
(guillemets shell compris), les secrets des deux fichiers sops déchiffrés en JSON,
le service ne démarre que si son témoin est le bon et si le jeton est là, le
serveur reçoit tout par son environnement — jamais par un argument, jamais par un
shell — et aucune valeur secrète ne sort sur la console, sauf l'adresse
d'appairage demandée par `--appairer`. Le vrai sops est simulé par
`tests/fake_sops.py` : jamais la vraie clé, jamais `~/.config`.
"""

import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))

import fake_sops  # noqa: E402

from obsia_ui import lanceur  # noqa: E402

ECHECS = []
JETON = "jeton-de-test-" + "x" * 29


def verifier(nom, condition, detail=""):
    if condition:
        print(f"[OK] {nom}")
    else:
        print(f"ÉCHEC {nom} — {detail}")
        ECHECS.append(nom)


def chiffrer(installe, chemin, valeurs):
    """Écrit un fichier « chiffré » à la façon du faux sops (ENC[base64])."""
    import base64
    lignes = ["sops:"] + [f"{nom}: ENC[{base64.b64encode(v.encode()).decode()}]"
                          for nom, v in valeurs.items()]
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")


def installation(temoin="obsia-ui", jeton=JETON, env=True, commun_en_plus=None, service_en_plus=None):
    installe = fake_sops.installer()
    os.environ["OBSIA_FAUX_SOPS_JOURNAL"] = installe.journal
    config = os.path.join(installe.dossier, "cfg")
    os.makedirs(os.path.join(config, "obsia"))
    if jeton is not None:
        chiffrer(installe, os.path.join(config, "obsia", "secrets.enc.yaml"),
                 dict({"OBSIA_UI_TOKEN": jeton} if jeton else {}, **(commun_en_plus or {})))
    chiffrer(installe, os.path.join(config, "obsia", "obsia-ui.secrets.enc.yaml"),
             dict({"OBSIA_FICHIER_DE_SERVICE": temoin, "OBSIA_UI_CLE_EXEMPLE": "cle-fournisseur"},
                  **(service_en_plus or {})))
    if env:
        with open(os.path.join(config, "obsia", "obsia-ui.env"), "w", encoding="utf-8") as f:
            f.write("# aucun secret ici\nOBSIA_UI_HOST=127.0.0.1\nOBSIA_UI_PORT=8080\n"
                    "OBSIA_VAULT_PATH='/coffre d'\"'\"'essai é'\n")
    return installe, config


class Appel:
    """Remplace subprocess.run : garde la commande et l'environnement reçus."""

    def __init__(self, code=0):
        self.code, self.commande, self.env, self.kwargs = code, None, None, None

    def __call__(self, commande, env=None, **kwargs):
        self.commande, self.env, self.kwargs = commande, env, kwargs
        return type("R", (), {"returncode": self.code})()


def lancer(installe, config, *args, appel=None):
    sops = installe.executable
    sortie, erreur = io.StringIO(), io.StringIO()
    appel = appel or Appel()
    with contextlib.redirect_stdout(sortie), contextlib.redirect_stderr(erreur):
        code = lanceur.main(["--config", config, "--sops", sops, *args], executer=appel)
    return code, appel, sortie.getvalue(), erreur.getvalue()


def nettoyer(installe):
    shutil.rmtree(installe.dossier, ignore_errors=True)


# 1. Démarrage nominal : réglages + secrets dans l'environnement du serveur.
installe, config = installation()
code, appel, sortie, erreur = lancer(installe, config)
verifier("démarrage : code de sortie du serveur", code == 0, f"code={code} {erreur}")
verifier("commande : python -m obsia_ui, sans shell",
         appel.commande == [sys.executable, "-m", "obsia_ui"] and not appel.kwargs.get("shell"),
         str(appel.commande))
env = appel.env or {}
verifier("jeton dans l'environnement", env.get("OBSIA_UI_TOKEN") == JETON)
verifier("clé du service dans l'environnement", env.get("OBSIA_UI_CLE_EXEMPLE") == "cle-fournisseur")
verifier("réglages lus (guillemets shell)", env.get("OBSIA_VAULT_PATH") == "/coffre d'essai é"
         and env.get("OBSIA_UI_PORT") == "8080", env.get("OBSIA_VAULT_PATH"))
verifier("témoin retiré de l'environnement", "OBSIA_FICHIER_DE_SERVICE" not in env)
verifier("aucun secret en argument", JETON not in " ".join(appel.commande))
verifier("aucun secret sur la console", JETON not in sortie + erreur and "cle-fournisseur" not in sortie + erreur)
journal = open(installe.journal, encoding="utf-8").read() if os.path.exists(installe.journal) else ""
verifier("sops appelé en déchiffrement JSON", '"--output-type", "json"' in journal, journal[:200])
nettoyer(installe)

# 2. --appairer affiche l'adresse d'appairage (et seulement alors le jeton).
installe, config = installation()
code, appel, sortie, erreur = lancer(installe, config, "--appairer")
verifier("--appairer : adresse avec jeton", f"http://127.0.0.1:8080/?token={JETON}" in sortie, sortie)
nettoyer(installe)

# 3. Témoin d'un voisin → refus, serveur jamais lancé.
installe, config = installation(temoin="autre-service")
code, appel, sortie, erreur = lancer(installe, config)
verifier("témoin étranger : refus", code != 0 and appel.commande is None, f"code={code}")
verifier("témoin étranger : raison nommée", "OBSIA_FICHIER_DE_SERVICE" in erreur, erreur)
nettoyer(installe)

# 4. Fichier commun absent → refus avant le serveur (l'épreuve prouve l'absence
#    du fichier — le cas « fichier présent mais sans jeton » est l'épreuve 9).
installe, config = installation(jeton=None)
code, appel, sortie, erreur = lancer(installe, config)
verifier("fichier commun absent : refus", code != 0 and appel.commande is None, erreur)
verifier("fichier commun absent : motif nommé",
         "introuvable" in erreur and "sops introuvable" not in erreur, erreur)
verifier("fichier commun absent : aucun jeton à l'écran", JETON not in sortie + erreur, sortie + erreur)
nettoyer(installe)

# 5. Réglages absents → refus nommé (l'amorceur les écrit).
installe, config = installation(env=False)
code, appel, sortie, erreur = lancer(installe, config)
verifier("réglages absents : refus nommé", code != 0 and "obsia-ui.env" in erreur, erreur)
nettoyer(installe)

# 6. Une ligne de réglage illisible est refusée, et sa valeur — elle pourrait
#    être un secret égaré — n'est jamais recopiée à l'écran.
installe, config = installation()
VALEUR_EGAREE = "valeur-egaree-a-ne-jamais-imprimer"
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write(f"ceci n'est pas un réglage={VALEUR_EGAREE}\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("ligne illisible : refus", code != 0 and appel.commande is None, erreur)
verifier("ligne illisible : valeur jamais recopiée", VALEUR_EGAREE not in erreur, erreur)
nettoyer(installe)

# 7. Le code du serveur est rendu tel quel.
installe, config = installation()
code, appel, sortie, erreur = lancer(installe, config, appel=Appel(code=3))
verifier("code du serveur rendu", code == 3, f"code={code}")
nettoyer(installe)

# 8. Clé age : posée depuis <config>/sops/age/keys.txt si elle existe et que rien ne la fixe.
installe, config = installation()
os.makedirs(os.path.join(config, "sops", "age"))
open(os.path.join(config, "sops", "age", "keys.txt"), "w").close()
ancien = os.environ.pop("SOPS_AGE_KEY_FILE", None)
try:
    env_sops = lanceur.environnement_sops(config)
finally:
    if ancien is not None:
        os.environ["SOPS_AGE_KEY_FILE"] = ancien
verifier("clé age trouvée sous <config>",
         env_sops.get("SOPS_AGE_KEY_FILE") == os.path.join(config, "sops", "age", "keys.txt"))
nettoyer(installe)

# 9. Fichier commun présent mais sans jeton → refus nommé.
installe, config = installation(jeton="", commun_en_plus={"AUTRE": "x"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("commun sans jeton : refus nommé", code != 0 and appel.commande is None
         and "OBSIA_UI_TOKEN" in erreur, erreur)
nettoyer(installe)

# 10. Un jeton déjà exporté dans le shell est surclassé par le fichier commun.
installe, config = installation()
os.environ["OBSIA_UI_TOKEN"] = "jeton-du-shell"
try:
    code, appel, sortie, erreur = lancer(installe, config)
finally:
    del os.environ["OBSIA_UI_TOKEN"]
verifier("le fichier commun l'emporte sur le shell", (appel.env or {}).get("OBSIA_UI_TOKEN") == JETON)
nettoyer(installe)

# 11. Clé de fournisseur dans le fichier commun → refus, nom cité, valeur jamais.
installe, config = installation(commun_en_plus={"OBSIA_UI_CLE_EGAREE": "valeur-egaree"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("clé dans le commun : refus", code != 0 and appel.commande is None, erreur)
verifier("clé dans le commun : nom cité, valeur tue",
         "OBSIA_UI_CLE_EGAREE" in erreur and "valeur-egaree" not in erreur, erreur)
nettoyer(installe)

# 12. Un même nom dans les deux fichiers → refus, plutôt qu'un choix silencieux.
installe, config = installation(service_en_plus={"OBSIA_UI_TOKEN": "autre-jeton"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("doublon commun/service : refus", code != 0 and appel.commande is None
         and "OBSIA_UI_TOKEN" in erreur and "autre-jeton" not in erreur and JETON not in erreur, erreur)
nettoyer(installe)

# 13. Jeton dans le shell ET dans les réglages, absent du fichier commun : refus —
#     le fichier chiffré est la seule source (le lanceur bash `unset` ces noms).
#     Le refus cite le nom, jamais une valeur.
installe, config = installation(jeton="")
os.environ["OBSIA_UI_TOKEN"] = "jeton-du-shell"
try:
    with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
        f.write("OBSIA_UI_TOKEN=jeton-des-reglages\n")
    code, appel, sortie, erreur = lancer(installe, config)
finally:
    del os.environ["OBSIA_UI_TOKEN"]
verifier("jeton shell+réglages, absent du commun : refus",
         code != 0 and appel.commande is None, erreur)
verifier("jeton shell+réglages, absent du commun : valeurs tuées",
         "jeton-du-shell" not in erreur and "jeton-des-reglages" not in erreur, erreur)
nettoyer(installe)

# 14. Jeton seulement dans le shell (ni réglages ni commun) : refus — le contrôle
#     porte sur le fichier commun, pas sur l'environnement fusionné.
installe, config = installation(jeton="")
os.environ["OBSIA_UI_TOKEN"] = "jeton-du-shell"
try:
    code, appel, sortie, erreur = lancer(installe, config)
finally:
    del os.environ["OBSIA_UI_TOKEN"]
verifier("jeton seulement dans le shell, absent du commun : refus",
         code != 0 and appel.commande is None, erreur)
verifier("jeton seulement dans le shell : nom cité, valeur tue",
         "OBSIA_UI_TOKEN" in erreur and "jeton-du-shell" not in erreur, erreur)
nettoyer(installe)

# 15. Épreuve 2a — une clé du shell est purgée de l'environnement reçu par le
#      serveur : la boucle de purge a un effet propre, et le service démarre
#      quand même (fichier commun valide).
installe, config = installation()
os.environ["OBSIA_UI_CLE_SHELL"] = "x"
try:
    code, appel, sortie, erreur = lancer(installe, config)
finally:
    os.environ.pop("OBSIA_UI_CLE_SHELL", None)
verifier("clé de shell : le service démarre", code == 0 and appel.commande is not None, erreur)
verifier("clé de shell : absente de l'environnement du serveur",
         "OBSIA_UI_CLE_SHELL" not in (appel.env or {}),
         (appel.env or {}).get("OBSIA_UI_CLE_SHELL"))
nettoyer(installe)

# 16. Épreuve 2b — jeton seulement dans le fichier de service, absent du commun :
#      refus. L'environnement fusionné porte le jeton factice (via le fichier de
#      service, assez long pour ne jamais se confondre avec un mot du motif),
#      donc c'est bien commun.get qui décide, pas env.get — et il n'est jamais
#      imprimé.
JETON_SERVICE_FACTICE = "jeton-de-service-factice-a-ne-jamais-imprimer"
installe, config = installation(jeton="", service_en_plus={"OBSIA_UI_TOKEN": JETON_SERVICE_FACTICE})
code, appel, sortie, erreur = lancer(installe, config)
verifier("jeton dans le service, absent du commun : refus",
         code != 0 and appel.commande is None, erreur)
verifier("jeton dans le service, absent du commun : valeur jamais en console",
         JETON_SERVICE_FACTICE not in erreur and "OBSIA_UI_TOKEN" in erreur, erreur)
nettoyer(installe)

# 17. N1 — le jeton NTFY est un secret : une ligne en clair dans obsia-ui.env est
#      refusée, le nom cité, jamais la valeur (le README le déclare secret).
installe, config = installation()
os.environ.pop("OBSIA_UI_NTFY_JETON", None)
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_UI_NTFY_JETON=ntfy-secret\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("jeton NTFY en clair dans les réglages : refus",
         code != 0 and appel.commande is None, erreur)
verifier("jeton NTFY en clair : nom cité, valeur tue",
         "OBSIA_UI_NTFY_JETON" in erreur and "ntfy-secret" not in erreur, erreur)
nettoyer(installe)

# 18. dossier_config() : %APPDATA% sous Windows, XDG_CONFIG_HOME ailleurs —
#      la variable fixée gagne, absente le défaut du profil.
essai = tempfile.mkdtemp(prefix="obsia-dossier-config-")
if sys.platform.startswith("win"):
    ancien = os.environ.get("APPDATA")
    try:
        os.environ["APPDATA"] = essai
        verifier("dossier_config : %APPDATA% fixé gagne", lanceur.dossier_config() == Path(essai))
        del os.environ["APPDATA"]
        verifier("dossier_config : %APPDATA% absent → AppData\\Roaming du profil",
                 lanceur.dossier_config() == Path.home() / "AppData" / "Roaming")
    finally:
        if ancien is not None:
            os.environ["APPDATA"] = ancien
else:
    ancien = os.environ.get("XDG_CONFIG_HOME")
    try:
        os.environ["XDG_CONFIG_HOME"] = essai
        verifier("dossier_config : XDG_CONFIG_HOME fixé gagne", lanceur.dossier_config() == Path(essai))
        del os.environ["XDG_CONFIG_HOME"]
        verifier("dossier_config : XDG absent → ~/.config",
                 lanceur.dossier_config() == Path.home() / ".config")
    finally:
        if ancien is not None:
            os.environ["XDG_CONFIG_HOME"] = ancien
shutil.rmtree(essai, ignore_errors=True)

# 19. sops_par_defaut() : le sops épinglé de l'amorceur (`<données>/obsia/bin/`)
#      d'abord, sinon celui du PATH — jamais un chemin qui n'existe pas.
essai = tempfile.mkdtemp(prefix="obsia-sops-defaut-")
epingle = os.path.join(essai, "obsia", "bin", "sops.exe" if sys.platform.startswith("win") else "sops")
os.makedirs(os.path.dirname(epingle))
anciens = {nom: os.environ.get(nom) for nom in ("LOCALAPPDATA", "XDG_DATA_HOME", "PATH")}
try:
    # Le candidat épinglé existe : il gagne, même si un sops traîne dans le PATH.
    if sys.platform.startswith("win"):
        os.environ["LOCALAPPDATA"] = essai
    else:
        os.environ["XDG_DATA_HOME"] = essai
    open(epingle, "w").close()
    verifier("sops_par_defaut : le candidat épinglé existant gagne",
             lanceur.sops_par_defaut() == epingle)
    # Candidat absent : le PATH est consulté, un sops qui y traîne est trouvé.
    os.remove(epingle)
    sur_le_chemin = os.path.join(essai, "sops.cmd" if sys.platform.startswith("win") else "sops")
    with open(sur_le_chemin, "w") as f:
        f.write("@echo off\r\nexit /b 0\r\n" if sys.platform.startswith("win") else "#!/bin/sh\nexit 0\n")
    os.chmod(sur_le_chemin, 0o755)
    os.environ["PATH"] = essai + os.pathsep + anciens.get("PATH", "")
    # `shutil.which` retourne l'extension telle que dans PATHEXT (« .CMD ») :
    # la comparaison passe par normcase, une identité sous Linux.
    verifier("sops_par_defaut : candidat absent → le PATH est consulté",
             os.path.normcase(lanceur.sops_par_defaut()) == os.path.normcase(sur_le_chemin))
finally:
    for nom, valeur in anciens.items():
        if valeur is None:
            os.environ.pop(nom, None)
        else:
            os.environ[nom] = valeur
shutil.rmtree(essai, ignore_errors=True)

# 20. N2 — la casse des noms de secrets : l'environnement Windows ne la
#      distingue pas. `est_nom_secret` compare sur nom.upper() : un nom en
#      minuscules dans les réglages est refusé, le nom cité, jamais la valeur.
installe, config = installation()
os.environ.pop("OBSIA_UI_TOKEN", None)
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("obsia_ui_token=secret-minuscule\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("nom de secret en minuscules dans les réglages : refus",
         code != 0 and appel.commande is None, erreur)
verifier("nom de secret en minuscules : nom cité, valeur tue",
         "obsia_ui_token" in erreur and "secret-minuscule" not in erreur, erreur)
nettoyer(installe)

# 21. m3 — deux noms qui ne diffèrent que par la casse sont le même nom :
#      `obsia_ui_token` dans le fichier du service, `OBSIA_UI_TOKEN` dans le
#      commun → refus (l'environnement Windows ne distingue pas la casse).
installe, config = installation(service_en_plus={"obsia_ui_token": "autre-jeton"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("doublon cassé en casse : refus", code != 0 and appel.commande is None, erreur)
verifier("doublon cassé en casse : nom cité", "OBSIA_UI_TOKEN" in erreur, erreur)
nettoyer(installe)

# 22. Une clé de fournisseur en minuscules dans le commun : même contrôle,
#      refus nommé.
installe, config = installation(commun_en_plus={"obsia_ui_cle_egaree": "valeur-egaree"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("clé en minuscules dans le commun : refus", code != 0 and appel.commande is None, erreur)
nettoyer(installe)

# 23. m2 — une valeur non quotée qui donne plusieurs mots : refus nommée (le nom
#      cité, la ligne et sa valeur jamais recopiées — elle pourrait porter un
#      secret égaré, et la troncature au premier mot se tait).
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_VAULT_PATH=/home/x/Mon coffre\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("valeur non quotée à plusieurs mots : refus",
         code != 0 and appel.commande is None, erreur)
verifier("valeur non quotée à plusieurs mots : nom cité, valeur jamais recopiée",
         "OBSIA_VAULT_PATH" in erreur and "/home/x/Mon coffre" not in erreur, erreur)
nettoyer(installe)

# 24. m2 — un chemin Windows non quoté perd ses backslashes (shlex en mode
#      posix) : refus nommé, lui aussi — quoter la valeur.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_VAULT_PATH=C:\\Users\\Kev\\coffre\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("chemin Windows non quoté : refus",
         code != 0 and appel.commande is None, erreur)
verifier("chemin Windows non quoté : nom cité, valeur jamais recopiée",
         "OBSIA_VAULT_PATH" in erreur and "C:\\Users\\Kev\\coffre" not in erreur, erreur)
nettoyer(installe)

# 25. m3 — réglages illisibles (chmod 000) : refus nommé, jamais « sops
#      introuvable » — la lecture des réglages est séparée de celle de sops.
#      POSIX seulement : sous Windows, chmod 000 ne rend pas le fichier
#      illisible ; et en root (Linux), chmod 000 ne ferme rien — sautée aussi.
if os.name != "nt" and not (hasattr(os, "geteuid") and os.geteuid() == 0):
    installe, config = installation()
    os.chmod(os.path.join(config, "obsia", "obsia-ui.env"), 0)
    code, appel, sortie, erreur = lancer(installe, config)
    os.chmod(os.path.join(config, "obsia", "obsia-ui.env"), 0o644)
    verifier("réglages illisibles : refus", code != 0 and appel.commande is None, erreur)
    verifier("réglages illisibles : jamais « sops introuvable »",
             "sops introuvable" not in erreur and "illisibles" in erreur, erreur)
    nettoyer(installe)

# 26. m3 — réglages non UTF-8 : refus nommé, pas d'UnicodeDecodeError brut.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "ab") as f:
    f.write("OBSIA_VAULT_PATH=caf\xe9-latin1\n".encode("latin-1"))
code, appel, sortie, erreur = lancer(installe, config)
verifier("réglages non UTF-8 : refus", code != 0 and appel.commande is None, erreur)
verifier("réglages non UTF-8 : motif nommé, pas de trace brute",
         "UTF-8" in erreur and "UnicodeDecodeError" not in erreur, erreur)
nettoyer(installe)

# 27. m3 — sortie JSON de sops qui n'est pas un objet : refus nommé, pas
#      d'AttributeError brut (un faux sops qui répond une liste).
installe, config = installation()
script_objet = os.path.join(installe.bacs, "sops-objet.py")
with open(script_objet, "w", encoding="utf-8") as f:
    f.write("#!%s\nprint('[1, 2, 3]')\n" % sys.executable)
os.chmod(script_objet, 0o755)
if os.name == "nt":
    installe.executable = os.path.join(installe.bacs, "sops-objet.cmd")
    with open(installe.executable, "w", encoding="utf-8") as f:
        f.write('@echo off\r\n"%s" "%s" %%*\r\n' % (sys.executable, script_objet))
else:
    installe.executable = script_objet
code, appel, sortie, erreur = lancer(installe, config)
verifier("sortie de sops pas un objet : refus", code != 0 and appel.commande is None, erreur)
verifier("sortie de sops pas un objet : motif nommé, pas de trace brute",
         "pas un objet" in erreur and "AttributeError" not in erreur, erreur)
nettoyer(installe)

# 28. m4 — URL publique invalide : refus AVANT d'afficher (l'adresse porte le
#      jeton ; une adresse morte ne part pas à l'écran, le serveur non plus).
#      Ici un chemin collé à l'origine ; les autres cas (port hors bornes,
#      `user:pass@`, `https://` seul) suivent en 31.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_UI_PUBLIC_URL=https://h/chemin\n")
code, appel, sortie, erreur = lancer(installe, config, "--appairer")
verifier("URL publique avec chemin : refus avant d'afficher",
         code != 0 and appel.commande is None and "Adresse d'appairage" not in sortie, erreur)
verifier("URL publique avec chemin : jeton jamais imprimé", JETON not in sortie + erreur, sortie + erreur)
nettoyer(installe)

# 29. m4 — URL publique valide : l'adresse l'utilise (nominal inchangé).
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_UI_PUBLIC_URL=https://ui.exemple.net/\n")
code, appel, sortie, erreur = lancer(installe, config, "--appairer")
verifier("URL publique valide : adresse l'utilisant",
         code == 0 and f"https://ui.exemple.net/?token={JETON}" in sortie, sortie)
nettoyer(installe)

# 30. m4 — hôte public posé vide : refus nommé (posé, il est un motif ; simplement
#      absent, il replie sur OBSIA_UI_HOST puis 127.0.0.1 — épreuve 2).
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_UI_PUBLIC_HOST=\n")
code, appel, sortie, erreur = lancer(installe, config, "--appairer")
verifier("hôte public posé vide : refus avant d'afficher",
         code != 0 and "OBSIA_UI_PUBLIC_HOST" in erreur and "Adresse d'appairage" not in sortie, erreur)
verifier("hôte public posé vide : jeton jamais imprimé", JETON not in sortie + erreur, sortie + erreur)
nettoyer(installe)

# 31. m1 — la validation de l'URL publique est celle du serveur : un
#      `user:pass@` est refusé avant d'afficher, et le message ne recopie ni
#      le mot de passe ni le jeton (le refus de config ne montre que
#      scheme://hôte, privé de son userinfo).
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_UI_PUBLIC_URL=https://moi:mot-de-passe@h.exemple\n")
code, appel, sortie, erreur = lancer(installe, config, "--appairer")
verifier("URL publique avec user:pass@ : refus avant d'afficher",
         code != 0 and appel.commande is None and "Adresse d'appairage" not in sortie, erreur)
verifier("URL publique avec user:pass@ : mot de passe et jeton jamais imprimés",
         "mot-de-passe" not in sortie + erreur and JETON not in sortie + erreur, sortie + erreur)
nettoyer(installe)

# 32. m1 — port hors bornes et `https://` seul : refusés par la même validation.
for valeur, nom_cas in (("https://h.exemple:84443", "port hors bornes"),
                        ("https://", "https:// seul")):
    installe, config = installation()
    with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
        f.write(f"OBSIA_UI_PUBLIC_URL={valeur}\n")
    code, appel, sortie, erreur = lancer(installe, config, "--appairer")
    verifier(f"URL publique, {nom_cas} : refus avant d'afficher",
             code != 0 and appel.commande is None and "Adresse d'appairage" not in sortie, erreur)
    verifier(f"URL publique, {nom_cas} : jeton jamais imprimé",
             JETON not in sortie + erreur, sortie + erreur)
    nettoyer(installe)

# 33. m2 — un commentaire de fin de ligne part, sans affaiblir le refus
#      multi-mots : `NOM="valeur" # commentaire` est accepté (valeur quotée),
#      et `NOM=valeur un deux # commentaire` reste refusé, message juste.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write('OBSIA_VAULT_PATH="coffre à commentaire" # le chemin du coffre\n')
code, appel, sortie, erreur = lancer(installe, config)
verifier("valeur quotée avec commentaire : acceptée, commentaire parti",
         code == 0 and (appel.env or {}).get("OBSIA_VAULT_PATH") == "coffre à commentaire", erreur)
nettoyer(installe)
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_VAULT_PATH=coffre à commentaire # caché derrière un commentaire\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("valeur multi-mots avec commentaire : refus, message juste",
         code != 0 and appel.commande is None and "valeur non quotée ambiguë" in erreur, erreur)
nettoyer(installe)

# 34. m3 — une double barre oblique inversée entre guillemets doubles se
#      replierait en une en silence (chemin UNC amputé) : refus nommée ; les
#      guillemets simples, ceux de l'amorceur, la gardent telle quelle.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write(r'OBSIA_VAULT_PATH="\\serveur\partage"' + "\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("double backslash entre guillemets doubles : refus",
         code != 0 and appel.commande is None, erreur)
verifier("double backslash entre guillemets doubles : nom cité",
         "OBSIA_VAULT_PATH" in erreur and "guillemets simples" in erreur, erreur)
nettoyer(installe)
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write(r"OBSIA_VAULT_PATH='\\serveur\partage'" + "\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("double backslash entre guillemets simples : acceptée telle quelle",
         code == 0 and (appel.env or {}).get("OBSIA_VAULT_PATH") == "\\\\serveur\\partage", erreur)
nettoyer(installe)

nettoyer(installe)

# 35. n1 — un # collé dans une valeur non quotée : refus nommé (shlex le
#      prendrait pour un commentaire et tronquerait la valeur en silence).
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("OBSIA_VAULT_PATH=/home/kev/C#projets\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("# dans une valeur non quotée : refus",
         code != 0 and appel.commande is None, erreur)
verifier("# dans une valeur non quotée : nom cité, valeur jamais recopiée",
         "OBSIA_VAULT_PATH" in erreur and "/home/kev/C#projets" not in erreur, erreur)
nettoyer(installe)

# 36. n1 — une valeur quotée garde son # intact.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write('OBSIA_VAULT_PATH="/home/kev/C#projets"\n')
code, appel, sortie, erreur = lancer(installe, config)
verifier("# dans une valeur quotée : acceptée telle quelle",
         code == 0 and (appel.env or {}).get("OBSIA_VAULT_PATH") == "/home/kev/C#projets", erreur)
nettoyer(installe)

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
else:
    print("Lanceur : tout est vert.")
sys.exit(1 if ECHECS else 0)
