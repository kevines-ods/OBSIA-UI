"""Un `sops` de test — jamais la vraie clé, jamais `~/.config`.

`installer()` écrit un exécutable qui se fait passer pour sops dans un dossier
temporaire et rend les chemins à poser dans l'environnement (`poser`) :

- `sops --encrypt --age … --input-type yaml --output-type yaml /dev/stdin` lit
  le clair sur l'entrée standard et rend sur la sortie standard un YAML où
  chaque valeur est `ENC[base64]` — la forme de sops, sans en être une ;
- `sops exec-env fichier commande…` relit ce YAML et lance la commande par
  `sh -c`, comme le vrai, avec les valeurs dans l'environnement — ce qui permet
  d'éprouver les deux étages imbriqués du lanceur ;
- `sops decrypt --output-type json fichier` rend un objet JSON (le lanceur
  Python `lancer.py`) ;
- `sops decrypt --output-type dotenv fichier` rend les NOMS et les valeurs en
  forme `nom=valeur` sur la sortie standard, comme le vrai : le lanceur n'en
  garde que les noms, pour refuser un doublon ;
- `sops set --value-stdin fichier '["NOM"]'` remplace une seule clé, la valeur
  venant de l'entrée standard et **encodée en JSON** — comme le vrai, qui refuse
  une valeur brute ; les autres clés du fichier restent — c'est ce que fait
  `nouveau-jeton`, et ce qu'un test vérifie ;
- chaque appel est consigné (arguments, sans valeur) dans `journal`, ce qui
  permet d'éprouver qu'aucune valeur ne part en argument.
"""

import base64
import json
import os
import stat
import sys
import tempfile
from types import SimpleNamespace

CLE_PUBLIQUE_FACTICE = "age1testuniquement0000000000000000000000000000000000000000000"

#: Le témoin d'installation, comme en production : le nom du service.
TEMOIN_NOM = "obsia-ui"

