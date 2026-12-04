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

# 4. Jeton absent → refus avant le serveur.
installe, config = installation(jeton=None)
code, appel, sortie, erreur = lancer(installe, config)
verifier("fichier commun absent : refus", code != 0 and appel.commande is None, erreur)
nettoyer(installe)

# 5. Réglages absents → refus nommé (l'amorceur les écrit).
installe, config = installation(env=False)
code, appel, sortie, erreur = lancer(installe, config)
verifier("réglages absents : refus nommé", code != 0 and "obsia-ui.env" in erreur, erreur)
nettoyer(installe)

# 6. Une ligne de réglage illisible est refusée, sans être recopiée si elle porte un secret.
installe, config = installation()
with open(os.path.join(config, "obsia", "obsia-ui.env"), "a", encoding="utf-8") as f:
    f.write("ceci n'est pas un réglage\n")
code, appel, sortie, erreur = lancer(installe, config)
verifier("ligne illisible : refus", code != 0 and appel.commande is None, erreur)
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
#      refus. L'environnement fusionné porte « x » (via le fichier de service),
#      donc c'est bien commun.get qui décide, pas env.get.
installe, config = installation(jeton="", service_en_plus={"OBSIA_UI_TOKEN": "x"})
code, appel, sortie, erreur = lancer(installe, config)
verifier("jeton dans le service, absent du commun : refus",
         code != 0 and appel.commande is None, erreur)
verifier("jeton dans le service, absent du commun : valeur jamais en console",
         "x" not in erreur and "OBSIA_UI_TOKEN" in erreur, erreur)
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

print()
if ECHECS:
    print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
else:
    print("Lanceur : tout est vert.")
sys.exit(1 if ECHECS else 0)
