"""M1b-1 — le registre de progression d'un tour d'équipe.

Le skill `orchestration-equipe` (OBSIA) dit la règle et publie le schéma JSON
du registre, cinq clés `{"reason", "answer"}`. L'interface le **charge** depuis
le coffre à chaque usage : aucune copie des clés ici (garde-fou 5 — une seule
source, le protocole dit la règle, le harness applique).

Le validateur est écrit à la main pour le sous-ensemble de JSON Schema que ce
schéma emploie (`type` objet/chaîne/booléen, `required`, `properties`,
`additionalProperties: false`, `$ref` local) : `requirements.txt` reste à un
paquet. Un mot-clé hors de ce sous-ensemble est **refusé** — valider moins que
le schéma ne le demande serait un vert qui ment.

Ce module ne connaît ni la session ni le gestionnaire : il lit un fichier,
un texte, un dict. C'est ce qui le rend mesurable seul.
"""

import json
import os
import re

#: Où le skill publie le schéma, relatif au coffre parent.
CHEMIN_SCHEMA = (
    "OBSIA", "IA", "skills", "orchestration-equipe", "references", "registre-de-progression.json"
)

#: Mots-clés d'annotation : sans effet sur la validation.
_ANNOTATIONS = {"$schema", "$id", "title", "description", "$comment", "$defs"}
#: Mots-clés que le validateur applique.
_APPLIQUES = {"type", "required", "properties", "additionalProperties", "$ref"}

_TYPES = {"object": dict, "string": str, "boolean": bool}

_MOTIF_BLOC = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)


class SchemaIntrouvable(Exception):
    """Le schéma manque, ne se lit pas, ou emploie un mot-clé non pris en charge."""


class RegistreInvalide(ValueError):
    """La réponse ne porte pas de registre, ou il ne suit pas le schéma."""


def charger_schema(chemin_coffre: str) -> dict:
    chemin = os.path.join(chemin_coffre, *CHEMIN_SCHEMA)
    try:
        with open(chemin, encoding="utf-8") as f:
            schema = json.load(f)
    except OSError as exc:
        raise SchemaIntrouvable(f"schéma du registre introuvable : {chemin} ({exc.strerror})") from exc
    except json.JSONDecodeError as exc:
        raise SchemaIntrouvable(f"schéma du registre illisible : {chemin} ({exc.msg})") from exc
    if not isinstance(schema, dict):
        raise SchemaIntrouvable(f"schéma du registre illisible : {chemin} (objet attendu)")
    return schema


def extraire(texte: str) -> dict:
    """Le registre d'une réponse de modèle : **un** bloc ```json, sinon le texte entier.

    Deux blocs ou plus sont refusés : un exemple de forme suivi du vrai
    registre, ou une réponse qui se corrige, et l'on ne sait plus lequel croire.
    """
    blocs = _MOTIF_BLOC.findall(texte)
    if len(blocs) > 1:
        raise RegistreInvalide(f"la réponse porte {len(blocs)} blocs ```json : un seul registre attendu")
    brut = blocs[0] if blocs else texte.strip()
    try:
        donnee = json.loads(brut)
    except json.JSONDecodeError as exc:
        raise RegistreInvalide(f"la réponse ne contient pas de registre JSON lisible ({exc.msg})") from exc
    if not isinstance(donnee, dict):
        raise RegistreInvalide("le registre doit être un objet JSON")
    return donnee


def valider(registre: object, schema: dict) -> dict:
    """Rend `registre` s'il suit `schema` ; lève `RegistreInvalide` sinon."""
    _valider(registre, schema, schema, "registre")
    return registre


def _resoudre(noeud: dict, racine: dict) -> dict:
    ref = noeud.get("$ref")
    if ref is None:
        return noeud
    freres = set(noeud) - _ANNOTATIONS - {"$ref"}
    if freres:
        # 2020-12 les applique en plus de la cible : les ignorer validerait moins.
        raise SchemaIntrouvable(f"mots-clés à côté d'un $ref non pris en charge : {', '.join(sorted(freres))}")
    prefixe = "#/$defs/"
    if not isinstance(ref, str) or not ref.startswith(prefixe):
        raise SchemaIntrouvable(f"référence non prise en charge : {ref!r}")
    cible = racine.get("$defs", {}).get(ref[len(prefixe):])
    if not isinstance(cible, dict):
        raise SchemaIntrouvable(f"référence sans cible : {ref!r}")
    return cible


def _valider(valeur, noeud, racine, ou):
    noeud = _resoudre(noeud, racine)
    inconnus = set(noeud) - _ANNOTATIONS - _APPLIQUES
    if inconnus:
        raise SchemaIntrouvable(f"mot-clé de schéma non pris en charge : {', '.join(sorted(inconnus))}")

    attendu = noeud.get("type")
    if attendu is not None:
        if attendu not in _TYPES:
            raise SchemaIntrouvable(f"type de schéma non pris en charge : {attendu!r}")
        if not isinstance(valeur, _TYPES[attendu]):
            nom = {"object": "un objet", "string": "une chaîne", "boolean": "un booléen"}[attendu]
            raise RegistreInvalide(f"{ou} : {nom} attendu")

    if not isinstance(valeur, dict):
        return
    for cle in noeud.get("required", []):
        if cle not in valeur:
            raise RegistreInvalide(f"{ou} : clé « {cle} » manquante")
    proprietes = noeud.get("properties", {})
    if "additionalProperties" in noeud and noeud["additionalProperties"] is not False:
        raise SchemaIntrouvable("additionalProperties pris en charge seulement à false")
    if noeud.get("additionalProperties") is False:
        for cle in valeur:
            if cle not in proprietes:
                raise RegistreInvalide(f"{ou} : clé « {cle} » inattendue")
    for cle, sous in proprietes.items():
        if cle in valeur:
            _valider(valeur[cle], sous, racine, f"{ou}.{cle}")


def compteur(precedent: int, registre: dict) -> int:
    """Compteur de blocage (skill, §6) : +1 sans progrès ou en boucle, −1 sinon, plancher 0.

    `registre` est un registre déjà passé par `valider`.
    """
    bloque = not registre["progres"]["answer"] or registre["en_boucle"]["answer"]
    return precedent + 1 if bloque else max(0, precedent - 1)
