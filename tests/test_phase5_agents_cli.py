#!/usr/bin/env python3
"""Phase 5 — piloter un agent en ligne de commande par ACP.

Critères d'acceptation, écrits **avant** le code (`construction-dune-tranche`).

  US-31  confier une demande à un agent déjà installé et voir son résultat
         revenir comme un tour ;
  US-32  voir lesquels sont installés et lesquels manquent — et ne pas
         lancer un agent absent ;
  US-33  sans aucun agent installé, l'interface reste utilisable et une
         demande passe par le chemin direct.

Le protocole ACP n'est pas inventé : il a été **relevé sur `opencode acp` et
sur `vibe-acp`** le 2026-10-15 (sondes décrites dans `docs/ACP.md`). Le faux
agent de ce fichier parle exactement ce protocole-là.

Les ponts n'ont pas la même forme : `opencode acp` est une **sous-commande**,
`vibe-acp` est un **autre binaire**, et le pont de `claude` (`claude-agent-acp`,
nommé par le cadrage) n'est **pas installé** ici. Deux critères éprouvent ces
deux pièges : `vibe` est empoisonné dans le `PATH` de l'épreuve — si le
fournisseur lançait `vibe` au lieu de `vibe-acp`, le tour échouerait — et le
pont manquant de `claude` doit être nommé tel quel, pas confondu avec un
agent manquant.

Bibliothèque standard seule, comme le reste du dépôt.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import http.client

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ICI = os.path.dirname(os.path.abspath(__file__))
ECHECS: list[str] = []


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
    except (urllib.error.URLError, ConnectionError, http.client.HTTPException):
        # Route inconnue : le serveur ferme la connexion au lieu de répondre.
        # On le dit par un code 0 plutôt que par une trace : une suite rouge
        # doit échouer proprement et montrer ses autres critères.
        return 0, {}


def attendre_n_tours_termines(base, id_session, jeton, n, delai=8.0):
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) >= n and all(t["termine"] for t in etat["tours"]):
            return etat
        time.sleep(0.1)
    raise TimeoutError(f"moins de {n} tours terminés après {delai}s")


AGENT_ASSISTANT = """---
name: assistant
description: agent de test
read_only: false
---

Tu es l'assistant de test.
"""


def fabriquer_binaire(prefixe: str, noms: list[str]) -> str:
    """Crée un dossier de binaires contenant, pour chaque nom demandé, un
    lanceur qui exécute le faux agent ACP. Le shebang est absolu : un
    lanceur doit démarrer même quand le PATH est réduit à ce seul dossier."""
    dossier = tempfile.mkdtemp(prefix=prefixe)

    for nom in noms:
        chemin = os.path.join(dossier, nom)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(
                f"#!{sys.executable}\n"
                "import sys, runpy\n"
                f"sys.path.insert(0, {ICI!r})\n"
                "import fake_agent_acp\n"
                "fake_agent_acp.main()\n"
            )
        os.chmod(chemin, 0o755)
    return dossier


def empoisonner_binaire(dossier: str, nom: str) -> None:
    """Pose, dans `dossier`, un binaire du nom demandé qui **échoue s'il est
    lancé**. C'est le piège du cas `vibe` : l'agent s'appelle `vibe`, son pont
    s'appelle `vibe-acp`. Si le fournisseur se trompait de commande, le tour
    échouerait — le seul fait qu'il réussisse est la preuve."""
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import sys\n"
            "sys.stderr.write('empoisonné : ce binaire ne devait pas être lancé\\n')\n"
            "sys.exit(7)\n"
        )
    os.chmod(chemin, 0o755)


def fabriquer_binaire_panne(prefixe: str, panne: str) -> str:
    """Un dossier dont l'`opencode` échoue de la façon demandée.

    Le lanceur pose `FAKE_ACP_PANNE` pour lui-même : l'interface n'a pas à
    connaître ce réglage, il n'existe que pour éprouver les échecs."""
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"os.environ['FAKE_ACP_PANNE'] = {panne!r}\n"
            f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