_PROGRAMME = '''#!/usr/bin/env python3
import base64, json, os, sys

def lire(chemin):
    valeurs = {}
    dernier = None
    with open(chemin, encoding="utf-8") as f:
        contenu = f.read()
    # Comme le vrai sops : sans le bloc de métadonnées, rien ne se déchiffre —
    # et « je n'ai rien lu » ne doit pas se confondre avec « il n'y a rien ».
    if not any(ligne.strip() == "sops:" for ligne in contenu.splitlines()):
        raise ValueError("sops metadata not found")
    for ligne in contenu.splitlines():
        if not ligne.strip() or ligne.lstrip().startswith("#"):
            continue
        # Le bloc de métadonnées de sops est imbriqué : ce ne sont pas des
        # variables. `sops` lui-même n'est qu'une clé de ce bloc.
        if ligne[:1] in (" ", "\t"):
            # Une ligne en retrait sous une clé sans valeur : un bloc imbriqué.
            if dernier is not None and valeurs.get(dernier) == "":
                valeurs[dernier] = {}
            continue
        nom, _, valeur = ligne.partition(":")
        nom, valeur = nom.strip(), valeur.strip()
        if not nom or nom == "sops":
            dernier = None
            continue
        dernier = nom
        if valeur.startswith("ENC[") and valeur.endswith("]"):
            valeurs[nom] = base64.b64decode(valeur[4:-1]).decode("utf-8")
        elif valeur.startswith('"'):
            valeurs[nom] = json.loads(valeur)
        else:
            valeurs[nom] = valeur
    return valeurs

def consigner(appel):
    chemin = os.environ.get("OBSIA_FAUX_SOPS_JOURNAL")
    if chemin:
        with open(chemin, "a", encoding="utf-8") as f:
            f.write(json.dumps(appel) + "\\n")

def chiffrer():
    clair = sys.stdin.buffer.read()
    consigner({"appel": "encrypt", "arguments": sys.argv[1:]})
    sortie = []
    for ligne in clair.decode("utf-8").splitlines():
        nom, _, valeur = ligne.partition(":")
        nom, valeur = nom.strip(), valeur.strip()
        if not nom:
            continue
        if valeur.startswith('"'):
            valeur = json.loads(valeur)
        sortie.append(nom + ": ENC[" + base64.b64encode(valeur.encode("utf-8")).decode("ascii") + "]")
    sortie.insert(0, "sops:")
    sys.stdout.write("\\n".join(sortie) + "\\n")
    return 0

if sys.argv[1] == "--encrypt":
    if "--age" not in sys.argv:
        sys.stderr.write("refus : pas de --age\\n")
        sys.exit(2)
    if os.environ.get("OBSIA_FAUX_SOPS_ECHEC"):
        consigner({"appel": "encrypt-refuse", "arguments": sys.argv[1:]})
        sys.exit(int(os.environ["OBSIA_FAUX_SOPS_ECHEC"]))
    sys.exit(chiffrer())

if sys.argv[1] in ("decrypt", "--decrypt"):
    consigner({"appel": "decrypt", "arguments": sys.argv[1:]})
    try:
        valeurs = lire(sys.argv[-1])
    except Exception:
        sys.stderr.write("sops metadata not found\\n")
        sys.exit(1)
    # `--output-type json` : un objet JSON, comme le vrai (le lanceur Python
    # s'en sert : aucune valeur à découper à la main).
    if "--output-type" in sys.argv and sys.argv[sys.argv.index("--output-type") + 1] == "json":
        sys.stdout.write(json.dumps(valeurs))
        sys.exit(0)
    # Comme le vrai : une valeur imbriquée n'a pas de forme dotenv.
    for nom, valeur in valeurs.items():
        if isinstance(valeur, dict):
            sys.stderr.write("cannot use complex value in dotenv file; offending key " + nom + "\\n")
            sys.exit(4)
    for nom, valeur in valeurs.items():
        sys.stdout.write(nom + "=" + valeur + "\\n")
    sys.exit(0)

if sys.argv[1] == "set":
    # `sops set [--value-stdin] fichier '["NOM"]' [valeur]` — le lanceur n'use
    # que de la forme par l'entrée standard. La consigne garde les arguments
    # tels quels : un test peut donc prouver qu'aucune valeur n'y est passée.
    consigner({"appel": "set", "arguments": sys.argv[1:]})
    depuis_stdin = "--value-stdin" in sys.argv[2:]
    args = [a for a in sys.argv[2:] if a != "--value-stdin"]
    if len(args) < 2:
        sys.stderr.write("refus : set demande un fichier et un index\\n")
        sys.exit(2)
    chemin, index = args[0], args[1]
    try:
        nom = json.loads(index)[0]
    except Exception:
        sys.stderr.write("refus : index illisible\\n")
        sys.exit(2)
    if depuis_stdin:
        brut = sys.stdin.read()
        brut = brut[:-1] if brut.endswith("\\n") else brut
    elif len(args) > 2:
        brut = args[2]
    else:
        sys.stderr.write("refus : set sans valeur ni --value-stdin\\n")
        sys.exit(2)
    # Comme le vrai sops (« value must be a JSON encoded string ») : une valeur
    # brute est refusée, guillemets compris. Un lanceur qui oublierait l'encodage
    # JSON échouerait donc ici, pas seulement contre le vrai sops.
    try:
        valeur = json.loads(brut)
    except Exception:
        sys.stderr.write("Value for --set is not valid JSON\\n")
        sys.exit(7)
    try:
        valeurs = lire(chemin)
    except Exception:
        sys.stderr.write("sops metadata not found\\n")
        sys.exit(1)
    valeurs[nom] = valeur
    lignes = ["sops:"]
    for cle in valeurs:
        lignes.append(cle + ": ENC[" + base64.b64encode(valeurs[cle].encode("utf-8")).decode("ascii") + "]")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\\n".join(lignes) + "\\n")
    sys.exit(0)

if sys.argv[1] == "exec-env":
    if sys.argv[2:] == ["--help"]:
        print("   --same-process   run command in the current process")
        sys.exit(0)
    # L'option est consignée à part : les autres arguments gardent leur rang.
    meme_processus = sys.argv[2:3] == ["--same-process"]
    if meme_processus:
        del sys.argv[2]
    consigner({"appel": "exec-env", "arguments": sys.argv[1:], "meme_processus": meme_processus})
    try:
        valeurs = lire(sys.argv[2])
    except Exception:
        sys.stderr.write("sops metadata not found\\n")
        sys.exit(1)
    env = dict(os.environ)
    env.update(valeurs)
    # Le vrai sops passe la commande à un shell : une seule chaîne, qui peut
    # elle-même en contenir une autre (les deux étages du lanceur).
    if len(sys.argv) == 4:
        os.execvpe("/bin/sh", ["sh", "-c", sys.argv[3]], env)
    os.execvpe(sys.argv[3], sys.argv[3:], env)

sys.stderr.write("appel non pris en charge\\n")
sys.exit(2)
'''


