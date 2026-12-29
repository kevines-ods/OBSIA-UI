"""Le fichier de secrets **du service** (sops+age) — contrat §4, solution §5.

Un service qui écrit des secrets a deux manières de le faire de travers : les
ranger en clair, ou lire la clé privée pour les ranger chiffrés. Ce module
prend la seule voie qui ne fait ni l'un ni l'autre :

- **il ne déchiffre jamais**. Il n'a pas la clé privée, et n'en a pas besoin :
  `sops exec-env` a injecté dans son environnement les valeurs du fichier, et
  il les y relit (`cles()`). C'est le seul lieu où un secret existe, et il
  n'existe qu'en mémoire ;
- **il ne chiffre que par flux** : le clair part sur l'entrée standard de
  `sops --encrypt --age … /dev/stdin`, le chiffré revient sur sa sortie
  standard. Aucun fichier en clair n'est écrit, même temporaire — la consigne
  du §5, et la raison pour laquelle il n'y a pas de « fichier temporaire » dans
  ce module pour le clair ;
- il réécrit le fichier **entier** : le témoin plus toutes les clés connues,
  reçues au démarrage et saisies depuis. Chiffré une fois, écrit dans un
  temporaire en 600, puis `os.replace` — le fichier n'est jamais à moitié
  écrit, et jamais lisible par d'autres.

Le fichier se désigne `secret/messagerie/…` ou `secret/nuage/…` dans la
documentation ; il vit dans le fichier de service de l'application
(`~/.config/obsia/obsia-ui.secrets.enc.yaml`), chiffré pour la clé age publique
que lisent les règles sops (`.sops.yaml`) posées à côté.

Le témoin `OBSIA_FICHIER_DE_SERVICE` n'est pas un secret : il vaut le nom du
service (`obsia-ui`) et dit seulement « vous êtes lancé par `sops exec-env`
depuis **votre** fichier de service ». Sans lui, ou avec le nom d'un autre
service — une unité qui injecte le fichier d'un voisin —, une saisie est
refusée et dite à l'écran : le programme ne devine jamais où écrire, et
n'écrit jamais dans le fichier d'une autre installation.

Aucune valeur ne quitte ce module : ni par un message d'erreur, ni par un
journal, ni par un `repr`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

#: Le témoin d'installation — non secret, et toujours réécrit dans le fichier.
TEMOIN = "OBSIA_FICHIER_DE_SERVICE"
#: Le nom du service, valeur du témoin : le fichier appartient à *ce* service.
#: Une unité qui injecte le fichier d'un voisin est reconnue, et rien n'est écrit.
SERVICE = "obsia-ui"
#: Où le service écrit, quand il n'est pas lancé sous `sops exec-env`.
VARIABLE_FICHIER = "OBSIA_UI_FICHIER_SECRETS"
CHEMIN_PAR_DEFAUT = os.path.join("~", ".config", "obsia", "obsia-ui.secrets.enc.yaml")
#: Préfixe des variables d'environnement d'une clé de fournisseur : le nom
#: d'environnement est `OBSIA_UI_CLE_<identifiant du fournisseur>`.
PREFIXE_CLE = "OBSIA_UI_CLE_"
#: Le sops à employer : celui que l'unité a noté (`OBSIA_UI_SOPS`, chemin
#: absolu), sinon celui du PATH. Une unité systemd démarre avec un PATH minimal,
#: où `~/.local/bin` n'est pas : `shutil.which("sops")` y échouait alors que sops
#: est installé, et la saisie d'une clé au panneau répondait « sops introuvable ».
VARIABLE_SOPS = "OBSIA_UI_SOPS"
SOPS = "sops"
DELAI = 20.0
_AGE_PUBLIQUE = re.compile(r"age1[0-9a-z]{20,}")

#: Ce que le service a écrit pendant cette exécution. `os.environ` ne change pas
#: quand on réécrit le fichier : sans ce cache, une clé enregistrée à l'écran ne
#: serait plus connue du processus qui vient de l'enregistrer.
_ECRITES: dict[str, str] = {}


class SecretsIndisponibles(Exception):
    """Le fichier de service n'est pas là, ou sops ne veut pas. Le message est
    fait pour l'écran : il ne contient jamais une valeur."""


