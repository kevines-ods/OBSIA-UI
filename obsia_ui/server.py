"""Le serveur HTTP — bibliothèque standard uniquement, sauf `segno` pour le
QR d'appairage (exception documentée dans docs/STACK.md).

Routes :
  GET  /                        l'interface (obsia_ui/static/app.html)
  GET  /fonts/<nom>              les trois polices auto-hébergées de l'interface
  GET  /agents                   liste des agents du coffre (US-5)
  GET  /agents-cli                les agents CLI de la machine et leur état (US-32)
  GET  /appairage                 QR code + URL pour rejoindre depuis le téléphone
  GET  /sessions                 liste des sessions actives (US-11)
  POST /sessions                  en crée une : {"agent", "fournisseur", "modele"}
  GET  /sessions/<id>              état courant (tous les tours, US-9 en germe)
  POST /sessions/<id>/tours        lance un tour : {"instruction"}
  GET  /sessions/<id>/events       flux SSE de l'état en direct (US-2, US-4)
  POST /sessions/<id>/valider      valide l'action en attente du dernier tour
  POST /sessions/<id>/refuser      la refuse

Trois fournisseurs, choisis à la création d'une session : `ollama` (local),
`openai_compat` (toute API compatible OpenAI — Phase 2 du plan) et `acp`
(un agent en ligne de commande piloté par le protocole ACP — Phase 5, voir
docs/ACP.md). Pour `acp`, le champ `modele` porte le **nom de l'agent à
lancer** (`claude`, `opencode`, `vibe`) : ces agents n'ont pas de nom de
modèle à nous, c'est leur propre configuration qui le choisit.

Aucune route propre à la délégation (Phase 4, US-10) : un agent la propose
dans sa réponse (bloc ```delegation, cf. delegation.py), le serveur la
vérifie et ajoute le tour délégué à LA MÊME session — visible par les mêmes
routes que n'importe quel autre tour.
"""

from __future__ import annotations

import json
import os
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import segno

from . import actions, agents_cli, delegation as delegation_module, permissions, vault
from .config import Config
from .providers.acp import AcpProvider
from .providers.base import FournisseurInjoignable, FournisseurMalConfigure
from .providers.ollama import OllamaProvider
from .providers.openai_compat import OpenAICompatProvider
from .session import MagasinDeSessions

DOSSIER_STATIQUE = os.path.join(os.path.dirname(__file__), "static")

# whitelist explicite : jamais de chemin de fichier construit depuis la
# requête sans passer par cette liste (pas de traversée de répertoire possible)
POLICES = {
    "space-grotesk-latin-variable.woff2",
    "inter-latin-variable.woff2",
    "jetbrains-mono-latin-variable.woff2",
}


def _construire_fournisseur(config: Config, fournisseur: str, modele: str):
    """Le seul endroit qui sait quel fournisseur correspond à quel nom —
    ajouter un troisième fournisseur un jour n'implique de toucher qu'ici.
    Une erreur de configuration (clé absente, fournisseur inconnu) est
    levée ici, donc AVANT toute tentative de connexion (Phase 2).

    Reçoit `fournisseur`/`modele` explicitement plutôt qu'une session
    entière : un tour né d'une délégation (Phase 4) porte les siens,
    potentiellement différents de ceux de la session qui l'a lancé — c'est
    tout le sens d'US-10 (« exécuté sur un modèle distinct »).
    """
    if fournisseur == "ollama":
        return OllamaProvider(config.ollama_host, modele)
    if fournisseur == "openai_compat":
        return OpenAICompatProvider(config.openai_base_url, config.openai_cle_api, modele)
    if fournisseur == "acp":
        # `modele` porte ici le nom de l'agent à lancer (docs/ACP.md). Le
        # dossier de travail est la racine du coffre : c'est lui qui décide ce
        # que l'agent voit, et la phase 7 l'affinera par chantier.
        return AcpProvider(modele, dossier_travail=config.chemin_coffre)
    raise FournisseurMalConfigure(f"Fournisseur inconnu : « {fournisseur} ».")


