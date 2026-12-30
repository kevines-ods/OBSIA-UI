"""Lanceur multiplateforme d'OBSIA-UI, au premier plan (tranche T1.5 de l'all-in-one).

`lancer-obsia-ui.sh` reste le lanceur de la machine qui sert OBSIA-UI en service
(systemd, pare-feu, réseau privé). Celui-ci est le chemin simple, Linux comme
Windows, d'une installation faite par l'amorceur d'obsia-all-in-one :

1. les réglages NON secrets viennent de `<config>/obsia/obsia-ui.env`
   (`NOM=valeur`, guillemets shell admis) ;
2. les secrets viennent des deux fichiers sops — le commun
   (`secrets.enc.yaml` : jeton) puis celui du service
   (`obsia-ui.secrets.enc.yaml` : témoin, clés de fournisseurs) — déchiffrés en
   JSON par `sops decrypt --output-type json`, sans shell ni `exec-env` ;
3. le service ne démarre que si son témoin dit `obsia-ui` et si le jeton est là ;
4. `python -m obsia_ui` reçoit tout par son environnement, jamais par un argument.

Aucune valeur secrète n'est affichée, sauf l'adresse d'appairage quand
`--appairer` la demande. `<config>` vaut `$XDG_CONFIG_HOME` ou `~/.config`
(Linux), `%APPDATA%` (Windows).
"""

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from obsia_ui import config as module_config

NOM_SERVICE = "obsia-ui"
TEMOIN_DU_SERVICE = "OBSIA_FICHIER_DE_SERVICE"
VARIABLE_JETON = "OBSIA_UI_TOKEN"
PREFIXE_CLE = "OBSIA_UI_CLE_"
NOM_CLE_MODELES = "OBSIA_UI_OPENAI_API_KEY"
NOM_JETON_NTFY = "OBSIA_UI_NTFY_JETON"
NOM_JETON_GITHUB = "OBSIA_UI_GITHUB_JETON"
RACINE = Path(__file__).resolve().parent.parent


def est_nom_secret(nom: str) -> bool:
    """Un nom qui ne vit que dans les fichiers chiffrés : le jeton, la clé des
    modèles, le jeton NTFY (le README le déclare secret), le jeton
    GitHub, les clés de fournisseurs. Jamais dans les réglages, jamais dans le shell — les deux
    seules sources non chiffrées d'un service. Comparé sur `nom.upper()` :
    l'environnement Windows ne distingue pas la casse des noms.
    """
    nom = nom.upper()
    return (nom in (VARIABLE_JETON, NOM_CLE_MODELES, NOM_JETON_NTFY, NOM_JETON_GITHUB)
            or nom.startswith(PREFIXE_CLE))


def noms_secrets(noms) -> list[str]:
    """Les noms de secret d'un dictionnaire, triés — jamais une valeur."""
    return sorted(n for n in noms if est_nom_secret(n))


class Refus(Exception):
    """Un démarrage refusé, avec sa raison — jamais une valeur secrète."""


def dossier_config() -> Path:
    if sys.platform.startswith("win"):
        appdata = os.environ.get("APPDATA", "").strip()
        return Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return Path(xdg) if xdg else Path.home() / ".config"


def sops_par_defaut() -> str:
    """Le sops épinglé que l'amorceur installe, sinon celui du PATH."""
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA", "").strip() or str(Path.home() / "AppData" / "Local")
        candidat = Path(local) / "obsia" / "bin" / "sops.exe"
    else:
        donnees = os.environ.get("XDG_DATA_HOME", "").strip() or str(Path.home() / ".local" / "share")
        candidat = Path(donnees) / "obsia" / "bin" / "sops"
    return str(candidat) if candidat.is_file() else (shutil.which("sops") or "sops")