def chemin() -> str:
    """Le fichier de service, tel que la configuration le désigne."""
    return os.path.expanduser(os.environ.get(VARIABLE_FICHIER) or CHEMIN_PAR_DEFAUT)


def regles() -> str:
    """Les règles sops posées à côté du fichier de service."""
    return os.path.join(os.path.dirname(chemin()), ".sops.yaml")


def temoin() -> bool:
    """Le service a-t-il été lancé par `sops exec-env` depuis **son** fichier ?

    Le témoin est nominatif : il vaut le nom du service. Une unité qui injecte
    le fichier d'un autre service le fait apparaître avec l'autre nom, et la
    saisie est refusée plutôt que d'écrire les clés du voisin dans son fichier.
    """
    return os.environ.get(TEMOIN, "") == SERVICE


def sops() -> str:
    """Le sops à appeler — lu À CHAQUE FOIS, jamais figé à l'import.

    L'unité note un chemin absolu ; figé, le module ignorerait la note selon
    l'ordre des imports et des tests. Un nom nu (`sops`) reste permis : c'est le
    cas du terminal, où le PATH suffit.
    """
    return os.environ.get(VARIABLE_SOPS) or SOPS


def sops_present() -> bool:
    candidat = sops()
    if os.sep in candidat:
        # Un chemin ne se cherche pas dans un PATH : il doit exister et être
        # exécutable. Un `OBSIA_UI_SOPS` périmé (sops déplacé) ne vaut pas mieux
        # qu'un sops absent — le dire vaut mieux que le croire là.
        return os.access(candidat, os.X_OK)
    return shutil.which(candidat) is not None


def motif() -> str:
    """Pourquoi on ne peut pas écrire — la chaîne vide si on peut."""
    recu = os.environ.get(TEMOIN, "")
    if recu in ("", "0"):
        return (f"le service n'a pas reçu son fichier (témoin {TEMOIN} absent) : "
                "il faut le lancer par sops exec-env")
    if recu != SERVICE:
        return (f"ce fichier de service est celui de « {recu} », pas de « {SERVICE} » : "
                "l'unité injecte le fichier d'un autre service, la clé ne serait pas écrite "
                "au bon endroit")
    if not sops_present():
        if os.environ.get(VARIABLE_SOPS):
            return (f"le sops noté par l'unité ({VARIABLE_SOPS}) ne répond plus — "
                    "il a été déplacé ou désinstallé : la clé ne peut pas être chiffrée")
        return "sops est introuvable sur cette machine : la clé ne peut pas être chiffrée"
    if not os.path.isdir(os.path.dirname(chemin())):
        return f"le dossier des secrets {os.path.dirname(chemin())} n'existe pas"
    if not os.path.exists(regles()):
        return f"les règles sops {regles()} n'existent pas : la clé age publique est inconnue"
    return ""


def cle_publique() -> str:
    """La clé age publique des règles sops, à qui l'on chiffre."""
    try:
        with open(regles(), encoding="utf-8") as f:
            texte = f.read()
    except OSError as exc:
        raise SecretsIndisponibles(
            f"les règles sops {regles()} ne se lisent pas ({type(exc).__name__})") from exc
    trouve = _AGE_PUBLIQUE.search(texte)
    if not trouve:
        raise SecretsIndisponibles(
            f"aucune clé age publique dans {regles()} : personne ne pourrait relire le fichier")
    return trouve.group(0)


def cles() -> dict[str, str]:
    """Les clés connues du service, par identifiant de fournisseur.

    Celles que `sops exec-env` a mises dans l'environnement, plus celles que
    cette exécution y a ajoutées.
    """
    recues = {nom[len(PREFIXE_CLE):]: valeur
              for nom, valeur in os.environ.items()
              if nom.startswith(PREFIXE_CLE) and valeur}
    return {**recues, **_ECRITES}


def empreinte(valeur: str) -> str:
    """Huit hexadécimaux d'un sha256 — de quoi reconnaître une clé sans la dire."""
    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()[:8] if valeur else ""


