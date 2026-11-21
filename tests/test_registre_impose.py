"""M3 (essai réel) : le schéma du registre imposé au gestionnaire.

Mesuré le 2026-11-20 sur llama-swap (`pc/qwen3.8-27b`) : `response_format`
en `json_schema` strict garantit la forme du registre, mais avec des outils
offerts dans le même appel la grammaire est refusée (400) ; avec
`tool_choice: none`, elle passe.

  1. Le fournisseur `openai_compat` envoie le schéma dans `response_format`
     (json_schema strict) ; avec des outils, il en interdit l'usage
     (`tool_choice: none`). Sans schéma, la requête ne change pas.
  2. Dans une boucle, les tours du gestionnaire qui rendent un registre
     portent le schéma — après l'approbation du plan, après le compte rendu
     d'un membre, à la seconde demande ; le plan et le tour du membre, non.
  3. Essai réel du 2026-11-20 : outils interdits, le gestionnaire ne peut
     pas faire les étapes que le plan lui confie (skill : « ce qui relève de
     lui, il le fait »). Avant chaque registre — sauf la seconde demande —,
     il a donc un tour de travail libre : sans schéma, outils permis, sans
     ligne de tour au carnet.

Usage : python3 tests/test_registre_impose.py
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

from test_boucle_plan import AGENT, CARNET, CARNET_TEXTE, attendre, requete  # noqa: E402
from test_boucle_moteur import reponse as registre_json  # noqa: E402
from test_registre_de_progression import SCHEMA  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


EQUIPE = """---
nom: impose
chantier: {carnet}
agents:
  - assistant | openai_compat | gest-impose | gestionnaire
  - visionnaire | openai_compat | membre-impose | relecteur
---
Une équipe de test.
"""

REPONSES = []


def _sequence_scriptee():
    texte = REPONSES.pop(0) if REPONSES else "plus rien de prévu"
    return [{"choices": [{"delta": {"content": texte}}]}]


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


def boucle(port, coffre, donnees, racine):
    import fake_openai
    fake_openai.SCENARIOS["gest-impose"] = _sequence_scriptee
    REPONSES[:] = [
        "1. [visionnaire] relire -> un avis",
        "rien à faire de mon côté",
        registre_json(membre="visionnaire", consigne="relis le cadrage"),
        "j'ai relu l'avis",
        "pas de registre ici",
        registre_json(satisfaite=True, membre="", consigne=""),
    ]
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        fake_openai.CORPS.clear()
        _, s = requete("POST", f"{base}/sessions", {"equipe": "impose"})
        sid = s["id"]
        requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "cadrer"})
        verifier("plan en revue", attendre(
            lambda: (requete("GET", f"{base}/sessions/{sid}")[1].get("boucle") or {}).get("phase") == "revue"))
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("la boucle finit", attendre(
            lambda: (requete("GET", f"{base}/sessions/{sid}")[1].get("boucle") or {}).get("phase") == "finie"),
            f"{requete('GET', f'{base}/sessions/{sid}')[1].get('boucle')}")
        vus = [(c.get("model"), impose(c) is not None) for c in fake_openai.CORPS]
        verifier("2-3. plan libre ; travail libre puis registre imposé après l'approbation ; "
                 "membre libre ; travail libre puis registre imposé après le membre ; "
                 "seconde demande imposée, sans travail",
                 vus == [("gest-impose", False), ("gest-impose", False), ("gest-impose", True),
                         ("membre-impose", False), ("gest-impose", False), ("gest-impose", True),
                         ("gest-impose", True)], f"{vus}")
        verifier("2. le schéma imposé est celui du coffre",
                 all(impose(c) == SCHEMA for c in fake_openai.CORPS if impose(c) is not None))
        if len(fake_openai.CORPS) == 7:
            plan, travaux = fake_openai.CORPS[0], (fake_openai.CORPS[1], fake_openai.CORPS[4])
            verifier("3. le tour de travail garde les outils du gestionnaire, sans tool_choice",
                     all(("tools" in c) == ("tools" in plan) and "tool_choice" not in c for c in travaux),
                     f"{[sorted(c) for c in travaux]}")
            verifier("3. le tour de travail ne demande pas de registre",
                     all("Rends le registre" not in json.dumps(c["messages"][-1], ensure_ascii=False)
                         for c in travaux), f"{[c['messages'][-1] for c in travaux]}")
        lignes = (requete("GET", f"{base}/sessions/{sid}")[1].get("boucle") or {}).get("lignes")
        verifier("3. pas de ligne de tour pour un tour de travail : registre, membre, "
                 "registre invalide, seconde demande", lignes == 4, f"{lignes}")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        os.environ.clear()
        os.environ.update(avant)


def main():
    import fake_openai
    from obsia_ui import registre
    racine = tempfile.mkdtemp(prefix="obsia-registre-impose-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, *registre.CHEMIN_SCHEMA[:-1]))
    with open(os.path.join(coffre, *registre.CHEMIN_SCHEMA), "w") as f:
        json.dump(SCHEMA, f)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    equipes = os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(equipes)
    os.makedirs(os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "carnets"))
    os.makedirs(os.path.join(coffre, "_MAINTENANCE"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, CARNET), "w") as f:
        f.write(CARNET_TEXTE)
    for nom in ("assistant", "visionnaire"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(AGENT.format(nom=nom))
    with open(os.path.join(equipes, "impose.md"), "w") as f:
        f.write(EQUIPE.format(carnet=CARNET))
    for commande in (["init", "-q", "-b", "main"], ["config", "user.name", "essai"],
                     ["config", "user.email", "essai@exemple.invalid"], ["add", "-A"], ["commit", "-qm", "départ"]):
        subprocess.run(["git", "-C", coffre, *commande], capture_output=True)
    serveur_openai, port = fake_openai.demarrer()
    try:
        fournisseur(port)
        boucle(port, coffre, donnees, racine)
    finally:
        serveur_openai.shutdown()
        serveur_openai.server_close()
        # Le coffre jetable part avec le test : les restes des suites ont
        # saturé les inodes de /tmp le 2026-11-20.
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