def lire_reglages(chemin: Path) -> dict:
    """`NOM=valeur` par ligne ; lignes vides et commentaires ignorés.

    Une valeur non quotée doit donner un seul mot : « /home/x/Mon coffre »
    serait tronquée au premier mot en silence, et un chemin Windows non quoté
    perd ses backslashes (shlex en mode posix) — les deux sont refusés nommés.
    Un commentaire de fin de ligne part sans affaiblir ces refus. Entre
    guillemets doubles, une double barre oblique inversée se replierait en une
    seule en silence (un chemin UNC en sortirait amputé) : refusée aussi —
    les guillemets simples, ceux que l'amorceur écrit, la gardent telle quelle.
    """
    if not chemin.is_file():
        raise Refus(f"Réglages introuvables : {chemin} (l'amorceur les écrit) — "
                    f"Settings not found: {chemin} (written by the starter)")
    try:
        texte = chemin.read_text(encoding="utf-8")
    except OSError as e:
        raise Refus(f"Réglages illisibles : {chemin} ({e.strerror}) — "
                    f"Settings unreadable: {chemin} ({e.strerror})")
    except UnicodeDecodeError:
        raise Refus(f"Réglages non UTF-8 : {chemin} — Settings not UTF-8: {chemin}")
    reglages = {}
    for numero, ligne in enumerate(texte.splitlines(), 1):
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#"):
            continue
        nom, egal, brut = ligne.partition("=")
        if not egal or not nom.replace("_", "").isalnum():
            # La ligne n'est pas recopiée : elle pourrait porter un secret égaré.
            raise Refus(f"Ligne {numero} illisible dans {chemin} — Unreadable line {numero} in {chemin}")
        try:
            morceaux = shlex.split(brut, comments=True, posix=True)
        except ValueError:
            raise Refus(f"Ligne {numero} illisible dans {chemin} — Unreadable line {numero} in {chemin}")
        for segment in re.findall(r'"([^"]*)"', brut):
            if "\\\\" in segment:
                # Le nom est cité, jamais la ligne : elle porterait la valeur.
                raise Refus(f"Ligne {numero} de {chemin} ({nom}) : double barre oblique inversée "
                            f"entre guillemets doubles — quoter en guillemets simples — "
                            f"Line {numero} of {chemin} ({nom}): doubled backslash inside double "
                            f"quotes — use single quotes")
        quotée = brut[:1] in ("'", '"')
        if not quotée and brut.split() and "#" in brut.split()[0]:
            # Le # serait pris pour un commentaire par shlex : la valeur sortirait
            # tronquée en silence — refus nommé, la ligne n'est pas recopiée.
            raise Refus(f"Ligne {numero} de {chemin} ({nom}) : # dans une valeur non quotée — "
                        f"quoter la valeur — Line {numero} of {chemin} ({nom}): "
                        f"hash inside an unquoted value — quote it")
        if len(morceaux) > 1 or (not quotée and "\\" in brut):
            # Le nom est cité, jamais la ligne : elle porterait la valeur.
            raise Refus(f"Ligne {numero} de {chemin} ({nom}) : valeur non quotée ambiguë "
                        f"(plusieurs mots, ou backslashes) — quoter la valeur — "
                        f"Line {numero} of {chemin} ({nom}): ambiguous unquoted value "
                        f"(multiple words, or backslashes) — quote it")
        reglages[nom] = morceaux[0] if morceaux else ""
    return reglages


def environnement_sops(config: Path) -> dict:
    """L'environnement de sops : la clé age sous `<config>`, sauf si déjà fixée."""
    env = dict(os.environ)
    cle = Path(config) / "sops" / "age" / "keys.txt"
    if not env.get("SOPS_AGE_KEY_FILE") and cle.is_file():
        env["SOPS_AGE_KEY_FILE"] = str(cle)
    return env