def fabriquer_binaire_brise(prefixe: str, nom: str) -> str:
    """Un binaire qui existe et qui est exécutable, mais qui ne démarre pas :
    son interpréteur n'existe pas. `shutil.which` le trouve — c'est tout
    l'intérêt : le défaut n'apparaît qu'au lancement."""
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("#!/nexiste/pas/interprete\n")
    os.chmod(chemin, 0o755)
    return dossier


def confier_et_attendre(base, jeton, modele, instruction="dis bonjour"):
    """Confie un tour à un agent et rend ce tour — ou `None` s'il n'a jamais
    fini. Un tour qui s'éternise est un échec, pas une trace d'exécution."""
    _, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": modele},
    )
    requete("POST", f"{base}/sessions/{session['id']}/tours", jeton,
            {"instruction": instruction})
    try:
        return attendre_n_tours_termines(base, session["id"], jeton, 1, delai=6.0)["tours"][0]
    except TimeoutError:
        return None


def main() -> int:
    dossier = tempfile.mkdtemp(prefix="obsia-ui-phase5-")

    # un agent du coffre, pour porter le tour
    dossier_agents = os.path.join(dossier, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents, exist_ok=True)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_ASSISTANT)

    from tests import fake_ollama  # noqa: E402  (après le sys.path)

    serveur_ollama, port_ollama = fake_ollama.demarrer()

    chemin_avec = fabriquer_binaire("bin-avec-", ["claude", "opencode", "vibe-acp"])
    # `vibe` est là, mais empoisonné : c'est `vibe-acp` qui doit être lancé.
    empoisonner_binaire(chemin_avec, "vibe")
    chemin_sans = tempfile.mkdtemp(prefix="bin-sans-")

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier
    os.environ["OLLAMA_HOST"] = f"http://127.0.0.1:{port_ollama}"
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier, "data")
    os.environ["PATH"] = chemin_avec

    from obsia_ui import config, server  # noqa: E402

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- 1. l'interface nomme les trois agents, présents ou manquants -----
    code, corps = requete("GET", f"{base}/agents-cli", jeton)
    noms = [a["nom"] for a in corps.get("agents", [])] if code == 200 else []
    verifier("GET /agents-cli répond 200", code == 200, code)
    verifier(
        "les trois agents de ligne de commande sont nommés, dans l'ordre claude, opencode, vibe",
        noms == ["claude", "opencode", "vibe"],
        noms,
    )
    presents = {a["nom"]: a["present"] for a in corps.get("agents", [])}
    verifier(
        "les trois sont dits installés — c'est le PATH de l'épreuve qui décide (US-32)",
        presents.get("claude") is True and presents.get("opencode") is True
        and presents.get("vibe") is True,
        presents,
    )
    chemins = {a["nom"]: a["chemin"] for a in corps.get("agents", [])}
    verifier(
        "un agent présent est nommé par son chemin, et le chemin de son pont est dit aussi",
        chemins.get("opencode", "").endswith("opencode")
        and {a["nom"]: a["chemin_pont"] for a in corps.get("agents", [])}.get("vibe", "").endswith("vibe-acp"),
        chemins,
    )

    # --- 2. un tour confié à un agent CLI revient comme un tour (US-31) ---
    _, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    id_session = session["id"]
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
            {"instruction": "dis bonjour"})
    etat = attendre_n_tours_termines(base, id_session, jeton, 1)
    tour = etat["tours"][0]

    verifier(
        "un agent de ligne de commande lancé en sous-processus rend son résultat COMME UN TOUR",
        tour["termine"] and tour["erreur"] is None and tour["reponse"] == "Bonjour, c'est le faux agent.",
        {"termine": tour["termine"], "erreur": tour["erreur"], "reponse": tour["reponse"]},
    )
    verifier(
        "le raisonnement de l'agent (agent_thought_chunk) arrive comme RAISONNEMENT, pas comme réponse",
        tour["raisonnement"] == "Je réfléchis à la demande.",
        tour["raisonnement"],
    )

    # --- 2 bis. `vibe` se pilote par son PONT, pas par lui-même -----------
    # Le binaire `vibe` de ce PATH est empoisonné : il sort en erreur s'il est
    # lancé. Le tour ne peut donc réussir que si c'est bien `vibe-acp` — un
    # autre binaire — qui a été lancé.
    tour_vibe = confier_et_attendre(base, jeton, "vibe")
    verifier(
        "`vibe` est lancé par son pont `vibe-acp`, qui est un AUTRE binaire — "
        "si le fournisseur lançait `vibe`, ce tour échouerait",
        tour_vibe is not None and tour_vibe["termine"] and tour_vibe["erreur"] is None
        and tour_vibe["reponse"] == "Bonjour, c'est le faux agent.",
        tour_vibe and (tour_vibe["erreur"] or tour_vibe["reponse"]),
    )

    # --- 3. un agent absent n'est jamais lancé (US-32) -------------------
    os.environ["PATH"] = chemin_sans  # plus personne sur le PATH
    _, session_absente = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "vibe"},
    )
    id_absente = session_absente["id"]
    requete("POST", f"{base}/sessions/{id_absente}/tours", jeton,
            {"instruction": "dis bonjour"})
    etat_absente = attendre_n_tours_termines(base, id_absente, jeton, 1)
    tour_absent = etat_absente["tours"][0]
    verifier(
        "demander un agent absent échoue PROPREMENT, en nommant l'agent manquant",
        tour_absent["termine"] and tour_absent["erreur"] is not None
        and "vibe" in tour_absent["erreur"],
        tour_absent["erreur"],
    )

    # --- 4. sans aucun agent installé, l'interface reste utilisable (US-33)
    os.environ["PATH"] = chemin_sans
    code_sans, corps_sans = requete("GET", f"{base}/agents-cli", jeton)
    presents_sans = {a["nom"]: a["present"] for a in corps_sans.get("agents", [])}
    verifier(
        "sans aucun agent installé, les trois sont dits manquants (US-33)",
        code_sans == 200 and not any(presents_sans.values()),
        presents_sans,
    )

    _, session_directe = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "ollama", "modele": "test-phase5-chemin-direct"},
    )
    id_directe = session_directe["id"]
    requete("POST", f"{base}/sessions/{id_directe}/tours", jeton,
            {"instruction": "dis bonjour sans agent"})
    etat_directe = attendre_n_tours_termines(base, id_directe, jeton, 1)
    verifier(
        "sans agent installé, une demande aboutit quand même par le chemin direct (US-33)",
        etat_directe["tours"][0]["termine"] and etat_directe["tours"][0]["erreur"] is None,
        etat_directe["tours"][0]["erreur"],
    )

    # --- 5. trois états, pas deux : présent, pilotable, manquant (US-32) --
    os.environ["PATH"] = chemin_avec  # on revient aux agents installés
    _, corps_etats = requete("GET", f"{base}/agents-cli", jeton)
    etats = {a["nom"]: a for a in corps_etats.get("agents", [])}
    verifier(
        "un agent installé dont le pont manque est dit installé — pas « manquant » — "
        "et n'est jamais dit pilotable ; ceux dont le pont est là le sont (US-32)",
        etats["claude"]["present"] is True and etats["claude"]["pilotable"] is False
        and etats["opencode"]["pilotable"] is True
        and etats["vibe"]["present"] is True and etats["vibe"]["pilotable"] is True,
        {n: (a["present"], a["pilotable"]) for n, a in etats.items()},
    )
    verifier(
        "la commande qui serait lancée est dite pour les trois : `opencode acp`, "
        "`vibe-acp` — deux formes — et `claude-agent-acp`, qui manque ici",
        etats["opencode"]["commande_pont"] == ["opencode", "acp"]
        and etats["vibe"]["commande_pont"] == ["vibe-acp"]
        and etats["claude"]["commande_pont"] == ["claude-agent-acp"]
        and etats["claude"]["chemin_pont"] is None,
        {n: (a["commande_pont"], a["chemin_pont"]) for n, a in etats.items()},
    )

    tour_sans_pont = confier_et_attendre(base, jeton, "claude")
    verifier(
        "demander un agent installé dont le pont manque échoue proprement, en nommant "
        "l'agent ET le pont qui manque, sans le confondre avec un agent manquant",
        tour_sans_pont is not None and tour_sans_pont["termine"]
        and tour_sans_pont["erreur"] is not None
        and "claude" in tour_sans_pont["erreur"]
        and "claude-agent-acp" in tour_sans_pont["erreur"]
        and "installé" in tour_sans_pont["erreur"],
        tour_sans_pont and tour_sans_pont["erreur"],
    )

    # --- 6. un nom qui n'est pas des trois est refusé, en le disant ------
    tour_inconnu = confier_et_attendre(base, jeton, "gemini")
    verifier(
        "demander un agent hors des trois est refusé en le nommant, et dit lesquels existent",
        tour_inconnu is not None and tour_inconnu["termine"]
        and tour_inconnu["erreur"] is not None
        and "gemini" in tour_inconnu["erreur"] and "opencode" in tour_inconnu["erreur"],
        tour_inconnu and tour_inconnu["erreur"],
    )

    # --- 7. un agent qui meurt sans rien dire ----------------------------
    chemin_crash = fabriquer_binaire_panne("bin-crash-", "crash")
    os.environ["PATH"] = chemin_crash
    tour_crash = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "un agent qui meurt avant de répondre fait échouer le tour proprement, en le nommant, "
        "au lieu de laisser la session attendre",
        tour_crash is not None and tour_crash["termine"]
        and tour_crash["erreur"] is not None and "opencode" in tour_crash["erreur"],
        tour_crash and tour_crash["erreur"],
    )

    # --- 8. un agent qui se tait : c'est le délai qui tranche ------------
    chemin_silence = fabriquer_binaire_panne("bin-silence-", "silence")
    os.environ["PATH"] = chemin_silence
    from obsia_ui.providers import acp as module_acp  # noqa: E402

    delai_ordinaire = module_acp.DELAI_POIGNEE_DE_MAIN
    # on racourcit le délai pour cette épreuve seule : attendre la vraie valeur
    # (15 s) ne dirait rien de plus, et laisserait la suite tourner pour rien
    module_acp.DELAI_POIGNEE_DE_MAIN = 0.3
    tour_silence = confier_et_attendre(base, jeton, "opencode")
    module_acp.DELAI_POIGNEE_DE_MAIN = delai_ordinaire
    verifier(
        "un agent qui ne dit rien ne bloque pas la session : le délai est dit, l'agent est nommé",
        tour_silence is not None and tour_silence["termine"]
        and tour_silence["erreur"] is not None and "opencode" in tour_silence["erreur"],
        tour_silence and tour_silence["erreur"],
    )

    # --- 9. un agent qui répond une erreur JSON-RPC ----------------------
    dossiers_panne = []
    for panne, ou in (("poignee", "à la poignée de main"), ("erreur_tour", "au tour")):
        chemin_panne = fabriquer_binaire_panne(f"bin-{panne}-", panne)
        dossiers_panne.append(chemin_panne)
        os.environ["PATH"] = chemin_panne
        tour_panne = confier_et_attendre(base, jeton, "opencode")
        verifier(
            f"un agent qui répond une erreur {ou} échoue proprement, en le nommant",
            tour_panne is not None and tour_panne["termine"]
            and tour_panne["erreur"] is not None and "opencode" in tour_panne["erreur"],
            tour_panne and tour_panne["erreur"],
        )

    # --- 10. un agent qui rend une session sans identifiant --------------
    chemin_sans_session = fabriquer_binaire_panne("bin-sans-session-", "sans_session")
    os.environ["PATH"] = chemin_sans_session
    tour_sans_session = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "un agent qui ouvre une session sans identifiant est refusé proprement",
        tour_sans_session is not None and tour_sans_session["termine"]
        and tour_sans_session["erreur"] is not None,
        tour_sans_session and tour_sans_session["erreur"],
    )

    # --- 11. une ligne parasite ne casse pas le tour ---------------------
    chemin_bruit = fabriquer_binaire_panne("bin-bruit-", "bruit")
    os.environ["PATH"] = chemin_bruit
    tour_bruit = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "une ligne non JSON sur la sortie de l'agent ne casse pas le tour : la réponse arrive",
        tour_bruit is not None and tour_bruit["termine"] and tour_bruit["erreur"] is None
        and tour_bruit["reponse"] == "Bonjour, c'est le faux agent.",
        tour_bruit and (tour_bruit["erreur"] or tour_bruit["reponse"]),
    )

    # --- 12. l'agent pose une question : le client ne reste pas muet -------
    # `session/request_permission` est le premier cas d'une DEMANDE de l'agent
    # vers le client (elle porte `method` ET `id`). Son contenu appartient à la
    # phase 6 ; ce qui se vérifie ici, c'est le silence — et il coûtait cher :
    # l'agent attend une réponse, nous attendions le délai, puis l'erreur
    # accusait l'agent de s'être tu alors qu'il avait parlé le premier.
    chemin_permission = fabriquer_binaire_panne("bin-permission-", "permission")
    os.environ["PATH"] = chemin_permission
    tour_permission = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "un agent qui demande une permission n'est pas laissé sans réponse : le tour se termine, "
        "au lieu de finir sur un faux « l'agent n'a rien dit »",
        tour_permission is not None and tour_permission["termine"]
        and tour_permission["erreur"] is None
        and tour_permission["reponse"] == "Bonjour, c'est le faux agent.",
        tour_permission and (tour_permission["erreur"] or tour_permission["reponse"]),
    )

    # --- 13. un octet non-UTF-8 ne se lit pas « l'agent s'est arrêté » -----
    chemin_octet = fabriquer_binaire_panne("bin-octet-", "octet")
    os.environ["PATH"] = chemin_octet
    tour_octet = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "un octet non-UTF-8 dans la sortie de l'agent ne casse pas le tour",
        tour_octet is not None and tour_octet["termine"] and tour_octet["erreur"] is None
        and tour_octet["reponse"] == "Bonjour, c'est le faux agent.",
        tour_octet and (tour_octet["erreur"] or tour_octet["reponse"]),
    )

    # --- 14. un binaire présent qui ne démarre pas -----------------------
    chemin_brise = fabriquer_binaire_brise("bin-brise-", "opencode")
    os.environ["PATH"] = chemin_brise
    from obsia_ui.providers.acp import AcpProvider  # noqa: E402
    from obsia_ui.providers.base import FournisseurInjoignable  # noqa: E402

    souci_brise = None
    try:
        list(AcpProvider("opencode").repondre("tu es un test", "dis bonjour"))
    except Exception as exc:  # noqa: BLE001 — toute exception ici est l'objet du critère
        souci_brise = exc
    verifier(
        "un binaire que le PATH donne mais qui ne démarre pas devient un « injoignable » "
        "nommant l'agent, jamais un OSError brut",
        isinstance(souci_brise, FournisseurInjoignable) and "opencode" in str(souci_brise),
        f"{type(souci_brise).__name__}: {souci_brise}",
    )
    os.environ["PATH"] = chemin_avec

    serveur_ollama.shutdown()
    for d in (dossier, chemin_avec, chemin_sans, chemin_crash, chemin_silence,
              chemin_sans_session, chemin_bruit, chemin_brise,
              chemin_permission, chemin_octet, *dossiers_panne):
        shutil.rmtree(d, ignore_errors=True)

    print()
    if ECHECS:
        print(f"ÉCHEC — {len(ECHECS)} critère(s) non satisfait(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("OK — tous les critères de la phase 5 sont satisfaits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
