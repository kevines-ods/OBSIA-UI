"""M1b-1 (boucle d'équipe) : le registre de progression.

Le skill `orchestration-equipe` porte la règle et le schéma JSON du registre
(`references/registre-de-progression.json`) ; l'interface le **charge** depuis
le coffre, jamais une copie dans son code (garde-fou 5). Module pur, sans HTTP.

  1. Schéma chargé depuis `<coffre>/OBSIA/IA/skills/orchestration-equipe/references/`.
  2. Schéma absent ou illisible : erreur nommée, jamais un registre accepté.
  3. Le JSON se lit dans une réponse de modèle (bloc ```json ou objet nu).
  4. Registre valide : accepté tel quel.
  5. Clé manquante, clé en trop, type faux, `reason` absent : refusé, avec la
     clé en cause dans le message.
  6. Les clés viennent du schéma : un schéma à une clé de plus l'exige.
  7. Un mot-clé de schéma que le validateur ne connaît pas : refus, jamais
     une validation plus lâche que le schéma.
  8. Compteur de blocage : +1 si `progres` faux ou `en_boucle` vrai, −1
     sinon, plancher 0.

Usage : python3 tests/test_registre_de_progression.py
"""

import copy
import json
import os
import sys
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import registre  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


# La forme du schéma publié par le skill (OBSIA #258) ; le test l'écrit dans
# un coffre jetable : la CI n'a pas de coffre.
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Registre de progression d'un tour d'équipe (orchestration-equipe)",
    "type": "object",
    "additionalProperties": False,
    "required": ["demande_satisfaite", "en_boucle", "progres", "prochain_membre", "consigne"],
    "$defs": {
        "booleen": {
            "type": "object", "additionalProperties": False, "required": ["reason", "answer"],
            "properties": {"reason": {"type": "string"}, "answer": {"type": "boolean"}},
        },
        "texte": {
            "type": "object", "additionalProperties": False, "required": ["reason", "answer"],
            "properties": {"reason": {"type": "string"}, "answer": {"type": "string"}},
        },
    },
    "properties": {
        "demande_satisfaite": {"$ref": "#/$defs/booleen"},
        "en_boucle": {"$ref": "#/$defs/booleen"},
        "progres": {"$ref": "#/$defs/booleen"},
        "prochain_membre": {"$ref": "#/$defs/texte"},
        "consigne": {"$ref": "#/$defs/texte"},
    },
}


def coffre_avec(schema_texte):
    coffre = tempfile.mkdtemp(prefix="registre-")
    if schema_texte is not None:
        dossier = os.path.join(coffre, *registre.CHEMIN_SCHEMA[:-1])
        os.makedirs(dossier)
        with open(os.path.join(dossier, registre.CHEMIN_SCHEMA[-1]), "w", encoding="utf-8") as f:
            f.write(schema_texte)
    return coffre


def registre_valide(progres=True, en_boucle=False):
    return {
        "demande_satisfaite": {"reason": "pas encore", "answer": False},
        "en_boucle": {"reason": "non", "answer": en_boucle},
        "progres": {"reason": "oui", "answer": progres},
        "prochain_membre": {"reason": "il code", "answer": "batisseur"},
        "consigne": {"reason": "suite du plan", "answer": "écrire le test"},
    }


def refuse(nom, donnee, schema, attendu_dans_message):
    try:
        registre.valider(donnee, schema)
    except registre.RegistreInvalide as exc:
        verifier(nom, attendu_dans_message in str(exc), f"message : {exc}")
        return
    verifier(nom, False, "accepté")


