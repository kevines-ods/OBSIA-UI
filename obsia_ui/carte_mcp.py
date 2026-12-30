"""Ce que montre la carte d'un outil MCP d'un modèle direct (P4, US-132).

La carte ne disait que le nom de l'outil : accepter un envoi, c'était accepter sans
savoir à qui ni quoi. Ici, la demande devient lisible : les champs d'un mail d'abord,
une ligne chacun, puis la demande **entière**, champs inconnus compris. Rien ici ne
décide : qui pose une carte se joue dans `niveaux`, d'après la fiche du serveur.
"""

from __future__ import annotations

import hashlib
import json

from .permissions import _INVISIBLES, COMMANDE_MONTREE

#: Les champs d'un mail qui se lisent sans déplier. Un nom absent d'ici se lit dans
#: la demande entière : la liste n'a pas à suivre le serveur.
_CHAMPS = {"to": "À", "cc": "Copie", "bcc": "Copie cachée", "subject": "Objet", "attachments": "Pièces jointes"}
_LIGNE_MAX = 300
#: Montrés d'abord dans la demande entière, quel que soit l'ordre choisi par le modèle.
_D_ABORD = (*_CHAMPS, "body", "htmlBody", "text", "html")
#: Au-delà, la carte dit combien de champs elle tait : aucun outil honnête n'en a tant.
_CHAMPS_MONTRES = 40
_LIGNES_MONTREES = 10

_ENVOIS = {"send_email": "Envoyer un mail", "reply_to_email": "Répondre à un mail",
           "reply_all": "Répondre à tous", "forward_email": "Transférer un mail",
           "send_draft": "Envoyer un brouillon"}
_BROUILLONS = {"draft_email": "Écrire un brouillon de mail", "update_draft": "Modifier un brouillon de mail"}

_MOTIFS = {"mcp_effet_externe": "cet outil agit hors de cette machine, en votre nom",
           "mcp_non_declare": "la fiche de ce serveur ne dit pas ce que fait cet outil",
           "mcp_ecriture_locale": "cet outil écrit sur cette machine"}
_CONSEQUENCES = {"mcp_effet_externe": "Un service extérieur sera modifié.",
                 "mcp_non_declare": "Je ne sais pas ce que cet outil change : ouvrez la demande avant d'accepter."}


def _visible(texte: str) -> str:
    """Un caractère invisible, ou qui retourne le sens de lecture, se voit."""
    return _INVISIBLES.sub("�", texte)


def _texte(valeur) -> str:
    return valeur if isinstance(valeur, str) else json.dumps(valeur, ensure_ascii=False, indent=1)


def _ligne(valeur) -> str:
    elements = valeur if isinstance(valeur, list) else [valeur]
    ligne = " ".join(_visible(", ".join(_texte(e) for e in elements)).split())
    if len(ligne) > _LIGNE_MAX:
        ligne = ligne[:_LIGNE_MAX] + "… (la suite est dans la demande)"
    return f"{len(elements)} : {ligne}" if len(elements) > 1 else ligne


def _couper(morceau: str, place: int) -> str:
    if len(morceau) <= place:
        return morceau
    garde = place - 60
    return f"{morceau[:garde]}\n… ({len(morceau) - garde} caractères non montrés)"


def _partager(morceaux: list[str], place: int) -> list[str]:
    """Les morceaux courts entiers, les longs coupés à parts égales : aucun n'en
    chasse un autre."""
    rendus = list(morceaux)
    for rang, i in enumerate(sorted(range(len(morceaux)), key=lambda i: len(morceaux[i]))):
        rendus[i] = _couper(morceaux[i], place // (len(morceaux) - rang))
        place -= len(rendus[i])
    return rendus


def _ranger(valeurs: dict) -> list[tuple]:
    """Les champs d'un mail d'abord, sous leur nom exact ; une variante de casse vient
    après : le modèle peut en inventer autant qu'il veut."""
    return sorted(valeurs.items(), key=lambda c: _D_ABORD.index(c[0]) if c[0] in _D_ABORD else len(_D_ABORD))


def _montrer(rangees: list[tuple]) -> tuple[str, int]:
    """La demande, et sa longueur réelle. Trop longue, elle se coupe champ par champ :
    un champ sans intérêt ne doit pas cacher le texte d'un mail (relectures de la #390)."""
    connus, autres = [], []
    for nom, valeur in rangees[:_CHAMPS_MONTRES]:
        (connus if nom in _D_ABORD else autres).append(_visible(f"{nom} :\n{_texte(valeur)}"))
    entier = "\n\n".join(connus + autres)
    if len(entier) <= COMMANDE_MONTREE:
        return entier, len(entier)
    place = COMMANDE_MONTREE - 2 * _CHAMPS_MONTRES
    # Un quart est réservé aux autres ; ce qu'ils n'emploient pas revient au mail, et l'inverse.
    connus = _partager(connus, place - sum(map(len, _partager(autres, place // 4))))
    autres = _partager(autres, place - sum(map(len, connus)))
    return "\n\n".join(connus + autres), len(entier)


def empreinte(demande: dict) -> str:
    """De quoi reconnaître la même demande, sans en garder le contenu."""
    mcp = demande.get("mcp") or {}
    quoi = [mcp.get("serveur"), mcp.get("outil"), (demande.get("toolCall") or {}).get("rawInput")]
    return hashlib.sha256(json.dumps(quoi, sort_keys=True).encode()).hexdigest()


def decrire(demande: dict, categorie: str, deja_acceptee: bool) -> dict:
    """Ce que la carte montre d'une demande qui attend un accord."""
    mcp = demande.get("mcp") or {}
    outil, valeurs = str(mcp.get("outil") or ""), (demande.get("toolCall") or {}).get("rawInput") or {}
    rangees = _ranger(valeurs)
    lignes = [{"libelle": _CHAMPS[nom.lower()], "texte": _ligne(valeur)}
              for nom, valeur in rangees if nom.lower() in _CHAMPS and valeur]
    champs = lignes[:_LIGNES_MONTREES]
    contenu, longueur = _montrer(rangees)
    if outil in _ENVOIS:
        consequences = ["Le mail part en votre nom, et un mail parti ne se rappelle pas."]
        if not any(c["libelle"] == "À" for c in champs):
            consequences.append("La demande ne nomme pas de destinataire : je ne peux pas vous dire à qui il part.")
    elif outil in _BROUILLONS:
        consequences = ["Le brouillon s'écrit dans votre boîte ; rien ne part."]
    else:
        consequences = [_CONSEQUENCES[categorie]] if categorie in _CONSEQUENCES else []
    if len(rangees) > _CHAMPS_MONTRES or len(lignes) > len(champs):
        consequences.append(f"Cette demande est anormale : elle porte {len(rangees)} champs, qui ne sont pas montrés en entier.")
    if deja_acceptee:
        consequences.append("Vous avez déjà accepté cette même demande dans cette conversation : accepter la refait.")
    geste = _ENVOIS.get(outil) or _BROUILLONS.get(outil)
    description = {"champs": champs, "contenu": contenu, "consequences": consequences,
                   "motif": _MOTIFS.get(categorie, "")}
    if geste:
        description["titre"] = f"{geste} ({mcp.get('serveur')} · {outil})"
    if longueur > COMMANDE_MONTREE:
        description["contenu_longueur"] = longueur
    return description
