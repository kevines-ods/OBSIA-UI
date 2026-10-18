"""Lire les fichiers du coffre, sans jamais en sortir ni les modifier (phase 14).

Ce module ne connaît pas HTTP : il résout un chemin, liste un dossier, ouvre un
fichier, et refuse le reste en le nommant. La route traduit ses refus en codes ;
c'est tout ce qu'elle fait.

Trois invariants, et ils sont le sujet :

  1. **On ne sort pas du coffre.** Le chemin demandé est joint à la racine,
     **résolu** (`realpath`, donc les liens symboliques sont suivis), *puis*
     comparé à la racine résolue. L'ordre compte : un contrôle textuel sur
     « .. » se contourne par un lien symbolique, et refuser « .. » sans résoudre
     les liens donnerait le sentiment d'être protégé.
  2. **On ne modifie rien.** Aucune fonction n'ouvre un fichier en écriture.
     Il n'y a pas de paramètre pour ça, pas de drapeau, pas de cas particulier :
     la lecture seule n'est pas une politique, c'est l'absence de code.
  3. **On ne devine rien.** Un fichier n'est lu que s'il est du texte UTF-8
     valide et sous le plafond ; sinon il est refusé avec sa raison et son nom
     — jamais tronqué, jamais rendu en octets bruts, jamais remplacé par du
     vide.

Ce que ce module ne fait pas : chercher dans le contenu, deviner un encodage,
lire un binaire, écrire, renommer, supprimer, créer, ni mémoriser un dossier
courant. Ces gestes ne sont pas oubliés : ils sont hors du périmètre de
l'interface (cadrage, US-37).
"""

import os

#: Au-delà, on refuse au lieu de charger des mégaoctets dans le navigateur.
TAILLE_MAX = 2 * 1024 * 1024

#: Ce qui n'est pas listé : l'état des outils, pas le contenu du coffre.
#: C'est un choix d'affichage, pas une mesure de sécurité — un fichier en point
#: reste à l'intérieur du coffre.
PREFIXE_MASQUE = "."


class RefusCoffre(Exception):
    """Un refus, avec la raison en clair et le chemin tel que la personne l'a écrit."""

    def __init__(self, chemin: str, raison: str) -> None:
        self.chemin = chemin
        self.raison = raison
        super().__init__(f"{chemin} — {raison}")


