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

Chercher dans le contenu (`chercher`, T4-1, 2026-11-08) suit les mêmes trois
invariants : départ résolu par `resoudre`, liens jamais suivis vers un dossier,
fichiers hors du coffre ou illisibles écartés sans bruit — une recherche ne
s'arrête pas sur un fichier qu'on ne sait pas lire, elle ne le compte pas.

Ce que ce module ne fait pas : deviner un encodage,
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
    def __init__(self, chemin: str) -> None:
        # Le plafond se tient **à la lecture**, donc la taille exacte n'est pas
        # connue au moment du refus : on sait seulement qu'il est dépassé. Le dire
        # ainsi reste vrai ; annoncer un chiffre demanderait une seconde mesure —
        # précisément celle dont on ne veut plus dépendre (relecture de la PR #43).
        super().__init__(
            chemin,
            f"trop gros pour être ouvert ici : plus de {TAILLE_MAX} octets, plafond {TAILLE_MAX}",
        )


class RechercheInvalide(ValueError):
    """Une recherche qu'on ne lance pas : la raison dit quoi corriger."""


class RequeteTropCourte(RechercheInvalide):
    pass


class LimiteInvalide(RechercheInvalide):
    pass


#: Au-delà, une réponse se compte en mégaoctets (relecture T4-1 : 8,6 Mo pour
#: limite=1000000) ; personne ne lit 200 extraits d'une traite.
LIMITE_MAX = 200
#: Jamais parcourus par la recherche, quel que soit le choix d'affichage des
#: dossiers en point : l'historique Git n'est pas le contenu du coffre.
DOSSIERS_EXCLUS_DE_LA_RECHERCHE = (".git",)


#: En dessous, une recherche rend presque tout le coffre : on la refuse.
RECHERCHE_MIN = 2
#: Ce qu'on parcourt : les notes. Le reste du coffre (code, médias) n'est pas
#: ce qu'on cherche, et le parcourir ferait manquer la promesse des 2 s.
EXTENSIONS_CHERCHEES = (".md", ".txt")
#: Longueur d'un extrait, centré sur la première occurrence de la ligne.
LONGUEUR_EXTRAIT = 160


class PasDuTexte(RefusCoffre):
    def __init__(self, chemin: str, raison: str = "ce n'est pas du texte UTF-8") -> None:
        super().__init__(chemin, raison)


def _est_dedans(racine_reelle: str, reel: str) -> bool:
    """La cible est-elle la racine, ou sous elle ?

    Écrit une seule fois pour être appliqué partout de la même façon : deux
    copies de cette règle divergeraient à la première retouche, et on aurait des
    chemins qu'on ouvre et qu'on ne liste pas (relecture de la PR #43, point (b)).
    `startswith(racine + os.sep)` est ce qui refuse le faux positif du préfixe :
    `/coffre-voleur` commence par `/coffre`, mais pas par `/coffre/`.
    """
    return reel == racine_reelle or reel.startswith(racine_reelle + os.sep)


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
    if not _est_dedans(racine_reelle, reel):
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
            if not _est_dedans(racine_reelle, reel_enfant):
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

    # Le plafond se tient **à la lecture**, pas sur une taille demandée avant :
    # un fichier qui grossit entre le `getsize` et le `read()` passait le refus et
    # partait en entier — la promesse « 2 Mio » était alors rompue sans refus
    # nommé. On lit donc un octet de plus que le plafond : c'est la seule mesure
    # dont on soit sûr, celle du contenu qu'on a réellement en main.
    try:
        with open(reel, "rb") as fichier:
            brut = fichier.read(TAILLE_MAX + 1)
    except OSError as exc:
        raise Absent(affiche) from exc
    if len(brut) > TAILLE_MAX:
        raise TropGros(affiche)

    try:
        texte = brut.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PasDuTexte(affiche, "ce n'est pas du texte UTF-8 (fichier binaire ?)") from exc

    return {"chemin": affiche, "texte": texte, "octets": len(brut)}


def _extrait(ligne: str, position: int) -> str:
    ligne = ligne.strip()
    if len(ligne) <= LONGUEUR_EXTRAIT:
        return ligne
    debut = max(0, min(position - LONGUEUR_EXTRAIT // 2, len(ligne) - LONGUEUR_EXTRAIT))
    return ("…" if debut else "") + ligne[debut:debut + LONGUEUR_EXTRAIT] + ("…" if debut + LONGUEUR_EXTRAIT < len(ligne) else "")


def chercher(racine: str, q, limite: int = 20, chemin: str = "") -> dict:
    """Les lignes des notes du coffre qui contiennent `q`, sans tenir compte de
    la casse : `{"resultats": [{"chemin", "ligne", "extrait"}], "total", "tronque",
    "portee"}` — `portee` nomme les extensions parcourues.

    `total` compte toutes les lignes trouvées ; `resultats` s'arrête à
    `limite`, et `tronque` le dit. Zéro résultat n'est pas une erreur.
    """
    if not isinstance(q, str) or len(q.strip()) < RECHERCHE_MIN:
        raise RequeteTropCourte(f"la recherche demande au moins {RECHERCHE_MIN} caractères")
    if not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAX:
        raise LimiteInvalide(f"la limite doit être un nombre entier de 1 à {LIMITE_MAX}")
    aiguille = q.strip().casefold()
    racine_reelle = _racine_reelle(racine)
    depart = resoudre(racine, chemin)
    if not os.path.exists(depart):
        raise Absent(_affiche(racine_reelle, chemin))
    if not os.path.isdir(depart):
        raise PasUnDossier(_affiche(racine_reelle, chemin))
    resultats, total = [], 0
    for dossier, sous_dossiers, fichiers in os.walk(depart):
        # Ordre stable, dossiers masqués écartés ; `os.walk` ne suit pas les
        # liens vers un dossier (followlinks=False) : un lien qui sort ne se
        # parcourt pas.
        sous_dossiers[:] = sorted(
            d for d in sous_dossiers
            if d not in DOSSIERS_EXCLUS_DE_LA_RECHERCHE and not d.startswith(PREFIXE_MASQUE)
        )
        for nom in sorted(fichiers):
            if nom.startswith(PREFIXE_MASQUE) or not nom.lower().endswith(EXTENSIONS_CHERCHEES):
                continue
            reel = os.path.realpath(os.path.join(dossier, nom))
            if not _est_dedans(racine_reelle, reel) or not os.path.isfile(reel):
                continue
            try:
                with open(reel, "rb") as f:
                    brut = f.read(TAILLE_MAX + 1)
                if len(brut) > TAILLE_MAX:
                    continue
                texte = brut.decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if "\x00" in texte:
                continue
            relatif = os.path.relpath(os.path.join(dossier, nom), racine_reelle).replace(os.sep, "/")
            for numero, ligne in enumerate(texte.splitlines(), start=1):
                position = ligne.casefold().find(aiguille)
                if position < 0:
                    continue
                total += 1
                if len(resultats) < limite:
                    resultats.append({"chemin": relatif, "ligne": numero, "extrait": _extrait(ligne, position)})
    # `portee` dit où l'on a cherché : moins large que `GET /coffre`, qui lit
    # tout texte — l'appelant peut dire « je n'ai cherché que dans les notes ».
    return {"resultats": resultats, "total": total, "tronque": total > len(resultats),
            "portee": [e.lstrip(".") for e in EXTENSIONS_CHERCHEES]}
