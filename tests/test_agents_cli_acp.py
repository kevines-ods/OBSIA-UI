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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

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


def fabriquer_interpreteur_lent(
    prefixe: str, agents: list[str], nom_interpreteur: str, retard: float
) -> str:
    """Un dossier où les `agents` sont des lanceurs ordinaires et où
    `nom_interpreteur` **dort** avant de parler ACP.

    C'est le premier lancement d'un pont pris à la demande : il télécharge
    avant de dire un mot. La question que ce dossier pose est donc : ce temps
    est-il pris pour un silence ?"""
    dossier = fabriquer_binaire(prefixe, agents)
    chemin = os.path.join(dossier, nom_interpreteur)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import sys, time\n"
            f"time.sleep({retard!r})\n"
            f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


def fabriquer_interpreteur_bavard(prefixe: str, agents: list[str], nom: str) -> str:
    """Un dossier où `nom` **échoue en s'expliquant** : il écrit son vrai motif
    sur sa sortie d'erreur, puis s'arrête sans avoir dit un mot d'ACP.

    C'est la panne la plus trompeuse qui soit, parce que du point de vue du
    dialogue elle ressemble exactement à un agent muet. La raison n'existe que
    sur la sortie d'erreur — `npm error ENOTFOUND` quand le registre est
    injoignable. La jeter, c'est accuser l'agent d'un silence qui est en fait
    une erreur réseau : la faute déjà corrigée deux fois dans ce module."""
    dossier = fabriquer_binaire(prefixe, agents)
    chemin = os.path.join(dossier, nom)
    motif = "npm error ENOTFOUND registry.npmjs.org"
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import sys\n"
            f"sys.stderr.write({motif!r} + '\\n')\n"
            "sys.exit(1)\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


def attendre_permission(base, jeton, id_session, index=0, delai=10.0):
    """Attend que le tour `index` porte sa demande de permission (phase 6).

    Depuis que l'écriture appartient à l'agent, un tour qui veut écrire attend
    une décision humaine : il ne se termine plus tout seul.
    """
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) > index and etat["tours"][index]["permission"]:
            return etat
        time.sleep(0.1)
    return None