def main() -> int:
    # 1. chargement
    coffre = coffre_avec(json.dumps(SCHEMA))
    schema = registre.charger_schema(coffre)
    verifier("1. schéma chargé depuis le coffre", schema == SCHEMA)
    verifier(
        "1. chemin = OBSIA/IA/skills/orchestration-equipe/references/registre-de-progression.json",
        registre.CHEMIN_SCHEMA == (
            "OBSIA", "IA", "skills", "orchestration-equipe", "references", "registre-de-progression.json"
        ),
    )

    # 2. absent / illisible
    for nom, texte in (("absent", None), ("illisible", "{pas du json"), ("pas un objet", "[1, 2]")):
        try:
            registre.charger_schema(coffre_avec(texte))
            verifier(f"2. schéma {nom} : erreur nommée", False, "aucune erreur")
        except registre.SchemaIntrouvable:
            verifier(f"2. schéma {nom} : erreur nommée", True)

    # 3. extraction
    donnee = registre_valide()
    en_bloc = "Voici le registre :\n```json\n" + json.dumps(donnee) + "\n```\nfin"
    verifier("3. bloc ```json lu", registre.extraire(en_bloc) == donnee)
    verifier("3. objet nu lu", registre.extraire("  " + json.dumps(donnee) + "\n") == donnee)
    for nom, texte in (("prose", "je pense que c'est fini"), ("JSON cassé", '```json\n{"a": \n```'), ("liste", "[1]")):
        try:
            registre.extraire(texte)
            verifier(f"3. {nom} : refusé", False, "accepté")
        except registre.RegistreInvalide:
            verifier(f"3. {nom} : refusé", True)

    deux = "```json\n" + json.dumps(registre_valide()) + "\n```\npuis\n```json\n" + json.dumps(donnee) + "\n```"
    try:
        registre.extraire(deux)
        verifier("3. deux blocs ```json : refusé (lequel croire ?)", False, "accepté")
    except registre.RegistreInvalide:
        verifier("3. deux blocs ```json : refusé (lequel croire ?)", True)

    # 4. valide
    verifier("4. registre valide accepté", registre.valider(registre_valide(), schema) == registre_valide())

    # 5. refus, clé en cause nommée
    manque = registre_valide()
    del manque["consigne"]
    refuse("5. clé manquante", manque, schema, "consigne")
    trop = registre_valide()
    trop["budget"] = {"reason": "x", "answer": "y"}
    refuse("5. clé en trop", trop, schema, "budget")
    faux = registre_valide()
    faux["progres"]["answer"] = "oui"
    refuse("5. type faux (answer chaîne au lieu de booléen)", faux, schema, "progres")
    sans_raison = registre_valide()
    del sans_raison["en_boucle"]["reason"]
    refuse("5. reason absent", sans_raison, schema, "en_boucle")
    refuse("5. pas un objet", ["x"], schema, "objet")
    entier = registre_valide()
    entier["demande_satisfaite"]["answer"] = 1
    refuse("5. 1 n'est pas un booléen", entier, schema, "demande_satisfaite")

    # 6. clés lues dans le schéma
    elargi = copy.deepcopy(SCHEMA)
    elargi["required"].append("budget")
    elargi["properties"]["budget"] = {"$ref": "#/$defs/texte"}
    refuse("6. une clé requise de plus dans le schéma est exigée", registre_valide(), elargi, "budget")

    # 7. mot-clé inconnu
    inconnu = copy.deepcopy(SCHEMA)
    inconnu["$defs"]["texte"]["properties"]["answer"]["maxLength"] = 10
    try:
        registre.valider(registre_valide(), inconnu)
        verifier("7. mot-clé non pris en charge : refus", False, "accepté")
    except registre.SchemaIntrouvable as exc:
        verifier("7. mot-clé non pris en charge : refus", "maxLength" in str(exc), f"message : {exc}")

    for nom, modif in (
        ("additionalProperties: true", lambda sc: sc.__setitem__("additionalProperties", True)),
        ("additionalProperties sous-schéma", lambda sc: sc.__setitem__("additionalProperties", {"type": "string"})),
        ("frère d'un $ref", lambda sc: sc["properties"]["consigne"].__setitem__("required", ["reason"])),
    ):
        relache = copy.deepcopy(SCHEMA)
        modif(relache)
        try:
            registre.valider(registre_valide(), relache)
            verifier(f"7. {nom} : refus", False, "accepté")
        except registre.SchemaIntrouvable:
            verifier(f"7. {nom} : refus", True)

    # 8. compteur
    verifier("8. progrès : 2 → 1", registre.compteur(2, registre_valide()) == 1)
    verifier("8. plancher 0", registre.compteur(0, registre_valide()) == 0)
    verifier("8. pas de progrès : +1", registre.compteur(1, registre_valide(progres=False)) == 2)
    verifier("8. en boucle : +1", registre.compteur(0, registre_valide(en_boucle=True)) == 1)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