def dechiffrer(sops: str, fichier: Path, env: dict) -> dict:
    if not fichier.is_file():
        raise Refus(f"Fichier de secrets introuvable : {fichier} — Secrets file not found: {fichier}")
    r = subprocess.run([sops, "decrypt", "--output-type", "json", str(fichier)],
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        derniere = next((l for l in reversed(r.stderr.strip().splitlines()) if l.strip()), "")
        raise Refus(f"sops n'a pas pu déchiffrer {fichier.name} : {derniere} — "
                    f"sops could not decrypt {fichier.name}: {derniere}")
    try:
        valeurs = json.loads(r.stdout)
    except ValueError:
        raise Refus(f"Sortie de sops illisible pour {fichier.name} — Unreadable sops output for {fichier.name}")
    if not isinstance(valeurs, dict):
        raise Refus(f"Sortie de sops inattendue pour {fichier.name} (pas un objet) — "
                    f"Unexpected sops output for {fichier.name} (not an object)")
    # Seules les valeurs simples sont des variables ; le reste est ignoré.
    return {str(k): str(v) for k, v in valeurs.items() if isinstance(v, (str, int, float, bool))}


def construire_environnement(config: Path, sops: str) -> dict:
    config = Path(config)
    reglages = lire_reglages(config / "obsia" / "obsia-ui.env")
    # obsia-ui.env ne porte aucun secret : une ligne qui porte un nom de secret
    # est refusée, le nom cité — jamais la valeur. Comme le lanceur bash qui
    # `unset` ces noms pour que le fichier chiffré soit la seule source.
    secrets_en_reglages = noms_secrets(reglages)
    if secrets_en_reglages:
        raise Refus(f"Réglages portant un nom de secret : {', '.join(secrets_en_reglages)} "
                    f"— ce fichier ne porte aucun secret : "
                    f"Settings carrying a secret name: {', '.join(secrets_en_reglages)} "
                    f"— this file carries no secret")
    env_sops = environnement_sops(config)
    commun = dechiffrer(sops, config / "obsia" / "secrets.enc.yaml", env_sops)
    service = dechiffrer(sops, config / "obsia" / f"{NOM_SERVICE}.secrets.enc.yaml", env_sops)
    # Comme lancer-obsia-ui.sh : une clé de fournisseur ne vit que dans le fichier
    # du service, et un même nom dans les deux fichiers est refusé plutôt que
    # tranché en silence. Seuls les NOMS sont cités, jamais une valeur.
    # Sans la casse : l'environnement Windows ne la distingue pas, deux noms
    # qui ne diffèrent que par elle sont le même nom.
    cles_dans_commun = sorted(n for n in commun if n.upper().startswith(PREFIXE_CLE))
    if cles_dans_commun:
        raise Refus(f"Clé de fournisseur dans le fichier commun ({', '.join(cles_dans_commun)}) : "
                    f"elle doit vivre dans le fichier du service — Provider key in the shared file "
                    f"({', '.join(cles_dans_commun)}): it belongs in the service file")
    doublons = sorted({n.upper() for n in commun} & {n.upper() for n in service})
    if doublons:
        raise Refus(f"Noms présents dans les deux fichiers de secrets : {', '.join(doublons)} — "
                    f"Names present in both secret files: {', '.join(doublons)}")
    if service.get(TEMOIN_DU_SERVICE) != NOM_SERVICE:
        raise Refus(f"Le fichier du service ne porte pas {TEMOIN_DU_SERVICE}={NOM_SERVICE} : refus — "
                    f"The service file does not carry {TEMOIN_DU_SERVICE}={NOM_SERVICE}: refused")
    env = dict(os.environ)
    # Les noms secrets ne viennent que des fichiers chiffrés : ceux venus du
    # shell sont retirés avant la fusion (les réglages n'en portent pas, ci-dessus).
    for nom in noms_secrets(env):
        del env[nom]
    env.update(reglages)
    env.update(commun)
    env.update(service)
    env.pop(TEMOIN_DU_SERVICE, None)
    # Le contrôle porte sur le fichier commun, pas sur l'environnement fusionné :
    # un jeton resté dans le shell ou dans les réglages ne doit pas faire démarrer
    # le service — le fichier chiffré est la seule source.
    if not commun.get(VARIABLE_JETON):
        raise Refus(f"{VARIABLE_JETON} absent des secrets communs — {VARIABLE_JETON} missing from shared secrets")
    return env


def adresse_d_appairage(env: dict) -> str:
    """Même adresse que l'interface (`config.adresse_d_appairage`).

    L'adresse porte le jeton : une configuration qui la rendrait morte est
    refusée AVANT d'afficher — URL publique invalide, ou hôte public posé vide
    (un hôte simplement absent replie sur `OBSIA_UI_HOST`, puis 127.0.0.1).
    """
    publique = env.get("OBSIA_UI_PUBLIC_URL", "").strip()
    if publique:
        # La même validation que la configuration du serveur (`_valider_adresse_publique`) :
        # une origine seule, port dans les bornes, pas d'identifiant — un chemin,
        # un port hors bornes, un `user:pass@` ou un `https://` seul sont refusés
        # AVANT d'afficher. Elle refuse par `sys.exit` après avoir dit sa raison
        # sur la sortie d'erreur (message qui ne recopie jamais le userinfo) :
        # le SystemExit est rattrapé ici pour finir en refus du lanceur.
        try:
            origine = module_config._valider_adresse_publique(publique)
        except SystemExit:
            raise Refus("OBSIA_UI_PUBLIC_URL refusée par la validation du serveur — "
                        "OBSIA_UI_PUBLIC_URL refused by the server-side validation")
        return f"{origine}/?token={env[VARIABLE_JETON]}"
    if "OBSIA_UI_PUBLIC_HOST" in env and not env["OBSIA_UI_PUBLIC_HOST"].strip():
        raise Refus("OBSIA_UI_PUBLIC_HOST est posé vide : le retirer, ou poser OBSIA_UI_HOST — "
                    "OBSIA_UI_PUBLIC_HOST is set empty: remove it, or set OBSIA_UI_HOST")
    hote = (env.get("OBSIA_UI_PUBLIC_HOST") or env.get("OBSIA_UI_HOST") or "127.0.0.1").strip()
    return f"http://{hote}:{env.get('OBSIA_UI_PORT', '8080')}/?token={env[VARIABLE_JETON]}"


def main(argv=None, executer=subprocess.run) -> int:
    parseur = argparse.ArgumentParser(
        prog="lancer.py",
        description="Lance OBSIA-UI au premier plan (secrets sops, réglages de l'amorceur). "
                    "Starts OBSIA-UI in the foreground (sops secrets, starter settings).")
    parseur.add_argument("--appairer", action="store_true",
                         help="affiche l'adresse d'appairage (jeton compris) — prints the pairing URL (with token)")
    # Non documentés : désigner une autre configuration ou un autre sops (tests,
    # installation déplacée). Ils ne changent aucune règle de sécurité.
    parseur.add_argument("--config", help=argparse.SUPPRESS)
    parseur.add_argument("--sops", help=argparse.SUPPRESS)
    args = parseur.parse_args(argv)
    config = Path(args.config) if args.config else dossier_config()
    sops = args.sops or sops_par_defaut()
    try:
        env = construire_environnement(config, sops)
    except Refus as e:
        print(f"ERREUR / ERROR : {e}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"ERREUR / ERROR : sops introuvable ou inutilisable ({e.strerror}) — "
              f"sops missing or unusable", file=sys.stderr)
        return 1
    if args.appairer:
        # Refus avant d'afficher : l'adresse porte le jeton, elle ne part pas
        # morte à l'écran. Refusée ici, le serveur ne démarre pas non plus.
        try:
            adresse = adresse_d_appairage(env)
        except Refus as e:
            print(f"ERREUR / ERROR : {e}", file=sys.stderr)
            return 1
        # Vidé tout de suite : le serveur écrit ensuite sur la même console.
        print(f"Adresse d'appairage / Pairing URL : {adresse}", flush=True)
    try:
        r = executer([sys.executable, "-m", "obsia_ui"], env=env, cwd=str(RACINE))
    except KeyboardInterrupt:
        return 130
    return r.returncode
