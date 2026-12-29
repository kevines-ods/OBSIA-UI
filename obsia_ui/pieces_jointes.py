"""Les pièces jointes (2026-12-13) : une photo, une capture ou un fichier,
joint depuis le « + » d'Envoyer.

Décisions de Kev (cadrage du 2026-12-13) :

- une **liste fermée** de types, **20 Mo** au plus par fichier ;
- le fichier est **rangé**, et son chemin ajouté au message : l'agent l'ouvre
  avec ses propres outils (l'envoi de l'image elle-même au modèle viendra
  plus tard) ;
- session de chantier : dans `PROJETS/<projet>/documents/`, créé s'il manque,
  **commité** par l'interface — ce fichier seul ; sans chantier : dans le
  dossier de données de l'interface, hors du coffre.

Le type se vérifie deux fois — l'extension **et** les premiers octets — : un
fichier ne devient pas une image parce qu'on l'a renommé `.png`.
"""

from __future__ import annotations

import io
import os
import re
import time
import unicodedata
import zipfile

TAILLE_MAX = 20 * 1024 * 1024
NOM_MAX = 80


class PieceRefusee(ValueError):
    """Un fichier refusé, avec la raison à montrer."""


def _texte(octets: bytes) -> bool:
    if b"\x00" in octets:
        return False
    try:
        octets.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def _zip_avec(octets: bytes, dossier: str) -> bool:
    """Un document Office est une archive zip qui porte son dossier propre
    (`word/` ou `xl/`) : une archive quelconque renommée ne passe pas."""
    try:
        with zipfile.ZipFile(io.BytesIO(octets)) as z:
            return any(n.startswith(dossier) for n in z.namelist())
    except zipfile.BadZipFile:
        return False


_HEIC = (b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1")

#: extension → (libellé, contrôle des octets)
TYPES = {
    ".png": ("image PNG", lambda o: o.startswith(b"\x89PNG\r\n\x1a\n")),
    ".jpg": ("image JPEG", lambda o: o.startswith(b"\xff\xd8\xff")),
    ".jpeg": ("image JPEG", lambda o: o.startswith(b"\xff\xd8\xff")),
    ".webp": ("image WebP", lambda o: o[:4] == b"RIFF" and o[8:12] == b"WEBP"),
    ".heic": ("photo HEIC", lambda o: o[4:8] == b"ftyp" and o[8:12] in _HEIC),
    ".pdf": ("PDF", lambda o: o.startswith(b"%PDF-")),
    ".txt": ("texte", _texte),
    ".md": ("Markdown", _texte),
    ".csv": ("CSV", _texte),
    ".docx": ("document Word", lambda o: _zip_avec(o, "word/")),
    ".xlsx": ("classeur Excel", lambda o: _zip_avec(o, "xl/")),
}

ACCEPTES = ", ".join(sorted({e.lstrip(".").upper() for e in TYPES}))


def verifier(nom: str, octets: bytes) -> str:
    """Rend l'extension retenue, ou lève `PieceRefusee` avec la raison."""
    extension = os.path.splitext(nom or "")[1].lower()
    if extension not in TYPES:
        raise PieceRefusee(f"Type de fichier non accepté : « {nom} ». Acceptés : {ACCEPTES}.")
    if not octets:
        raise PieceRefusee(f"« {nom} » est vide.")
    if len(octets) > TAILLE_MAX:
        raise PieceRefusee(f"« {nom} » dépasse 20 Mo.")
    libelle, controle = TYPES[extension]
    if not controle(octets):
        raise PieceRefusee(f"« {nom} » n'a pas le contenu d'un fichier {libelle} : refusé.")
    return extension


def assainir(nom: str) -> str:
    """Le nom d'origine, réduit à des caractères sûrs : sans dossier, sans
    accent, sans espace ni ponctuation douteuse, borné."""
    base, extension = os.path.splitext(os.path.basename((nom or "").replace("\\", "/")))
    base = unicodedata.normalize("NFKD", base).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-._") or "fichier"
    return base[:NOM_MAX] + extension.lower()


def dossier_de_rangement(chemin_coffre: str, dossier_donnees: str, session) -> tuple[str, bool]:
    """Où ranger, et si c'est dans le coffre. Un carnet vit sous
    `PROJETS/<projet>/carnets/` : son projet est le dossier au-dessus."""
    racine = os.path.realpath(chemin_coffre)
    if getattr(session, "chantier", ""):
        projet = os.path.dirname(os.path.join(racine, session.chantier))
        if os.path.basename(projet) == "carnets":
            projet = os.path.dirname(projet)
        projet = os.path.realpath(projet)
        if os.path.commonpath([racine, projet]) == racine and projet != racine and os.path.isdir(projet):
            return os.path.join(projet, "documents"), True
    return dossier_hors_chantier(dossier_donnees, session.id), False


def dossier_hors_chantier(dossier_donnees: str, id_session: str) -> str:
    """Celui d'une conversation sans chantier. Un agent isolé ne le lit pas : il reçoit
    une copie de ce que le message cite (`isolation.Lancement.remettre_les_pieces`)."""
    return os.path.join(os.path.realpath(dossier_donnees), "pieces-jointes", id_session)


def ranger(dossier: str, nom: str, octets: bytes) -> str:
    """Écrit le fichier sous un nom daté, sans jamais en écraser un autre
    (`O_EXCL`). Rend le chemin absolu."""
    os.makedirs(dossier, exist_ok=True)
    # Le dossier lui-même ne doit pas être un lien (relecture #328) : O_EXCL
    # protège le nom du fichier, pas le dossier qui le reçoit.
    if os.path.realpath(dossier) != os.path.normpath(os.path.abspath(dossier)):
        raise PieceRefusee("Le dossier de rangement est un lien : rien n'est écrit.")
    propre = assainir(nom)
    base, extension = os.path.splitext(propre)
    horodatage = time.strftime("%Y-%m-%d-%H%M")
    for n in range(1000):
        suffixe = f"-{n + 1}" if n else ""
        chemin = os.path.join(dossier, f"{horodatage}-{base}{suffixe}{extension}")
        try:
            fd = os.open(chemin, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        with os.fdopen(fd, "wb") as f:
            f.write(octets)
        return chemin
    raise PieceRefusee("Trop de fichiers du même nom cette minute-ci : réessayez.")
