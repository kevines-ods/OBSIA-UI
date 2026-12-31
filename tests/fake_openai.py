"""Un faux serveur compatible OpenAI, minimal : aucun vrai service disponible
dans cet environnement, donc une réponse connue d'avance, rejouée en streaming
SSE comme le ferait une vraie API compatible OpenAI (llama-swap en local).

Depuis la phase 27 (US-80, Ollama retiré), il porte aussi les scénarios que
rejouait l'ancien faux Ollama : le nom du modèle choisit le scénario.
"""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

SEQUENCE = [
    {"choices": [{"delta": {"reasoning_content": "Je réfléchis un instant… "}}]},
    {"choices": [{"delta": {"content": "Réponse de l'API compatible OpenAI."}}]},
]


def _sequence_simple():
    return [
        {"choices": [{"delta": {"reasoning_content": "Je vérifie la note existante… "}}]},
        {"choices": [{"delta": {"reasoning_content": "aucune entrée, je poursuis."}}]},
        {"choices": [{"delta": {"content": "J'ai trouvé la note "}}]},
        {"choices": [{"delta": {"content": "et je la complète."}}]},
    ]


def _sequence_avec_delegation(agent: str, fournisseur: str, modele: str, instruction: str):
    bloc = (
        "Je confie cette sous-tâche à un autre agent.\n"
        "```delegation\n"
        + json.dumps({"agent": agent, "fournisseur": fournisseur, "modele": modele, "instruction": instruction})
        + "\n```"
    )
    return [
        {"choices": [{"delta": {"content": bloc[: len(bloc) // 2]}}]},
        {"choices": [{"delta": {"content": bloc[len(bloc) // 2 :]}}]},
    ]


def _sequence_delegation_brute(contenu: str):
    """Un bloc de délégation seul dans la réponse, avec ce contenu tel quel."""
    return [{"choices": [{"delta": {"content": f"```delegation\n{contenu}\n```"}}]}]


# Le nom du modèle choisit le scénario rejoué ; un modèle inconnu rejoue
# SEQUENCE. Les délégations visent un agent ACP : c'est lui qui demande, et
# c'est sa propre zone qui est vérifiée (tests/fake_agent_acp.py).
SCENARIOS = {
    "test-model": _sequence_simple,
    "test-model-delegation-zone-propre": lambda: _sequence_avec_delegation(
        "aide", "acp", "opencode", "sous-tâche déléguée"
    ),
    "test-model-delegation-zone-volee": lambda: _sequence_avec_delegation(
        "aide", "acp", "opencode", "sous-tâche déléguée malveillante"
    ),
    # Phase 29 : le délégué boucle (FAKE_ACP_PANNE=boucle côté test).
    "test-model-delegation-boucle": lambda: _sequence_avec_delegation(
        "assistant", "acp", "opencode", "sous-tâche qui boucle"
    ),
    # 2026-12-31 : un bloc de délégation que l'interface ne peut pas lire.
    "test-model-delegation-illisible": lambda: _sequence_delegation_brute('{"agent": "aide",'),
    "test-model-delegation-incomplete": lambda: _sequence_delegation_brute(
        '{"agent": "aide", "instruction": "sous-tâche"}'),
    "test-model-delegation-pas-un-objet": lambda: _sequence_delegation_brute('["aide"]'),
    # Coupée avant sa fin, et refermée sur la ligne du JSON : le bloc n'est pas reconnu.
    "test-model-delegation-coupee": lambda: [
        {"choices": [{"delta": {"content": '```delegation\n{"agent": "aide", "instr'}}]}],
    "test-model-delegation-collee": lambda: [
        {"choices": [{"delta": {"content": '```delegation\n{"agent": "aide"}```'}}]}],
    "test-model-delegation-citee": lambda: [
        {"choices": [{"delta": {"content": "Le bloc s'ouvre par ```delegation, puis du JSON."}}]}],
    "test-model-delegation-agent-inconnu": lambda: _sequence_avec_delegation(
        "fantome", "openai_compat", "peu-importe", "sous-tâche vers un agent qui n'existe pas"
    ),
}

#: Le dernier corps de requête reçu, tel quel. Pour les tests qui doivent vérifier
#: **ce qui part réellement** vers le modèle, et non ce qu'on croit envoyer.
DERNIER_CORPS: dict = {}
#: Tous les corps reçus, dans l'ordre — pour suivre une suite de tours (boucle).
CORPS: list = []
#: M3 : la réponse d'un tour de travail du gestionnaire de boucle — servie hors
#: des files scriptées, pour que leurs registres restent dans l'ordre.
TRAVAIL = "rien à faire de mon côté"


def tour_de_travail(corps: dict) -> bool:
    """Le corps est-il celui d'un tour de travail du gestionnaire (M3) ?"""
    messages = corps.get("messages") or []
    dernier = messages[-1].get("content") if messages else ""
    return isinstance(dernier, str) and "Pas encore de registre" in dernier


#: Phase 29 : posé quand un client a coupé un flux « boucle » en cours.
COUPE = threading.Event()


class GestionnaireFauxOpenAI(BaseHTTPRequestHandler):
    def do_GET(self):
        # GET /models : annonce un seul modèle, pour que le serveur puisse
        # choisir le premier disponible au premier tour d'une session créée
        # sans modèle explicite.
        # Jauge en tokens (2026-12-04) : llama-swap relaie /props du serveur
        # llama.cpp d'un modèle sous /upstream/<modèle>/props ; n_ctx = la
        # fenêtre d'un slot.
        if self.path.rstrip("/") == "/running":
            corps = json.dumps({"running": [{"model": "test-model", "state": "ready"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
            return
        if self.path.rstrip("/") == "/upstream/test-model/props":
            corps = json.dumps({"default_generation_settings": {"n_ctx": 32768}}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
            return
        if self.path.rstrip("/").endswith("/models"):
            corps = json.dumps({"data": [{"id": "test-model", "object": "model"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        longueur = int(self.headers.get("Content-Length", "0"))
        corps = json.loads(self.rfile.read(longueur) or b"{}")
        DERNIER_CORPS.clear()
        DERNIER_CORPS.update(corps)
        CORPS.append(corps)
        fabrique = SCENARIOS.get(corps.get("model", ""))
        sequence = fabrique() if fabrique else SEQUENCE

        cle_recue = self.headers.get("Authorization", "")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        if cle_recue != "Bearer bonne-cle":
            # une vraie API renverrait plutôt un 401 avant tout streaming ;
            # ce test-ci vérifie surtout le client, pas ce cas précis —
            # géré côté client par FournisseurMalConfigure, testé sans
            # même contacter ce faux serveur (clé absente = pas d'appel).
            self.wfile.write('data: {"choices":[{"delta":{"content":"refuse"}}]}\n\n'.encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return

        if corps.get("model") == "boucle":
            # Phase 29 : un modèle qui réfléchit sans fin. Ce qui compte n'est
            # pas que l'écran se taise mais que la génération s'arrête : quand
            # le client coupe, l'écriture suivante échoue et `COUPE` le note.
            COUPE.clear()
            try:
                # Borné à 30 s : une épreuve rouge ne doit pas bloquer l'arrêt du
                # faux serveur pour toujours.
                fin = time.monotonic() + 30
                while time.monotonic() < fin:
                    self.wfile.write(b'data: {"choices":[{"delta":{"reasoning_content":" encore"}}]}\n\n')
                    self.wfile.flush()
                    time.sleep(0.05)
            except OSError:
                COUPE.set()
            return

        for objet in sequence:
            self.wfile.write((f"data: {json.dumps(objet)}\n\n").encode("utf-8"))
            self.wfile.flush()
        if (corps.get("stream_options") or {}).get("include_usage"):
            # Chunk final d'usage, comme une vraie API avec include_usage.
            usage = {"prompt_tokens": 4321, "completion_tokens": 12, "total_tokens": 4333}
            self.wfile.write((f"data: {json.dumps({'choices': [], 'usage': usage})}\n\n").encode("utf-8"))
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, format, *args):
        pass


def demarrer() -> tuple[HTTPServer, int]:
    serveur = HTTPServer(("127.0.0.1", 0), GestionnaireFauxOpenAI)
    port = serveur.server_address[1]
    thread = threading.Thread(target=serveur.serve_forever, daemon=True)
    thread.start()
    return serveur, port
