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
        #        migré à la lecture, persisté, et l'écriture redevient possible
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
        # MOYEN 3 (relecture #90) : la migration doit persister — le fichier
        # réécrit contient « conversations », sinon elle serait refaite à
        # chaque lecture (mutant : supprimer le _ecrire de _lire).
        with open(chemin_disposition, encoding="utf-8") as f:
            relu = _json.load(f)
        verifier(
            "4. … et la migration est persistée dans le fichier",
            relu.get("colonnes") == [["conversations", "fil"]],
            f"fichier relu : colonnes={relu.get('colonnes')!r}",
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

        # --- 5. MOYEN 1 (relecture #90) : les copies propres d'avant E4
        #        sont migrées aussi ------------------------------------------
        # Il faut un vrai chantier dans le coffre (0-PROJETS/<projet>/carnets/
        # avec frontmatter statut: en cours et agent:) pour que la cible soit
        # résolue par le serveur.
        dossier_carnets = os.path.join(dossier_temp, "0-PROJETS", "mon-projet", "carnets")
        os.makedirs(dossier_carnets, exist_ok=True)
        with open(os.path.join(dossier_carnets, "mon-carnet.md"), "w", encoding="utf-8") as f:
            f.write("---\nstatut: en cours\nagent: assistant\nprojet: Mon projet\n---\n\n# Mon carnet\n")
        with open(chemin_disposition, "w", encoding="utf-8") as f:
            _json.dump({
                "preset": "deux-fil-large",
                "colonnes": [["conversations"], ["fil"]],
                "propres": {
                    "chantier:0-PROJETS/mon-projet/carnets/mon-carnet.md": {
                        "preset": "une-colonne-fil-seul",
                        "colonnes": [["fil"]],
                    },
                },
            }, f)
        # GET /disposition?cible=... doit rendre la copie migrée (conversations
        # ajouté), pas retomber sur le défaut avec une alerte.
        code, rep = requete("GET", f"{base}/disposition?cible=chantier:0-PROJETS/mon-projet/carnets/mon-carnet.md", jeton)
        verifier(
            "5. une copie propre d'avant E4 est migrée aussi (relecture #90, MOYEN 1)",
            code == 200 and rep.get("colonnes") == [["conversations", "fil"]]
            and rep.get("propre") is True and rep.get("alerte") is None,
            f"reçu {code}, colonnes={rep.get('colonnes')!r}, propre={rep.get('propre')}, alerte={rep.get('alerte')!r}",
        )

        # --- 6. MOYEN 2 (relecture #90) : la migration ne crée pas de doublon
        #        si « conversations » figurait déjà dans une autre colonne.
        #        Un fichier d'avant E4 avec conversations en colonne 2 est
        #        valide tel quel (pas de migration) ; le vrai cas est un fichier
        #        sans conversations du tout, où la migration ajoute le module
        #        en colonne 1 — on vérifie qu'il n'apparaît qu'une fois.
        with open(chemin_disposition, "w", encoding="utf-8") as f:
            _json.dump({
                "preset": "trois-egales",
                "colonnes": [["fil"], ["mcp"], ["terminal"]],
                "propres": {},
            }, f)
        code, rep = requete("GET", f"{base}/disposition", jeton)
        verifier(
            "6. la migration ajoute « conversations » une seule fois (relecture #90, MOYEN 2)",
            code == 200 and rep.get("colonnes") == [["conversations", "fil"], ["mcp"], ["terminal"]],
            f"reçu {code}, colonnes={rep.get('colonnes')!r}",
        )

        # --- 7. FAIBLE 7 (relecture #90) : un « propres » mal formé n'est pas
        #        écrasé en silence par la migration --------------------------
        with open(chemin_disposition, "w", encoding="utf-8") as f:
            _json.dump({
                "preset": "une-colonne-fil-seul",
                "colonnes": [["fil"]],
                "propres": "pas-un-objet",
            }, f)
        code, rep = requete("GET", f"{base}/disposition", jeton)
        verifier(
            "7. un « propres » mal formé reste illisible, pas écrasé (relecture #90, FAIBLE 7)",
            code == 500 and "forme attendue" in (rep.get("erreur") or ""),
            f"reçu {code}, erreur={rep.get('erreur')!r}",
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