def attendre_tour_termine(base, jeton, id_session, index=0, delai=10.0):
    """Attend qu'un tour précis se termine, et le rend."""
    fin = time.time() + delai
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
        if len(etat["tours"]) > index and etat["tours"][index]["termine"]:
            return etat["tours"][index]
        time.sleep(0.1)
    return None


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

    from tests import fake_openai  # noqa: E402  (après le sys.path)

    serveur_ollama, port_ollama = fake_openai.demarrer()

    chemin_avec = fabriquer_binaire("bin-avec-", ["claude", "opencode", "vibe-acp"])
    # `vibe` est là, mais empoisonné : c'est `vibe-acp` qui doit être lancé.
    empoisonner_binaire(chemin_avec, "vibe")
    chemin_sans = tempfile.mkdtemp(prefix="bin-sans-")

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier
    os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{port_ollama}"; os.environ["OBSIA_UI_OPENAI_API_KEY"] = "bonne-cle"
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
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-phase5-chemin-direct"},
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

    # --- 8bis. et il dit **où regarder** --------------------------------
    # Le délai est le seul échec de la poignée de main qui **ressemble** à une
    # absence d'installation : la détection a dit « pilotable » sur la seule
    # présence du fichier, et pour `opencode` ce fichier est un binaire dont
    # « acp » est une **sous-commande**.
    #
    # Ce n'est pas le binaire qui ne connaît pas sa sous-commande — celui-là
    # **sort**, et le critère 8 le montre arrêté. C'est le pont qui **démarre et
    # se tait** : attente d'authentification, initialisation sans fin. Rien n'y
    # distingue encore un agent qui ne sait pas faire d'un agent qui n'est pas
    # installé, et c'est donc là que le mot manquait.
    #
    # L'assertion porte sur **le mot exact**, pas sur « il y a bien un message » :
    # c'est ce mot qui manquait, et c'est lui qui distingue ce critère du
    # précédent — le critère 8 passe sur les deux codes, celui-ci non.
    verifier(
        "ce même échec dit **où regarder** : le pont d'`opencode` est une "
        "sous-commande du binaire, ce que la détection ne peut pas voir",
        tour_silence is not None and tour_silence["erreur"] is not None
        and "sous-commande du même binaire" in tour_silence["erreur"],
        tour_silence and tour_silence["erreur"],
    )

    # --- 8ter. un sous-agent en vie ne rachète pas le silence du pont -----
    # Relecture #130. Jusqu'ici, `attente_externe` (branché sur
    # `Pupitre.occupe_pour`) excusait le silence du pont tant qu'une carte de
    # sous-agent vivait : on repartait pour un tour de `DELAI_REPONSE` au lieu
    # de conclure. C'était juste quand l'appel **bloquait** en attendant la
    # décision (l'agent se taisait parce qu'il attendait la personne). Depuis
    # T2 l'appel rend un accusé et le travail se poursuit en arrière-plan :
    # cette attente n'existe plus, donc le silence n'est plus excusé par rien —
    # et la tolérance ne servait plus qu'à faire tourner la boucle jusqu'à
    # 4 h sur un pont mort, sans message.
    #
    # On pose ici la condition exacte que la tolérance lisait : une carte de
    # sous-agent **vivante** pour la session du tour. La session est donc créée
    # ici, pour en connaître l'identifiant, et la carte y est ouverte pour de
    # vrai (`Pupitre.ouvrir`) avant que le tour ne parte.
    chemin_muet_tour = fabriquer_binaire_panne("bin-muet-tour-", "muet_tour")
    delai_reponse_ordinaire = module_acp.DELAI_REPONSE
    os.environ["PATH"] = chemin_muet_tour
    _, session_muette = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    carte_vivante = srv.dependances.pupitre.ouvrir(session_muette["id"])
    requete("POST", f"{base}/sessions/{session_muette['id']}/tours", jeton,
            {"instruction": "dis bonjour"})
    # même raison que pour la poignée de main : attendre les vraies 300 s ne
    # dirait rien de plus
    module_acp.DELAI_REPONSE = 0.4
    try:
        tour_muet_tour = attendre_n_tours_termines(
            base, session_muette["id"], jeton, 1, delai=6.0)["tours"][0]
    except TimeoutError:
        tour_muet_tour = None
    finally:
        module_acp.DELAI_REPONSE = delai_reponse_ordinaire
        srv.dependances.pupitre.fermer(carte_vivante)
    verifier(
        "un pont qui se tait pendant le tour échoue même quand une carte de "
        "sous-agent vit : le silence n'est plus excusé",
        tour_muet_tour is not None and tour_muet_tour["termine"]
        and tour_muet_tour["erreur"] is not None
        and "opencode" in tour_muet_tour["erreur"],
        tour_muet_tour and tour_muet_tour["erreur"],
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

    # --- 12. l'agent pose une question : elle arrive à l'écran -------------
    # `session/request_permission` est le premier cas d'une DEMANDE de l'agent
    # vers le client (elle porte `method` ET `id`). Le silence coûtait cher :
    # l'agent attend une réponse, nous attendions le délai, puis l'erreur
    # accusait l'agent de s'être tu alors qu'il avait parlé le premier.
    #
    # Depuis la phase 6, la question ne se contente pas d'être « traitée » : elle
    # est **transmise** à l'écran, et le tour attend un humain. Le critère suit
    # donc la question jusqu'au bout — affichée, tranchée, puis le tour reprend.
    chemin_permission = fabriquer_binaire_panne("bin-permission-", "permission")
    os.environ["PATH"] = chemin_permission
    _, session_perm = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    id_perm = session_perm["id"]
    requete("POST", f"{base}/sessions/{id_perm}/tours", jeton, {"instruction": "fais une pause"})
    etat_perm = attendre_permission(base, jeton, id_perm, 0)
    verifier(
        "une demande de l'agent n'est pas laissée sans réponse : elle est TRANSMISE à l'écran, "
        "en attente de la décision d'un humain",
        etat_perm is not None
        and etat_perm["tours"][0]["permission"]["statut"] == "en_attente",
        etat_perm and etat_perm["tours"][0]["permission"],
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_perm}/permission", jeton,
        {"id": etat_perm["tours"][0]["permission"]["id"], "accepte": False},
    )
    verifier("l'utilisateur peut trancher la question posée par l'agent (200)", code == 200, code)
    tour_permission = attendre_tour_termine(base, jeton, id_perm, 0)
    verifier(
        "une fois la décision prise, le tour se termine normalement — et l'absence de réponse "
        "n'est plus prise pour un agent muet",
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

    # --- 15. le pont de `claude` pris À LA DEMANDE par son interpréteur ----
    # `claude-agent-acp` n'est pas là, mais `npx` oui : le pont vient au
    # premier tour. C'est la route d'aioncore — personne n'écrit d'adaptateur.
    # Et `claude` lui-même est **empoisonné** : présent, exécutable, et il
    # échoue s'il est lancé. Si les deux noms restaient des lanceurs valides,
    # le tour réussirait aussi bien en lançant `claude` directement, et le
    # critère ne prouverait pas ce que son nom dit — c'est le défaut relevé
    # en relecture, corrigé en reprenant la recette du critère 16.
    from obsia_ui import agents_cli  # noqa: E402

    chemin_a_la_demande = fabriquer_binaire("bin-a-la-demande-", ["npx"])
    empoisonner_binaire(chemin_a_la_demande, "claude")
    os.environ["PATH"] = chemin_a_la_demande
    _, corps_demande = requete("GET", f"{base}/agents-cli", jeton)
    claude_demande = {a["nom"]: a for a in corps_demande.get("agents", [])}["claude"]
    verifier(
        "un agent dont le pont n'est pas installé mais dont l'interpréteur est là "
        "est dit PILOTABLE — le pont se prend à la demande, rien à installer (US-32)",
        claude_demande["present"] is True and claude_demande["pilotable"] is True
        and claude_demande["mode_pont"] == "à la demande"
        and claude_demande["chemin_pont"] is None,
        {k: claude_demande[k] for k in ("present", "pilotable", "mode_pont", "chemin_pont")},
    )
    verifier(
        "la commande qui serait lancée est celle de l'interpréteur, le paquet nommé "
        "et la version ÉPINGLÉE — jamais `latest`, qu'on ne choisirait pas",
        claude_demande["commande_lancee"][0].endswith("npx")
        and claude_demande["commande_lancee"][1:]
        == ["-y", f"@agentclientprotocol/claude-agent-acp@{agents_cli.VERSION_PONT_CLAUDE}"]
        and "latest" not in " ".join(claude_demande["commande_lancee"])
        and agents_cli.VERSION_PONT_CLAUDE != "latest",
        claude_demande["commande_lancee"],
    )
    verifier(
        "quand le pont se prend à la demande, il n'y a plus rien à obtenir : "
        "`obtention` se tait, puisqu'un « installe-le » serait un mensonge (US-32)",
        claude_demande["obtention"] is None,
        claude_demande["obtention"],
    )
    tour_a_la_demande = confier_et_attendre(base, jeton, "claude")
    verifier(
        "`claude` se pilote sans que son PONT soit installé : le tour est celui de "
        "l'interpréteur — `claude` est empoisonné sur ce PATH, donc sa réussite "
        "exclut qu'il ait été lancé lui-même pour parler ACP",
        tour_a_la_demande is not None and tour_a_la_demande["termine"]
        and tour_a_la_demande["erreur"] is None
        and tour_a_la_demande["reponse"] == "Bonjour, c'est le faux agent.",
        tour_a_la_demande and (tour_a_la_demande["erreur"] or tour_a_la_demande["reponse"]),
    )

    # --- 15bis. le contenu d'un morceau peut être une LISTE de blocs -------
    # Forme **réelle** d'un vrai `claude`, et autorisée par le protocole : le
    # client ne connaissait que le bloc unique, et l'`AttributeError` qui
    # s'ensuivait mourait **dans le fil du tour** — le tour ne revenait jamais
    # et rien ne le disait. C'est ce chemin-là qui a été trouvé en lançant
    # l'agent pour de bon, pas en relisant le code.
    chemin_liste = fabriquer_binaire_panne("bin-contenu-liste-", "contenu_liste")
    os.rename(os.path.join(chemin_liste, "opencode"),
              os.path.join(chemin_liste, "npx"))
    empoisonner_binaire(chemin_liste, "claude")
    os.environ["PATH"] = chemin_liste
    tour_liste = confier_et_attendre(base, jeton, "claude")
    verifier(
        "un morceau dont le `content` est une **liste** de blocs ne fait pas "
        "tomber le tour : le texte arrive, et le bloc qui n'est pas du texte est "
        "laissé de côté au lieu d'emporter le tour",
        tour_liste is not None and tour_liste["termine"]
        and tour_liste["erreur"] is None
        and tour_liste["reponse"] == "Bonjour, c'est le faux agent.",
        tour_liste and (tour_liste["erreur"] or tour_liste["reponse"]),
    )

    # --- 15ter. un tour revient TOUJOURS : le filet du fil de travail -------
    # Le fil qui porte un tour est un démon : personne ne l'attend, et une
    # exception qu'on ne rattrape pas le tue en silence. Le tour reste alors
    # « en cours » pour toujours, sans erreur à montrer — c'est exactement ce
    # qui est arrivé, et l'attente n'avait plus de fin. On éprouve le filet
    # lui-même, avec une panne qui n'a rien d'un agent.
    from obsia_ui.providers.base import Morceau  # noqa: E402
    # Le fournisseur se construit dans le paquet `gestionnaire` : c'est son
    # module qu'on remplace, pas `server` qui ne fait plus que le réexporter.
    from obsia_ui.gestionnaire import commun  # noqa: E402

    class FournisseurQuiCasse:
        def repondre(self, prompt_systeme, instruction):
            yield Morceau(type="reponse", texte="début de réponse")
            raise ValueError("panne inattendue, qui n'est pas une panne d'agent")

    construire_origine = commun._construire_fournisseur
    commun._construire_fournisseur = lambda *a, **k: FournisseurQuiCasse()
    try:
        tour_casse = confier_et_attendre(base, jeton, "opencode")
    finally:
        commun._construire_fournisseur = construire_origine
    verifier(
        "un tour dont le fil meurt d'une exception inattendue **revient** quand "
        "même, avec une erreur qui dit d'où ça vient — jamais une attente sans fin "
        "et sans explication",
        tour_casse is not None and tour_casse["termine"]
        and tour_casse["erreur"] is not None
        and "ValueError" in tour_casse["erreur"],
        tour_casse and (tour_casse["erreur"] or tour_casse["reponse"]),
    )

    # --- 15quater. un `params` qui n'est pas un objet ne casse rien --------
    # Le garde `isinstance` était posé sur `update`, pas sur `params`. Un
    # message dont `params` est une **liste** — forme que rien n'interdit, et
    # qu'aucun faux agent ne produisait — levait donc un `AttributeError`
    # **avant** le garde. Le filet du tour rattrapait bien la panne, mais il
    # rendait « le tour s'est interrompu côté interface » au lieu de lire ce
    # qui était lisible : la docstring promettait plus que le code ne faisait.
    # Même famille que 15bis, un étage au-dessus.
    params_tordus = [["pas un objet", "du tout"], "une chaîne", 7, None]
    surprises = []
    for tordu in params_tordus:
        try:
            morceau_tordu = AcpProvider._morceau({"method": "session/update", "params": tordu})
        except Exception as exc:  # noqa: BLE001 — c'est précisément ce qu'on interdit
            surprises.append(f"{tordu!r} → {type(exc).__name__}")
            continue
        if morceau_tordu is not None:
            surprises.append(f"{tordu!r} → {morceau_tordu!r}")
    verifier(
        "un `params` qui n'est pas un objet se laisse de côté comme les autres "
        "formes inconnues, au lieu de lever et d'emporter le tour",
        surprises == [],
        surprises,
    )
    morceau_valide = AcpProvider._morceau(
        {
            "method": "session/update",
            "params": {
                "update": {
                    "sessionUpdate": "agent_message_chunk",
                    "content": [
                        {"type": "text", "text": "Bonjour"},
                        {"type": "image", "data": "…"},
                    ],
                }
            },
        }
    )
    verifier(
        "et le garde ne mange pas la forme normale : un `params` objet rend "
        "toujours son morceau, contenu en liste compris",
        morceau_valide is not None and morceau_valide.texte == "Bonjour",
        morceau_valide and (morceau_valide.texte, morceau_valide.type),
    )

    # --- 16. le pont installé gagne sur le repli ---------------------------
    # `claude-agent-acp` est là et `npx` est empoisonné : si le repli était
    # pris, le tour échouerait. Le succès est la preuve de la priorité.
    chemin_local = fabriquer_binaire("bin-local-", ["claude", "claude-agent-acp"])
    empoisonner_binaire(chemin_local, "npx")
    os.environ["PATH"] = chemin_local
    _, corps_local = requete("GET", f"{base}/agents-cli", jeton)
    claude_local = {a["nom"]: a for a in corps_local.get("agents", [])}["claude"]
    verifier(
        "quand le pont est installé il est dit « installé », et c'est lui qui serait lancé — "
        "le repli est un secours, jamais un détour",
        claude_local["mode_pont"] == "installé"
        and claude_local["chemin_pont"].endswith("claude-agent-acp")
        and claude_local["commande_lancee"][0].endswith("claude-agent-acp"),
        {k: claude_local[k] for k in ("mode_pont", "chemin_pont", "commande_lancee")},
    )
    tour_local = confier_et_attendre(base, jeton, "claude")
    verifier(
        "et le tour passe bien par lui : `npx` est empoisonné sur ce PATH, "
        "donc un tour réussi exclut le repli",
        tour_local is not None and tour_local["termine"] and tour_local["erreur"] is None,
        tour_local and (tour_local["erreur"] or tour_local["reponse"]),
    )

    # --- 17. ni pont ni interpréteur : le cul-de-sac est dit comme tel -----
    chemin_cul_de_sac = fabriquer_binaire("bin-cul-de-sac-", ["claude"])
    os.environ["PATH"] = chemin_cul_de_sac
    _, corps_cul = requete("GET", f"{base}/agents-cli", jeton)
    etats_cul = {a["nom"]: a for a in corps_cul.get("agents", [])}
    verifier(
        "sans pont ET sans interpréteur : installé, non pilotable, mode nul, "
        "et `obtention` dit comment l'installer — le cul-de-sac s'explique (US-32)",
        etats_cul["claude"]["present"] is True and etats_cul["claude"]["pilotable"] is False
        and etats_cul["claude"]["mode_pont"] is None
        and etats_cul["claude"]["obtention"] is not None
        and "claude-agent-acp" in etats_cul["claude"]["obtention"],
        {k: etats_cul["claude"][k] for k in ("present", "pilotable", "mode_pont", "obtention")},
    )
    verifier(
        "le repli ne fabrique pas un agent : `opencode` reste MANQUANT, sans pont à prendre",
        etats_cul["opencode"]["present"] is False and etats_cul["opencode"]["pilotable"] is False
        and etats_cul["opencode"]["mode_pont"] is None,
        {k: etats_cul["opencode"][k] for k in ("present", "pilotable", "mode_pont")},
    )

    # --- 18. constater n'est pas lancer : la détection ne tire rien --------
    # `npx` est empoisonné : s'il était lancé — même pour un `--version` — la
    # détection échouerait au lieu de répondre. Elle répond, et c'est tout.
    chemin_sec = fabriquer_binaire("bin-sec-", ["claude"])
    empoisonner_binaire(chemin_sec, "npx")
    os.environ["PATH"] = chemin_sec
    _, corps_sec = requete("GET", f"{base}/agents-cli", jeton)
    claude_sec = {a["nom"]: a for a in corps_sec.get("agents", [])}["claude"]
    verifier(
        "la détection ne lance jamais l'interpréteur : `npx` empoisonné et la réponse "
        "est la même — pilotable à la demande, aucun effet de bord, rien de téléchargé",
        claude_sec["mode_pont"] == "à la demande" and claude_sec["pilotable"] is True,
        {k: claude_sec[k] for k in ("mode_pont", "pilotable")},
    )

    # --- 19. la poignée de main d'un pont à la demande n'est pas un silence -
    # Le premier lancement télécharge : 9,6 s mesurés le 2026-10-15. Ici le
    # faux interpréteur dort 1,2 s, alors que le délai ORDINAIRE est réduit à
    # 0,3 s pour cette épreuve seule : le tour ne peut passer que si le pont
    # pris à la demande a droit à son propre délai.
    chemin_lent = fabriquer_interpreteur_lent("bin-lent-", ["claude"], "npx", retard=1.2)
    os.environ["PATH"] = chemin_lent
    delai_ordinaire_pont = module_acp.DELAI_POIGNEE_DE_MAIN
    module_acp.DELAI_POIGNEE_DE_MAIN = 0.3
    tour_lent = confier_et_attendre(base, jeton, "claude")
    module_acp.DELAI_POIGNEE_DE_MAIN = delai_ordinaire_pont
    verifier(
        "un pont pris à la demande a le droit d'être lent : le temps du "
        "téléchargement n'est pas un silence, et l'erreur ne doit pas accuser l'agent",
        tour_lent is not None and tour_lent["termine"] and tour_lent["erreur"] is None,
        tour_lent and (tour_lent["erreur"] or tour_lent["reponse"]),
    )

    # --- 20. le repli ne déborde pas sur les autres agents -----------------
    verifier(
        "seuls les ponts qui ne sont pas là ont un repli : `opencode` (sous-commande) "
        "et `vibe` (autre binaire, installé) n'en déclarent aucun",
        agents_cli.PONT_ACP["opencode"].replis == ()
        and agents_cli.PONT_ACP["vibe"].replis == ()
        and len(agents_cli.PONT_ACP["claude"].replis) > 0,
        {n: len(p.replis) for n, p in agents_cli.PONT_ACP.items()},
    )

    # --- 21. la limite du pont en sous-commande est dite, pas cachée --------
    # `opencode acp` : le pont est une sous-commande du **même** binaire que
    # l'agent, donc `shutil.which` cherche deux fois le même mot et « installé,
    # pont absent » est un état que la détection **ne peut pas** produire — là
    # où elle le produit très bien pour `vibe` et `claude`. Le premier endroit
    # où l'absence de la sous-commande peut se voir est la poignée de main :
    # alors elle le dit, au lieu de laisser chercher.
    chemin_sous_commande = fabriquer_binaire_panne("bin-sous-commande-", "poignee")
    os.environ["PATH"] = chemin_sous_commande
    _, corps_sous_commande = requete("GET", f"{base}/agents-cli", jeton)
    etats_sous = {a["nom"]: a for a in corps_sous_commande.get("agents", [])}
    verifier(
        "pour `opencode`, le pont étant une sous-commande du même binaire, la "
        "détection dit « pilotable » sans pouvoir voir que la sous-commande manque "
        "— limite connue, gelée ici pour qu'elle ne se découvre pas par surprise",
        etats_sous["opencode"]["pilotable"] is True
        and etats_sous["opencode"]["chemin_pont"] == etats_sous["opencode"]["chemin"],
        {k: etats_sous["opencode"][k] for k in ("pilotable", "chemin", "chemin_pont")},
    )
    tour_sous_commande = confier_et_attendre(base, jeton, "opencode")
    verifier(
        "et l'échec de poignée de main le dit : il nomme la sous-commande et la "
        "raison pour laquelle la détection n'a pas pu la voir",
        tour_sous_commande is not None and tour_sous_commande["termine"]
        and tour_sous_commande["erreur"] is not None
        and "sous-commande" in tour_sous_commande["erreur"]
        and "opencode acp" in tour_sous_commande["erreur"],
        tour_sous_commande and tour_sous_commande["erreur"],
    )

    # --- 22. la sortie d'erreur du pont est gardée, pas jetée --------------
    # Le cas qui trompe : le pont meurt sans avoir parlé ACP, et sa **raison**
    # n'existe que sur sa sortie d'erreur. Si on la jette, l'échec se lit
    # « l'agent n'a rien dit » — un mensonge, et le même que celui corrigé deux
    # fois ailleurs. Ici le motif est une erreur réseau : le tour doit le dire.
    chemin_bavard = fabriquer_interpreteur_bavard("bin-bavard-", ["claude"], "npx")
    os.environ["PATH"] = chemin_bavard
    tour_bavard = confier_et_attendre(base, jeton, "claude")
    verifier(
        "quand un pont pris à la demande échoue, sa sortie d'erreur est citée : "
        "l'échec dit la vraie raison (ici l'erreur réseau) au lieu d'accuser "
        "l'agent d'un silence qui n'est pas le sien",
        tour_bavard is not None and tour_bavard["termine"]
        and tour_bavard["erreur"] is not None
        and "ENOTFOUND" in tour_bavard["erreur"]
        and "sortie d'erreur" in tour_bavard["erreur"],
        tour_bavard and tour_bavard["erreur"],
    )

    os.environ["PATH"] = chemin_avec

    serveur_ollama.shutdown()
    for d in (dossier, chemin_avec, chemin_sans, chemin_crash, chemin_silence,
              chemin_sans_session, chemin_bruit, chemin_brise,
              chemin_permission, chemin_octet, chemin_muet_tour, *dossiers_panne,
              chemin_a_la_demande, chemin_local, chemin_cul_de_sac, chemin_sec,
              chemin_lent, chemin_sous_commande, chemin_bavard, chemin_liste):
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
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