class HorsCoffre(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce chemin sort du coffre") -> None:
        super().__init__(chemin, raison)


class Absent(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce chemin est absent du coffre") -> None:
        super().__init__(chemin, raison)


class PasUnDossier(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce n'est pas un dossier") -> None:
        super().__init__(chemin, raison)


class PasUnFichier(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce n'est pas un fichier") -> None:
        super().__init__(chemin, raison)

class TropGros(RefusCoffre):
    def __init__(self, chemin: str, octets: int) -> None:
        super().__init__(chemin, f"trop gros pour être ouvert ici : {octets} octets, plafond {TAILLE_MAX}")


class PasDuTexte(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce n'est pas du texte UTF-8") -> None:
        super().__init__(chemin, raison)


def _racine_reelle(racine: str) -> str:
    """La racine, liens résolus. Refuse un coffre qui n'existe pas."""
    reelle = os.path.realpath(racine)
    if not os.path.isdir(reelle):
        raise Absent("le coffre", "la racine du coffre est introuvable")
    return reelle


def _affiche(racine_reelle: str, relatif: str) -> str:
    """Le chemin tel qu'on le montre : relatif, en barres obliques, jamais absolu.

    Un message d'erreur qui contient `/home/quelqu'un/...` apprend à la page où
    le coffre est monté sur la machine. Elle n'a pas besoin de le savoir, et le
    cadrage ne veut pas qu'elle puisse sortir de la racine : autant ne pas lui
    en donner les moyens par un message.
    """
    if relatif in ("", "."):
        return ""
    joint = os.path.normpath(os.path.join(racine_reelle, relatif))
    return os.path.relpath(joint, racine_reelle).replace(os.sep, "/")


def resoudre(racine: str, relatif: str) -> str:
    """Le chemin réel d'un chemin du coffre, ou un refus nommé.

    La résolution des liens vient **avant** le contrôle : c'est le seul ordre
    qui attrape un lien symbolique pointant hors du coffre.
    """
    racine_reelle = _racine_reelle(racine)
    if not isinstance(relatif, str):
        raise HorsCoffre(repr(relatif), "le chemin n'est pas du texte")
    if "\x00" in relatif:
        raise HorsCoffre(_affiche(racine_reelle, relatif), "le chemin contient un octet nul")
    if os.path.isabs(relatif):
        raise HorsCoffre(relatif, "un chemin absolu ne désigne pas un fichier du coffre")

    cible = os.path.normpath(os.path.join(racine_reelle, relatif))
    reel = os.path.realpath(cible)
    if reel != racine_reelle and not reel.startswith(racine_reelle + os.sep):
        raise HorsCoffre(_affiche(racine_reelle, relatif))
    return reel


def lister(racine: str, relatif: str = "") -> dict:
    """Le contenu d'un dossier : `{"chemin", "parent", "entrees"}`.

    Les dossiers d'abord, puis les fichiers, par ordre alphabétique insensible à
    la casse. `parent` vaut `None` à la racine : c'est ce qui empêche la page
    d'inventer un « .. » qui sortirait du coffre.

    Ce qui sort de la racine **n'est pas listé** : une entrée qu'on ne peut pas
    ouvrir ne serait qu'une frustration avec un nom.
    """
    racine_reelle = _racine_reelle(racine)
    reel = resoudre(racine, relatif)
    affiche = _affiche(racine_reelle, relatif)

    if os.path.isfile(reel):
        raise PasUnDossier(affiche or "le coffre", "c'est un fichier, pas un dossier")
    if not os.path.isdir(reel):
        raise Absent(affiche or "le coffre")

    entrees = []
    with os.scandir(reel) as contenu:
        for brut in contenu:
            if brut.name.startswith(PREFIXE_MASQUE):
                continue
            chemin_enfant = f"{affiche}/{brut.name}" if affiche else brut.name
            try:
                reel_enfant = os.path.realpath(os.path.join(reel, brut.name))
            except OSError:
                continue
            if reel_enfant != racine_reelle and not reel_enfant.startswith(racine_reelle + os.sep):
                continue
            est_dossier = os.path.isdir(reel_enfant)
            octets = None
            if not est_dossier:
                try:
                    octets = os.path.getsize(reel_enfant)
                except OSError:
                    octets = None
            entrees.append(
                {
                    "nom": brut.name,
                    "chemin": chemin_enfant,
                    "type": "dossier" if est_dossier else "fichier",
                    "octets": octets,
                }
            )

    entrees.sort(key=lambda e: (0 if e["type"] == "dossier" else 1, e["nom"].lower(), e["nom"]))
    parent = None if not affiche else os.path.dirname(affiche).replace(os.sep, "/")
    return {"chemin": affiche, "parent": parent, "entrees": entrees}


def lire(racine: str, relatif: str) -> dict:
    """Le contenu d'un fichier : `{"chemin", "texte", "octets"}`.

    Un binaire et un fichier trop gros sont refusés **en le nommant** : un
    fichier qu'on renonce à montrer doit dire pourquoi, sinon la personne croit
    qu'il est vide.
    """
    racine_reelle = _racine_reelle(racine)
    reel = resoudre(racine, relatif)
    affiche = _affiche(racine_reelle, relatif) or "le coffre"

    if not os.path.exists(reel):
        raise Absent(affiche)
    if os.path.isdir(reel):
        raise PasUnFichier(affiche, "c'est un dossier, pas un fichier")

    try:
        octets = os.path.getsize(reel)
    except OSError as exc:
        raise Absent(affiche) from exc
    if octets > TAILLE_MAX:
        raise TropGros(affiche, octets)

    try:
        with open(reel, "rb") as fichier:
            brut = fichier.read()
    except OSError as exc:
        raise Absent(affiche) from exc

    try:
        texte = brut.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PasDuTexte(affiche, "ce n'est pas du texte UTF-8 (fichier binaire ?)") from exc

    return {"chemin": affiche, "texte": texte, "octets": len(brut)}
