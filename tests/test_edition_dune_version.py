"""Vérification de la Phase 24, tranche E2 (docs/PLAN.md) : le panneau
Agents se restructure (US-66, US-67).

Côté serveur, la tranche E2 ajoute une route d'**édition** complète d'une
version : `POST /versions/<id>/edition` met à jour le nom, l'agent de base,
l'outil, le modèle et le droit d'écrire, en une seule écriture — le formulaire
d'édition de la page en a besoin (un clic sur un nom ouvre son édition,
pré-remplie). L'agent et l'outil sont vérifiés comme à la création.

  1. Éditer une version répond 200 et met à jour nom, agent, outil, modèle,
     ecrire — l'identifiant est gardé.
  2. L'édition conserve ce qu'elle ne touche pas : `effort`, `mcp`,
     `mcp_disparus`.
  3. Éditer vers un nom déjà pris est refusé (400).
  4. Éditer une version inconnue répond 404.
  5. Éditer avec un agent absent du coffre est refusé (400).
  6. Éditer avec un outil inconnu est refusé (400).
  7. Éditer sans nom est refusé (400).
  8. L'édition ne touche aucun fichier du coffre.
  9. Falsifiabilité : chaque refus ci-dessus tombe si on retire la garde
     qu'il nomme (commentaire en regard de chaque vérification).

Usage : python3 tests/test_edition_dune_version.py
"""

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def empreinte(dossier: str) -> str:
    """L'empreinte de tout le coffre : chemins et contenus."""
    h = hashlib.sha256()
    for racine, dossiers, fichiers in sorted(os.walk(dossier)):
        dossiers.sort()
        for nom in sorted(fichiers):
            chemin = os.path.join(racine, nom)
            h.update(os.path.relpath(chemin, dossier).encode())
            with open(chemin, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


AGENT_MD = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test pour la phase 24 E2.
read_only: false
---

# {nom} de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e2-")
    dossier_donnees = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e2-donnees-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "contradicteur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = dossier_donnees

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    chemin_versions = os.path.join(dossier_donnees, "versions.json")

    def lire_versions() -> list[dict]:
        with open(chemin_versions, encoding="utf-8") as f:
            return json.load(f)["versions"]

    try:
        empreinte_avant = empreinte(dossier_temp)

        # --- Deux versions de départ --------------------------------------
        code, v1 = requete("POST", f"{base}/versions", jeton, {
            "nom": "assistant (un)", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("créer une première version répond 201", code == 201 and v1.get("id"),
                 f"reçu {code}")
        code, v2 = requete("POST", f"{base}/versions", jeton, {
            "nom": "assistant (deux)", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("créer une seconde version répond 201", code == 201 and v2.get("id"),
                 f"reçu {code}")
        id1, id2 = v1["id"], v2["id"]

        # Un réglage antérieur à conserver : effort + mcp écrits tels quels
        # dans le fichier (le MCP exige un pont ACP à la coche ; ici on pose
        # l'état, l'édition ne doit pas le perdre).
        with open(chemin_versions, encoding="utf-8") as f:
            brut = json.load(f)
        for v in brut["versions"]:
            if v["id"] == id1:
                v["effort"] = "faible"
                v["mcp"] = ["coffre-parent"]
                v["mcp_disparus"] = [{"nom": "vieux", "raison": "test"}]
        with open(chemin_versions, "w", encoding="utf-8") as f:
            json.dump(brut, f)

        # --- 1. Éditer : nom, agent, outil, modèle, ecrire ----------------
        # Falsifiabilité : sans la route `edition`, ce POST répond 404.
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "assistant (édité)", "agent": "contradicteur",
            "outil": "openai_compat", "modele": "gpt-test", "ecrire": True,
        })
        verifier(
            "1. éditer une version répond 200 et met à jour ses cinq champs",
            code == 200
            and rep.get("id") == id1
            and rep.get("nom") == "assistant (édité)"
            and rep.get("agent") == "contradicteur"
            and rep.get("outil") == "openai_compat"
            and rep.get("modele") == "gpt-test"
            and rep.get("ecrire") is True,
            f"reçu {code}, {rep}",
        )

        # --- 2. L'édition conserve effort, mcp, mcp_disparus --------------
        conserve = next((v for v in lire_versions() if v["id"] == id1), {})
        verifier(
            "2. l'édition conserve effort, mcp et mcp_disparus",
            conserve.get("effort") == "faible"
            and conserve.get("mcp") == ["coffre-parent"]
            and conserve.get("mcp_disparus") == [{"nom": "vieux", "raison": "test"}],
            f"effort={conserve.get('effort')!r}, mcp={conserve.get('mcp')!r}",
        )

        # --- 3. Nom déjà pris ----------------------------------------------
        # Falsifiabilité : sans la vérification d'unicité (sauf soi), 200.
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "assistant (deux)", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("3. éditer vers un nom déjà pris est refusé (400)",
                 code == 400 and rep.get("erreur"), f"reçu {code}, {rep}")
        # Le même nom sur soi-même est accepté (édition sans renommage).
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "assistant (édité)", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("3b. éditer en gardant son propre nom est accepté (200)",
                 code == 200, f"reçu {code}, {rep}")

        # --- 4. Version inconnue -------------------------------------------
        # Falsifiabilité : sans le 404, un identifiant inventé serait accepté.
        code, rep = requete("POST", f"{base}/versions/inconnu/edition", jeton, {
            "nom": "assistant (inconnu)", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("4. éditer une version inconnue répond 404",
                 code == 404, f"reçu {code}, {rep}")

        # --- 5. Agent absent du coffre -------------------------------------
        # Falsifiabilité : sans la lecture de l'agent, 200.
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "assistant (fantome)", "agent": "fantome",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("5. éditer avec un agent absent du coffre est refusé (400)",
                 code == 400 and rep.get("erreur"), f"reçu {code}, {rep}")

        # --- 6. Outil inconnu ----------------------------------------------
        # Falsifiabilité : sans `_outil_valide`, 200.
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "assistant (outil)", "agent": "assistant",
            "outil": "outil-fantome", "modele": "", "ecrire": False,
        })
        verifier("6. éditer avec un outil inconnu est refusé (400)",
                 code == 400 and rep.get("erreur"), f"reçu {code}, {rep}")

        # --- 7. Sans nom ----------------------------------------------------
        # Falsifiabilité : sans la validation du nom, 200.
        code, rep = requete("POST", f"{base}/versions/{id1}/edition", jeton, {
            "nom": "  ", "agent": "assistant",
            "outil": "openai_compat", "modele": "", "ecrire": False,
        })
        verifier("7. éditer sans nom est refusé (400)",
                 code == 400 and rep.get("erreur"), f"reçu {code}, {rep}")

        # --- 8. Le coffre n'est pas touché ----------------------------------
        verifier("8. l'édition ne touche aucun fichier du coffre",
                 empreinte(dossier_temp) == empreinte_avant)

        # --- 9. Le réglage vit dans le dossier de données -------------------
        verifier("9. le réglage vit dans le dossier de données (versions.json)",
                 os.path.isfile(chemin_versions))

    finally:
        srv.shutdown()
        srv.server_close()
        import shutil
        shutil.rmtree(dossier_donnees, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Phase 24 E2 (serveur) : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