def construire_serveur(config: Config) -> ThreadingHTTPServer:
    magasin = MagasinDeSessions(config.dossier_donnees)

    class Gestionnaire(BaseHTTPRequestHandler):
        def _autorise(self) -> bool:
            recu = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
            if not recu:
                recu = parse_qs(urlparse(self.path).query).get("token", [""])[0]
            return recu == config.jeton

        def _json(self, code: int, contenu: dict) -> None:
            corps = json.dumps(contenu, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def _corps_json(self) -> dict:
            longueur = int(self.headers.get("Content-Length", "0"))
            if longueur == 0:
                return {}
            return json.loads(self.rfile.read(longueur))

        # ------------------------------------------------------------ GET

        def do_GET(self):
            chemin = urlparse(self.path).path
            morceaux = [p for p in chemin.split("/") if p]

            if chemin == "/favicon.ico":
                # demandé automatiquement par tout navigateur, sans jeton
                # possible — répondre vide plutôt que de laisser un 401
                # muet polluer la console
                self.send_response(204)
                self.end_headers()
                return

            # exemptées du jeton : ce sont des fichiers de police, rien de
            # sensible — et le navigateur les charge via @font-face, sans
            # en-tête ni requête qui porterait le jeton
            if len(morceaux) == 2 and morceaux[0] == "fonts" and morceaux[1] in POLICES:
                with open(os.path.join(DOSSIER_STATIQUE, "fonts", morceaux[1]), "rb") as f:
                    corps = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "font/woff2")
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)
                return

            if not self._autorise():
                self._json(401, {"erreur": "jeton manquant ou invalide"})
                return

            if chemin == "/":
                with open(os.path.join(DOSSIER_STATIQUE, "app.html"), "rb") as f:
                    corps = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)
                return

            if morceaux == ["agents"]:
                self._json(
                    200,
                    {"agents": [{"nom": a.nom, "description": a.description} for a in vault.lister_agents(config.chemin_coffre)]},
                )
                return

            if morceaux == ["agents-cli"]:
                # relu à chaque appel : un agent installé ou retiré pendant que
                # le service tourne doit se voir sans rien relancer (US-32)
                self._json(
                    200,
                    {"agents": [a.vers_dict() for a in agents_cli.detecter()]},
                )
                return

            if morceaux == ["appairage"]:
                url = f"http://{config.hote_public}:{config.port}/?token={config.jeton}"
                qr = segno.make(url)
                self._json(200, {"url": url, "qr_data_uri": qr.svg_data_uri(scale=4)})
                return

            if morceaux == ["sessions"]:
                self._json(
                    200,
                    {
                        "sessions": [
                            {"id": s.id, "agent": s.agent, "modele": s.modele}
                            for s in magasin.lister()
                        ]
                    },
                )
                return

            if len(morceaux) == 2 and morceaux[0] == "sessions":
                session = magasin.obtenir(morceaux[1])
                if session is None:
                    self._json(404, {"erreur": "session introuvable"})
                    return
                self._json(200, session.vers_dict())
                return

            if len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "events":
                self._flux_sse(magasin, morceaux[1])
                return

            self._json(404, {"erreur": "route inconnue"})

        def _flux_sse(self, magasin: MagasinDeSessions, id_session: str) -> None:
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")  # cf. AIo — traverse un proxy sans tampon
            self.end_headers()

            # snapshot immédiat : un appareil qui rejoint en cours de route
            # voit l'état déjà là, pas seulement les prochains morceaux (US-4)
            self._envoyer_evenement(session.vers_dict())

            q = magasin.abonner(id_session)
            try:
                while True:
                    try:
                        evenement = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")  # garde la connexion vivante
                        self.wfile.flush()
                        continue
                    self._envoyer_evenement(evenement)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                magasin.desabonner(id_session, q)

        def _envoyer_evenement(self, contenu: dict) -> None:
            donnee = json.dumps(contenu, ensure_ascii=False)
            self.wfile.write(f"data: {donnee}\n\n".encode("utf-8"))
            self.wfile.flush()

        # ----------------------------------------------------------- POST

        def do_POST(self):
            if not self._autorise():
                self._json(401, {"erreur": "jeton manquant ou invalide"})
                return

            chemin = urlparse(self.path).path
            morceaux = [p for p in chemin.split("/") if p]
            corps = self._corps_json()

            if morceaux == ["sessions"]:
                agent = corps.get("agent", "assistant")
                fournisseur = corps.get("fournisseur", "ollama")
                modele = corps.get("modele", "llama3")
                try:
                    vault.lire_agent(config.chemin_coffre, agent)
                except vault.AgentIntrouvable as exc:
                    self._json(400, {"erreur": str(exc)})
                    return
                session = magasin.creer(agent, fournisseur, modele)
                self._json(201, session.vers_dict())
                return

            if len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "tours":
                self._demarrer_tour(morceaux[1], corps.get("instruction", ""))
                return

            if (
                len(morceaux) == 3
                and morceaux[0] == "sessions"
                and morceaux[2] in ("valider", "refuser")
            ):
                self._decider_action(morceaux[1], validee=(morceaux[2] == "valider"), corps=corps)
                return

            self._json(404, {"erreur": "route inconnue"})

        def _decider_action(self, id_session: str, validee: bool, corps: dict) -> None:
            """Agit sur le dernier tour de la session — c'est le seul que
            l'écran affiche pour l'instant (une tâche à la fois, DESIGN.md).
            Un index explicite ({"tour": n}) reste possible pour plus tard.
            """
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            index = corps.get("tour", -1)
            try:
                tour = session.tours[index]
            except IndexError:
                self._json(404, {"erreur": "tour introuvable"})
                return
            if tour.action is None or tour.action.get("statut") != "en_attente":
                self._json(409, {"erreur": "aucune action en attente sur ce tour"})
                return

            if validee:
                try:
                    chemin_absolu = permissions.resoudre_chemin_ecriture(
                        config.chemin_coffre, tour.agent or session.agent, tour.action["chemin"]
                    )
                except permissions.HorsZone as exc:
                    # re-vérifié ici, pas seulement à la proposition : défense
                    # en profondeur si le coffre a changé entretemps
                    magasin.decider_action(session, tour, validee=False)
                    self._json(403, {"erreur": str(exc)})
                    return
                os.makedirs(os.path.dirname(chemin_absolu), exist_ok=True)
                with open(chemin_absolu, "w", encoding="utf-8") as f:
                    f.write(tour.action.get("contenu", ""))

            magasin.decider_action(session, tour, validee=validee)
            self._json(200, {"tour": {"action": tour.action}})

        def _demarrer_tour(self, id_session: str, instruction: str) -> None:
            session = magasin.obtenir(id_session)
            if session is None:
                self._json(404, {"erreur": "session introuvable"})
                return
            if not instruction.strip():
                self._json(400, {"erreur": "instruction vide"})
                return

            tour = magasin.demarrer_tour(session, instruction)
            # résolu AVANT la réponse 202, comme avant cette tranche : un
            # agent disparu du coffre entre la création de la session et ce
            # tour doit se voir ici, pas après coup dans le thread de fond.
            agent = vault.lire_agent(config.chemin_coffre, tour.agent)
            self._json(202, {"tour": {"instruction": instruction}})
            self._executer_tour(
                session, tour, agent, session.fournisseur, session.modele, autoriser_delegation=True
            )

        def _executer_tour(
            self, session, tour, agent, fournisseur: str, modele: str, autoriser_delegation: bool
        ) -> None:
            """Fait vraiment tourner un tour — sur son propre thread, pour
            l'appel direct (un tour lancé par l'utilisateur) comme pour un
            tour né d'une délégation (Phase 4, US-10) : même code, seul
            change ce qui l'a déclenché. `tour.agent` (jamais session.agent)
            décide des zones d'écriture — c'est ce qui permet à un
            délégataire de n'écrire que dans SA propre zone, même si la
            session appartient à un autre agent. `agent` (déjà résolu par
            l'appelant, cf. vault.AgentIntrouvable) porte le prompt de base.

            `autoriser_delegation=False` pour un tour déjà né d'une
            délégation : une seule sous-tâche par délégation, jamais de
            chaîne — hors du périmètre décrit par le cadrage (US-10 parle
            d'UN agent confiant une sous-tâche à UN autre), et ça évite
            d'emblée toute boucle A délègue à B qui délègue à A.
            """

            def travailler():
                try:
                    fournisseur_obj = _construire_fournisseur(config, fournisseur, modele)
                except FournisseurMalConfigure as exc:
                    magasin.terminer_tour(session, tour, erreur=str(exc))
                    return
                try:
                    for morceau in fournisseur_obj.repondre(agent.corps, tour.instruction):
                        if morceau.type == "raisonnement":
                            magasin.ajouter_raisonnement(session, tour, morceau.texte)
                        else:
                            magasin.ajouter_reponse(session, tour, morceau.texte)

                    # les blocs ```action et ```delegation ne peuvent être
                    # reconnus qu'une fois la réponse entière assemblée — un
                    # modèle en streaming peut les couper en plein milieu
                    # d'un morceau. Simplification connue : ils restent
                    # visibles tels quels pendant le direct, et disparaissent
                    # du texte seulement à cette relecture finale.
                    texte_propre, action = actions.extraire_action(tour.reponse)
                    texte_propre, delegation_brute = delegation_module.extraire_delegation(
                        texte_propre
                    )
                    magasin.finaliser_reponse(session, tour, texte_propre)
                    if action is not None:
                        try:
                            permissions.resoudre_chemin_ecriture(
                                config.chemin_coffre, tour.agent, action["chemin"]
                            )
                            statut = "en_attente"
                        except permissions.HorsZone:
                            statut = "hors_zone"
                        magasin.proposer_action(session, tour, action, statut)

                    if delegation_brute is not None and autoriser_delegation:
                        self._traiter_delegation(session, tour, delegation_brute)

                    magasin.terminer_tour(session, tour)
                except FournisseurInjoignable as exc:
                    magasin.terminer_tour(session, tour, erreur=str(exc))
                except Exception as exc:  # noqa: BLE001
                    # Un tour **revient toujours** : c'est ce que la phase 5
                    # promet. Ce fil est un démon, personne ne l'attend, et une
                    # exception qu'on ne rattrape pas le tue en silence — le tour
                    # reste alors « en cours » pour toujours, sans erreur à
                    # montrer, et l'attente n'a plus de fin. Une forme de message
                    # inattendue a fait exactement ça le jour où un vrai `claude`
                    # a été lancé pour de bon (`content` en **liste** de blocs,
                    # que le protocole autorise). Le défaut est corrigé à la
                    # source ; ce filet-ci est là pour que le prochain ne se
                    # paie pas en attente muette.
                    magasin.terminer_tour(
                        session, tour,
                        erreur=(
                            f"Le tour s'est interrompu côté interface "
                            f"({type(exc).__name__} : {exc}). Le modèle "
                            f"« {session.modele} » a bien été lancé ; "
                            f"l'interface n'a pas su lire ce qu'il a renvoyé."
                        ),
                    )

            threading.Thread(target=travailler, daemon=True).start()

        def _traiter_delegation(self, session, tour_delegant, delegation_brute: dict) -> None:
            """Vérifie que l'agent visé existe déjà dans le coffre (aucun
            rôle n'est inventé, VAULT-CONTRACT.md §1) avant de lancer quoi
            que ce soit pour lui. Le tour délégué est ajouté à LA MÊME
            session — il y apparaît comme un tour distinct, attribuable à
            l'agent délégataire (US-10) — pas dans une session séparée.

            `tour_delegant` est passé explicitement, jamais déduit de
            `session.tours[-1]` : plusieurs tours peuvent tourner en
            parallèle sur une même session (Phase 3), et le dernier de la
            liste au moment de l'appel n'est pas forcément celui qui délègue.
            """
            try:
                agent_delegue = vault.lire_agent(config.chemin_coffre, delegation_brute["agent"])
            except vault.AgentIntrouvable:
                # aucun tour créé pour un agent qui n'existe pas — seule la
                # délégation elle-même est marquée refusée, sur le tour qui
                # l'a proposée.
                magasin.proposer_delegation(session, tour_delegant, delegation_brute, "agent_inconnu")
                return

            magasin.proposer_delegation(session, tour_delegant, delegation_brute, "acceptee")
            tour_delegue = magasin.demarrer_tour(
                session, delegation_brute["instruction"], agent=delegation_brute["agent"]
            )
            self._executer_tour(
                session,
                tour_delegue,
                agent_delegue,
                delegation_brute["fournisseur"],
                delegation_brute["modele"],
                autoriser_delegation=False,
            )

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((config.hote, config.port), Gestionnaire)
