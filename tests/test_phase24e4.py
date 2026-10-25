"""Vérification de la Phase 24, tranche E4 (docs/PLAN.md) : le module
Conversations est rétractable et obligatoire (US-69, US-70).

Côté serveur, la tranche E4 rend le module « conversations » obligatoire :
une disposition sans lui est refusée, comme le fil.

  1. Une disposition sans « conversations » est refusée (comme sans « fil »).
  2. Une disposition avec « conversations » et « fil » est acceptée.
  3. Falsifiabilité : si le serveur acceptait une disposition sans
     « conversations », le test 1 tomberait.

Usage : python3 tests/test_phase24e4.py
"""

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


AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 24 E4.
read_only: false
---

# assistant de test
"""


def main() -> int:
    dossier_temp = tempfile.mkdtemp(prefix="obsia-ui-test-phase24e4-")
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")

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
        # --- 1. Une disposition sans « conversations » est refusée ----------
        code, rep = requete(
            "POST", f"{base}/disposition", jeton,
            {"preset": "deux-fil-large", "colonnes": [[], ["fil"]]},
        )
        verifier(
            "1. une disposition sans « conversations » est refusée (US-70)",
            code == 400 and "conversations" in (rep.get("erreur") or "").lower(),
            f"reçu {code}, erreur={rep.get('erreur')!r}",
        )

        # --- 2. Une disposition avec « conversations » et « fil » est acceptée
        code, rep = requete(
            "POST", f"{base}/disposition", jeton,
            {"preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]},
        )
        verifier(
            "2. une disposition avec « conversations » et « fil » est acceptée",
            code == 200,
            f"reçu {code}, réponse={rep}",
        )

        # --- 3. Une disposition sans « fil » reste refusée (inchangé) -------
        code, rep = requete(
            "POST", f"{base}/disposition", jeton,
            {"preset": "deux-fil-large", "colonnes": [["conversations"], []]},
        )
        verifier(
            "3. une disposition sans « fil » reste refusée (inchangé)",
            code == 400 and "fil" in (rep.get("erreur") or "").lower(),
            f"reçu {code}, erreur={rep.get('erreur')!r}",
        )

        # --- 4. Migration : un fichier d'avant E4 (sans conversations) est
        #        migré à la lecture, et l'écriture redevient possible --------
        # On écrit un fichier de disposition d'avant E4 (preset une-colonne-fil-seul
        # avec [["fil"]], sans conversations) directement dans le dossier de données.
        import json as _json
        chemin_disposition = os.path.join(dossier_temp, "data", "disposition.json")
        os.makedirs(os.path.dirname(chemin_disposition), exist_ok=True)
        with open(chemin_disposition, "w", encoding="utf-8") as f:
            _json.dump({"preset": "une-colonne-fil-seul", "colonnes": [["fil"]], "propres": {}}, f)
        # GET /disposition doit réussir (migration à la lecture) et rendre
        # « conversations » ajouté en tête de la première colonne.
        code, rep = requete("GET", f"{base}/disposition", jeton)
        verifier(
            "4. un fichier d'avant E4 (sans conversations) est migré à la lecture",
            code == 200 and rep.get("colonnes") == [["conversations", "fil"]],
            f"reçu {code}, colonnes={rep.get('colonnes')!r}",
        )
        # L'écriture redevient possible : POST /disposition doit réussir.
        code, rep = requete(
            "POST", f"{base}/disposition", jeton,
            {"preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]},
        )
        verifier(
            "4. … et l'écriture redevient possible après migration",
            code == 200,
            f"reçu {code}, réponse={rep}",
        )

    finally:
        srv.shutdown()
        srv.server_close()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