def _autres() -> dict[str, object]:
    """Ce que le fichier porte et que le panneau ne gère pas : la connexion d'un agent
    isolé (`OBSIA_UI_JETON_CLAUDE_*`). Relu dans le fichier, jamais dans l'environnement :
    celui-ci mêle le fichier commun, et date du démarrage. sops n'est appelé que s'il y a
    quelque chose à garder ; ce qui ne se relit pas refuse l'écriture."""
    try:
        with open(chemin(), encoding="utf-8") as f:
            # Tout ce qui commence une ligne, même un nom mal formé ou entre guillemets.
            noms = {n.strip("\"' ") for n in re.findall(r"^([^\s#:][^:\n]*):", f.read(), re.M)}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise SecretsIndisponibles(f"le fichier de service ne se lit pas ({type(exc).__name__})") from exc
    noms = {n for n in noms if n not in ("sops", TEMOIN) and not n.startswith(PREFIXE_CLE)}
    if not noms:
        return {}
    try:
        clair = subprocess.run([sops(), "decrypt", "--output-type", "json", chemin()],
                               capture_output=True, timeout=DELAI, check=True).stdout
        valeurs = json.loads(clair)
        return {n: valeurs[n] for n in noms}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        # Sans la cause : elle pourrait porter un bout du clair.
        raise SecretsIndisponibles(
            f"le fichier de service porte aussi {', '.join(sorted(noms))}, qui ne se relit pas : "
            "l'écrire les effacerait, il n'a pas été touché") from None


def _clair(cles_a_ecrire: dict[str, str], autres: dict[str, object]) -> bytes:
    """Le YAML en clair : le témoin, ce qui n'est pas au panneau, puis une ligne par clé.

    `json.dumps` rend une chaîne entre guillemets doubles, ce qui est un scalaire
    YAML valide — y compris pour un saut de ligne, un guillemet ou un `#`. Ce
    contenu ne sort d'ici que par l'entrée standard de sops.
    """
    lignes = [f"{TEMOIN}: \"{SERVICE}\""]
    lignes += [f"{nom if nom.isidentifier() else json.dumps(nom)}: {json.dumps(valeur)}" for nom, valeur in sorted(autres.items())]
    for identifiant, valeur in sorted(cles_a_ecrire.items()):
        lignes.append(f"{PREFIXE_CLE}{identifiant}: {json.dumps(valeur)}")
    return ("\n".join(lignes) + "\n").encode("utf-8")


def enregistrer(cles_a_ecrire: dict[str, str]) -> None:
    """Réécrit le fichier de service entier, chiffré, sans jamais de clair sur disque.

    Lève `SecretsIndisponibles` en nommant la raison, jamais une valeur : rien
    n'est écrit si le chiffrement échoue, l'ancien fichier reste en place.
    """
    empechement = motif()
    if empechement:
        raise SecretsIndisponibles(empechement)
    publique = cle_publique()
    autres = _autres()
    try:
        chiffre = subprocess.run(
            [sops(), "--encrypt", "--age", publique,
             "--input-type", "yaml", "--output-type", "yaml", "/dev/stdin"],
            input=_clair(cles_a_ecrire, autres), capture_output=True, timeout=DELAI,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SecretsIndisponibles(
            f"sops n'a pas pu être lancé ({type(exc).__name__})") from exc
    if chiffre.returncode != 0 or not chiffre.stdout:
        # Le code, jamais la sortie : sops peut recopier un bout du clair.
        raise SecretsIndisponibles(
            f"sops n'a pas voulu chiffrer (code {chiffre.returncode}) : le fichier n'a pas été touché")

    destination = chemin()
    provisoire = None
    try:
        descripteur, provisoire = tempfile.mkstemp(
            dir=os.path.dirname(destination), prefix=".obsia-ui.secrets.", suffix=".tmp")
        with os.fdopen(descripteur, "wb") as flux:
            os.fchmod(flux.fileno(), 0o600)
            flux.write(chiffre.stdout)
        os.replace(provisoire, destination)
        provisoire = None
    except OSError as exc:
        raise SecretsIndisponibles(
            f"le fichier de service n'a pas pu être écrit ({type(exc).__name__})") from exc
    finally:
        if provisoire and os.path.exists(provisoire):
            try:
                os.unlink(provisoire)
            except OSError:
                pass
    _ECRITES.clear()
    _ECRITES.update(cles_a_ecrire)


def oublier() -> None:
    """Oublie ce que cette exécution a écrit — pour les tests, et pour une reprise."""
    _ECRITES.clear()