def lire(chemin) -> dict:
    """Relit un fichier chiffré factice — la même lecture que le faux sops.

    Le programme embarqué ci-dessus en porte sa copie (il tourne seul, sans ce
    module) ; celle-ci sert aux tests qui constatent ce qui a été rangé.
    """
    valeurs = {}
    with open(chemin, encoding="utf-8") as f:
        for ligne in f.read().splitlines():
            if not ligne.strip() or ligne.lstrip().startswith("#"):
                continue
            # Le bloc de métadonnées de sops est imbriqué : ce ne sont pas des
            # variables. `sops` lui-même n'est qu'une clé de ce bloc.
            if ligne[:1] in (" ", "\t"):
                continue
            nom, _, valeur = ligne.partition(":")
            nom, valeur = nom.strip(), valeur.strip()
            if not nom or nom == "sops":
                continue
            if valeur.startswith("ENC[") and valeur.endswith("]"):
                valeurs[nom] = base64.b64decode(valeur[4:-1]).decode("utf-8")
            elif valeur.startswith('"'):
                valeurs[nom] = json.loads(valeur)
            else:
                valeurs[nom] = valeur
    return valeurs


def installer(dossier=None, avec_regles=True):
    """Installe le faux sops ; rend les chemins (aucune valeur dedans)."""
    dossier = dossier or tempfile.mkdtemp(prefix="obsia-faux-sops-")
    bacs = os.path.join(dossier, "bin")
    os.makedirs(bacs, exist_ok=True)
    script = os.path.join(bacs, "sops")
    # Le shebang porte le python absolu : un test peut réduire le PATH au sien
    # (épreuves hermétiques) sans que le faux sops se perde en « commande
    # introuvable » — le vrai sops, lui, est un binaire.
    with open(script, "w", encoding="utf-8") as f:
        f.write("#!%s\n%s" % (sys.executable, _PROGRAMME.split("\n", 1)[1]))
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    # Sous Windows, un shebang ne s'exécute pas : le même programme part d'un
    # .cmd qui appelle le python du test sur le script ci-dessus — le lanceur
    # reçoit `executable` et l'appelle tel quel, sans shell.
    if os.name == "nt":
        executable = os.path.join(bacs, "sops.cmd")
        with open(executable, "w", encoding="utf-8") as f:
            f.write('@echo off\r\n"%s" "%s" %%*\r\n' % (sys.executable, script))
    else:
        executable = script
    config = os.path.join(dossier, "config")
    os.makedirs(config, exist_ok=True)
    regles = os.path.join(config, ".sops.yaml")
    if avec_regles:
        with open(regles, "w", encoding="utf-8") as f:
            f.write("creation_rules:\n  - path_regex: .*\\.yaml$\n    age: %s\n" % CLE_PUBLIQUE_FACTICE)
    return SimpleNamespace(dossier=dossier, bacs=bacs, config=config, regles=regles,
                           fichier=os.path.join(config, "obsia-ui.secrets.enc.yaml"),
                           journal=os.path.join(dossier, "journal.jsonl"),
                           executable=executable)


def poser(installe):
    """Ce que le lanceur par sops ferait : PATH, témoin, chemin du fichier."""
    os.environ["PATH"] = installe.bacs + os.pathsep + os.environ.get("PATH", "")
    # Le témoin est nominatif : il vaut le nom du service, comme en production.
    os.environ["OBSIA_FICHIER_DE_SERVICE"] = TEMOIN_NOM
    os.environ["OBSIA_UI_FICHIER_SECRETS"] = installe.fichier
    os.environ["OBSIA_FAUX_SOPS_JOURNAL"] = installe.journal


def retirer():
    for nom in ("OBSIA_FICHIER_DE_SERVICE", "OBSIA_UI_FICHIER_SECRETS",
                "OBSIA_FAUX_SOPS_JOURNAL", "OBSIA_FAUX_SOPS_ECHEC"):
        os.environ.pop(nom, None)
    from obsia_ui import secrets as module_secrets
    module_secrets.oublier()


def ecrire_fichier(chemin, valeurs):
    """Écrit un fichier chiffré factice : la forme de sops, sans en être une.

    Sert aux tests du lanceur, qui a besoin de deux fichiers existants pour
    comparer leurs noms — sans jamais approcher la vraie clé ni `~/.config`.
    """
    lignes = ["sops:"]
    for nom, valeur in valeurs.items():
        chiffre = base64.b64encode(str(valeur).encode("utf-8")).decode("ascii")
        lignes.append(f"{nom}: ENC[{chiffre}]")
    dossier = os.path.dirname(chemin)
    if dossier:
        os.makedirs(dossier, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes) + "\n")
    os.chmod(chemin, 0o600)
    return chemin


def appels(installe):
    if not os.path.exists(installe.journal):
        return []
    with open(installe.journal, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f.read().splitlines() if ligne.strip()]
