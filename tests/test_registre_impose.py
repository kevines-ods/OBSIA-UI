"""Le schéma de réponse imposé au fournisseur `openai_compat`.

Mesuré le 2026-11-20 sur llama-swap (`pc/qwen3.8-27b`) : `response_format`
en `json_schema` strict garantit la forme d'une réponse, mais avec des outils
offerts dans le même appel la grammaire est refusée (400) ; avec
`tool_choice: none`, elle passe.

  1. Le fournisseur `openai_compat` envoie le schéma dans `response_format`
     (json_schema strict) ; avec des outils, il en interdit l'usage
     (`tool_choice: none`). Sans schéma, la requête ne change pas.

*Les cas 2 et 3 éprouvaient la boucle d'équipe, retirée en O0 (2026-12-22).
Le schéma imposé reste : le cycle de l'orchestrateur (O4b) s'en sert ; ses cas
sont dans `cas_orchestrateur.py`.*

Usage : python3 tests/test_registre_impose.py
"""

import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

#: Un schéma strict quelconque : le fournisseur le transmet tel quel.
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["messages"],
    "properties": {"messages": {"type": "array", "items": {"type": "string"}}},
}

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def impose(corps):
    """Le schéma que porte `corps`, ou None."""
    format_ = corps.get("response_format") or {}
    if format_.get("type") != "json_schema":
        return None
    return (format_.get("json_schema") or {}).get("schema")


def fournisseur(port):
    import fake_openai
    from obsia_ui.providers.openai_compat import OpenAICompatProvider

    base = f"http://127.0.0.1:{port}/v1"
    outils = [{"type": "function", "function": {"name": "lire", "parameters": {"type": "object"}}}]

    fake_openai.CORPS.clear()
    list(OpenAICompatProvider(base, "bonne-cle", "test-model", format_reponse=SCHEMA)
         .repondre("système", "registre ?"))
    corps = fake_openai.CORPS[-1]
    format_ = corps.get("response_format") or {}
    verifier("1. le schéma part dans response_format, json_schema",
             format_.get("type") == "json_schema" and impose(corps) == SCHEMA, f"{format_}")
    verifier("1. json_schema strict et nommé",
             format_.get("json_schema", {}).get("strict") is True
             and bool(format_.get("json_schema", {}).get("name")), f"{format_}")
    verifier("1. sans outils, pas de tool_choice", "tool_choice" not in corps, f"{corps.get('tool_choice')}")

    list(OpenAICompatProvider(base, "bonne-cle", "test-model", format_reponse=SCHEMA)
         .repondre("système", "registre ?", outils=outils))
    corps = fake_openai.CORPS[-1]
    verifier("1. avec des outils, leur usage est interdit (tool_choice: none)",
             corps.get("tool_choice") == "none" and impose(corps) == SCHEMA,
             f"{corps.get('tool_choice')} {corps.get('response_format')}")

    list(OpenAICompatProvider(base, "bonne-cle", "test-model").repondre("système", "bonjour", outils=outils))
    corps = fake_openai.CORPS[-1]
    verifier("1. sans schéma, ni response_format ni tool_choice",
             "response_format" not in corps and "tool_choice" not in corps, f"{corps}")


def main():
    import fake_openai
    serveur_openai, port = fake_openai.demarrer()
    try:
        fournisseur(port)
        import cas_orchestrateur
        cas_orchestrateur.lancer(verifier)
    finally:
        serveur_openai.shutdown()
        serveur_openai.server_close()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
