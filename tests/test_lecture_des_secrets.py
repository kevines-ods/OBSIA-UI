"""Filet du chantier « harnais d'outils » (2026-11-15) : `chemin_lisible`.

L'outil « lire » du harnais passera par cette fonction. Aucune suite ne la
vérifiait seule : la neutraliser laissait tout vert. Ce que cette suite fige :

  1. un chemin ordinaire, dans le coffre ou hors, se lit ;
  2. un chemin secret (élément caché sensible, racine système, nom de secret)
     est refusé, avec sa raison ;
  3. un lien vers un secret est refusé après résolution.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui.permissions import HorsZone, chemin_lisible  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def refuse(coffre: str, chemin: str) -> str:
    try:
        chemin_lisible(coffre, chemin)
    except HorsZone as exc:
        return str(exc)
    return ""


base = os.path.realpath(tempfile.mkdtemp(prefix="obsia-lecture-"))
coffre = os.path.join(base, "coffre")
os.makedirs(os.path.join(coffre, "0-PROJETS", "demo"))
note = os.path.join(coffre, "0-PROJETS", "demo", "demo — résumé.md")
open(note, "w").write("note")

verifier("une note du coffre se lit", chemin_lisible(coffre, note) == note)
verifier("un fichier hors coffre ordinaire se lit", refuse(coffre, "/etc/hostname") == "")

for chemin in (
    os.path.expanduser("~/.ssh/id_rsa"),
    os.path.join(coffre, ".git", "config"),
    "/etc/shadow",
    "/etc/ssh/ssh_host_rsa_key",
    os.path.join(base, "credentials.json"),
):
    raison = refuse(coffre, chemin)
    verifier(f"secret refusé : {chemin}", "n'est pas lisible" in raison, raison or "accepté")

# Un dossier caché anodin (cache, environnement virtuel) se lit : un journal de
# tests rangé sous ~/.cache n'est pas un secret (séance du 2026-11-25).
for chemin in (
    os.path.expanduser("~/.cache/obsia-debug-sd/couv-batisseur.log"),
    os.path.join(base, "projet", ".venv", "lib", "site.py"),
    os.path.join(base, "projet", ".pytest_cache", "v", "lastfailed"),
    # Un fichier nommé `token` hors cache (fixture de test) n'est pas un secret
    # par son seul nom (contre-relecture de la PR #282).
    os.path.join(base, "projet", "tests", "fixtures", "token"),
):
    raison = refuse(coffre, chemin)
    verifier(f"dossier caché anodin lisible : {chemin}", raison == "", raison)

# Mais un secret rangé sous un cache, ou un élément caché inconnu, reste refusé.
for chemin in (
    os.path.expanduser("~/.cache/outil/.git/config"),
    os.path.expanduser("~/.cache/outil/jeton.key"),
    os.path.expanduser("~/.netrc"),
    os.path.expanduser("~/.config/gh/hosts.yml"),
    os.path.expanduser("~/.local/share/keyrings/login.keyring"),
    # Relecture adverse de la PR #282 : `.cache` n'est pas anodin en bloc.
    os.path.expanduser("~/.cache/huggingface/token"),
    os.path.expanduser("~/.cache/huggingface/stored_tokens"),
    os.path.expanduser("~/.cache/gh/run-log-1-2.zip"),
    os.path.expanduser("~/.githooks/pre-commit"),
):
    raison = refuse(coffre, chemin)
    verifier(f"secret toujours refusé : {chemin}", "n'est pas lisible" in raison, raison or "accepté")

# Et la liste blanche ne vaut qu'en lecture : une écriture hors zone sous un
# dossier caché reste un secret (code exécuté plus tard : cache npm, venv).
from obsia_ui.permissions import classer  # noqa: E402

for chemin in (
    os.path.expanduser("~/.cache/obsia-ui/mcp/serveur/package.json"),
    os.path.join(base, "projet", ".venv", "lib", "sitecustomize.py"),
    os.path.join(base, "projet", ".github", "workflows", "ci.yml"),
):
    categorie, _ = classer(coffre, "batisseur", False, "", [chemin], "edit")
    verifier(f"écriture hors zone sous un dossier caché : secret ({chemin})", categorie == "secret", categorie)

lien = os.path.join(coffre, "0-PROJETS", "demo", "anodin.md")
os.symlink(os.path.expanduser("~/.ssh/id_rsa"), lien)
verifier("un lien vers un secret est refusé", "n'est pas lisible" in refuse(coffre, lien))

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
