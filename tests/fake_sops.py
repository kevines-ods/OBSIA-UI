"""Un `sops` de test — jamais la vraie clé, jamais `~/.config`.

`installer()` écrit un exécutable qui se fait passer pour sops dans un dossier
temporaire et rend les chemins à poser dans l'environnement (`poser`) :

- `sops --encrypt --age … --input-type yaml --output-type yaml /dev/stdin` lit
  le clair sur l'entrée standard et rend sur la sortie standard un YAML où
  chaque valeur est `ENC[base64]` — la forme de sops, sans en être une ;
- `sops exec-env fichier commande…` relit ce YAML et lance la commande avec les
  valeurs dans l'environnement ;
- chaque appel est consigné (arguments, sans valeur) dans `journal`, ce qui
  permet d'éprouver qu'aucune valeur ne part en argument.
"""

import json
import os
import stat
import tempfile
from types import SimpleNamespace

CLE_PUBLIQUE_FACTICE = "age1testuniquement0000000000000000000000000000000000000000000"

_PROGRAMME = '''#!/usr/bin/env python3
import base64, json, os, sys

def lire(chemin):
    valeurs = {}
    with open(chemin, encoding="utf-8") as f:
        for ligne in f.read().splitlines():
            if not ligne.strip() or ligne.lstrip().startswith("#"):
                continue
            nom, _, valeur = ligne.partition(":")
            nom, valeur = nom.strip(), valeur.strip()
            if not nom:
                continue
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

if sys.argv[1] == "exec-env":
    consigner({"appel": "exec-env", "arguments": sys.argv[1:]})
    valeurs = lire(sys.argv[2])
    env = dict(os.environ)
    env.update(valeurs)
    os.execvpe(sys.argv[3], sys.argv[3:], env)

sys.stderr.write("appel non pris en charge\\n")
sys.exit(2)
'''


def installer(dossier=None, avec_regles=True):
    """Installe le faux sops ; rend les chemins (aucune valeur dedans)."""
    dossier = dossier or tempfile.mkdtemp(prefix="obsia-faux-sops-")
    bacs = os.path.join(dossier, "bin")
    os.makedirs(bacs, exist_ok=True)
    executable = os.path.join(bacs, "sops")
    with open(executable, "w", encoding="utf-8") as f:
        f.write(_PROGRAMME)
    os.chmod(executable, os.stat(executable).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    config = os.path.join(dossier, "config")
    os.makedirs(config, exist_ok=True)
    regles = os.path.join(config, ".sops.yaml")
    if avec_regles:
        with open(regles, "w", encoding="utf-8") as f:
            f.write("creation_rules:\n  - path_regex: .*\\.yaml$\n    age: %s\n" % CLE_PUBLIQUE_FACTICE)
    return SimpleNamespace(dossier=dossier, bacs=bacs, config=config, regles=regles,
                           fichier=os.path.join(config, "obsia-ui.secrets.enc.yaml"),
                           journal=os.path.join(dossier, "journal.jsonl"))


def poser(installe):
    """Ce que le lanceur par sops ferait : PATH, témoin, chemin du fichier."""
    os.environ["PATH"] = installe.bacs + os.pathsep + os.environ.get("PATH", "")
    os.environ["OBSIA_FICHIER_DE_SERVICE"] = "1"
    os.environ["OBSIA_UI_FICHIER_SECRETS"] = installe.fichier
    os.environ["OBSIA_FAUX_SOPS_JOURNAL"] = installe.journal


def retirer():
    for nom in ("OBSIA_FICHIER_DE_SERVICE", "OBSIA_UI_FICHIER_SECRETS",
                "OBSIA_FAUX_SOPS_JOURNAL", "OBSIA_FAUX_SOPS_ECHEC"):
        os.environ.pop(nom, None)
    from obsia_ui import secrets as module_secrets
    module_secrets.oublier()


def appels(installe):
    if not os.path.exists(installe.journal):
        return []
    with open(installe.journal, encoding="utf-8") as f:
        return [json.loads(ligne) for ligne in f.read().splitlines() if ligne.strip()]
