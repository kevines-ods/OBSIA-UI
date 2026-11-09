"""Vérification de la Phase 24, tranche E6 (docs/PLAN.md) : le fournisseur
par défaut à la création d'une session sans version est `openai_compat`
(llama-swap), pas `ollama` (US-72).

  1. Côté serveur : POST /sessions sans `fournisseur` → la session créée
     porte `fournisseur == "openai_compat"`.
  2. Côté serveur : POST /sessions avec `fournisseur: "ollama"` explicite →
     refusé en le disant (Ollama retiré, phase 27, US-80).
  3. Côté serveur : POST /sessions avec `fournisseur: "acp"` explicite →
     la session porte `fournisseur == "acp"` (idem).
  4. Côté serveur : une session créée via une version garde l'outil de la
     version (le changement ne touche que la création sans version).
  5. Côté page : le sélecteur « nouveau-fournisseur » présélectionne
     « API compatible OpenAI » (l'option `openai_compat` est sélectionnée
     par défaut dans le HTML).
  6. Aller-retour réel : une session créée sans fournisseur ni modèle part
     sur llama-swap, découvre le modèle via GET /models, et répond au premier
     tour (critère 3 de la tranche E6).
  7. Falsifiabilité : si le serveur retombait sur un autre défaut, le test 1
     tomberait.

Usage : python3 tests/test_fournisseur_par_defaut.py
"""

import contextlib
import io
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

import fake_openai  # noqa: E402
import secrets_de_test  # noqa: E402

# Depuis la règle §4, une clé de fournisseur s'écrit dans le fichier chiffré du
# service : ce décor pose un faux sops et le témoin dans un dossier temporaire.
DECOR = secrets_de_test.pose()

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


def attendre_tour_termine(base: str, id_session: str, jeton: str, delai: float = 5.0) -> dict:
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if etat.get("tours") and etat["tours"][-1].get("termine"):
            return etat
        time.sleep(0.1)
    raise TimeoutError("le tour ne s'est jamais terminé")


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 24 E6.
read_only: false
---

# assistant de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e6-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    # Un faux serveur OpenAI compatible, pour que la session créée sans
    # fournisseur explicite puisse tourner (le test ne lance pas de tour,
    # mais le serveur doit pouvoir construire le fournisseur).
    serveur_openai, port_openai = fake_openai.demarrer()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_openai}"
    # Le faux serveur openai attend « Bearer bonne-cle » (fake_openai.py).
    os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    try:
        # --- 1. sans fournisseur explicite : openai_compat -------------------
        code, session = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant"},
        )
        verifier(
            "1. POST /sessions sans fournisseur → la session porte openai_compat (US-72)",
            code == 201 and session.get("fournisseur") == "openai_compat",
            f"reçu {code}, fournisseur={session.get('fournisseur')!r}",
        )
        id_session_defaut = session.get("id", "")

        # --- 6. aller-retour réel sur llama-swap (critère 3 de la tranche) ----
        # La session créée sans fournisseur ni modèle part sur openai_compat ;
        # au premier tour, le serveur découvre le modèle via GET /models du
        # relais, puis répond. C'est le chemin exact du critère 3.
        code, _ = requete(
            "POST", f"{base}/sessions/{id_session_defaut}/tours", jeton,
            {"instruction": "Bonjour"},
        )
        etat = attendre_tour_termine(base, id_session_defaut, jeton)
        dernier = etat["tours"][-1] if etat.get("tours") else {}
        verifier(
            "6. la session par défaut part sur llama-swap et répond au premier tour",
            # fake_openai rejoue ce scénario pour « test-model » (phase 27).
            dernier.get("reponse") == "J'ai trouvé la note et je la complète."
            and dernier.get("erreur") is None
            and etat.get("modele") == "test-model",
            f"réponse={dernier.get('reponse')!r}, erreur={dernier.get('erreur')!r}, "
            f"modèle={etat.get('modele')!r}",
        )

        # --- 2. fournisseur explicite « ollama » : refusé (US-80) ------------
        code, session = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant", "fournisseur": "ollama", "modele": "test-model"},
        )
        verifier(
            "2. POST /sessions avec fournisseur=ollama explicite → refusé, en le disant (US-80)",
            code == 400 and "Ollama" in (session or {}).get("erreur", ""),
            f"reçu {code}, {session!r}",
        )

        # --- 3. fournisseur explicite « acp » : tenu -------------------------
        code, session = requete(
            "POST", f"{base}/sessions", jeton,
            {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
        )
        verifier(
            "3. POST /sessions avec fournisseur=acp explicite → la session porte acp",
            code == 201 and session.get("fournisseur") == "acp",
            f"reçu {code}, fournisseur={session.get('fournisseur')!r}",
        )

        # --- 4. une version garde son outil propre ---------------------------
        # La version porte un fournisseur enregistré — délibérément différent du
        # défaut (openai_compat) : si la branche version était cassée et
        # retombait sur le défaut, la session porterait openai_compat et le test
        # tomberait. C'est la falsifiabilité du critère 5 du PLAN. (Ollama tenait
        # ce rôle jusqu'à son retrait, phase 27.)
        code, enregistre = requete(
            "POST", f"{base}/fournisseurs", jeton,
            {"nom": "Relais d'essai", "adresse": f"http://127.0.0.1:{port_openai}", "cle": "bonne-cle-assez-longue"},
        )
        outil_enregistre = "enregistre:" + (enregistre or {}).get("id", "")
        code, rep = requete(
            "POST", f"{base}/versions", jeton,
            {"nom": "assistant (enregistré)", "agent": "assistant",
             "outil": outil_enregistre, "modele": "test-model"},
        )
        verifier("4. une version se crée sur un fournisseur enregistré", code == 201, f"reçu {code} {rep!r}")
        id_version = rep.get("id", "")
        code, session = requete(
            "POST", f"{base}/sessions", jeton,
            {"version": id_version},
        )
        verifier(
            "4. une session créée via une version garde l'outil de la version (pas le défaut)",
            code == 201 and session.get("fournisseur") == outil_enregistre
            and bool(session.get("version")),
            f"reçu {code}, fournisseur={session.get('fournisseur')!r}, "
            f"version={session.get('version')!r}",
        )

        # --- 5. la page présélectionne « API compatible OpenAI » --------------
        req = urllib.request.Request(
            f"{base}/", method="GET",
            headers={"Authorization": f"Bearer {jeton}"},
        )
        with urllib.request.urlopen(req, timeout=5) as rep:
            code = rep.status
            page = rep.read().decode("utf-8")
        # Le HTML contient le sélecteur ; on vérifie que l'option openai_compat
        # est marquée selected (présélectionnée).
        verifier(
            "5. la page présélectionne « API compatible OpenAI » dans le sélecteur",
            code == 200 and 'value="openai_compat" selected' in page.replace("\n", " "),
            f"reçu {code}",
        )

    finally:
        srv.shutdown()
        srv.server_close()
        serveur_openai.shutdown()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    try:
        issue = main()
    finally:
        DECOR.retirer()
    sys.exit(1 if ECHECS else (issue or 0))
