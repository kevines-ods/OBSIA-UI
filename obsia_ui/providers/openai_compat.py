"""Fournisseur générique pour toute API compatible OpenAI (OpenAI lui-même,
OpenRouter, llama-swap, un serveur llama.cpp/vLLM en mode compatible…) —
le seul fournisseur direct depuis le retrait d'Ollama (phase 27, US-80).

Bibliothèque standard uniquement,
sépare raisonnement et réponse quand le fournisseur le donne (certaines
API compatibles OpenAI exposent `delta.reasoning_content`), lève une
erreur nommant le modèle si la connexion échoue.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Iterator

from .base import Fournisseur, FournisseurInjoignable, FournisseurMalConfigure, Morceau, serveur_muet, coupure



#: Les niveaux de l'interface vers les valeurs du schéma `ReasoningEffort`.
#: « normal » n'y est pas : il n'envoie rien.
VALEURS_EFFORT = {"aucun": "none", "faible": "low", "eleve": "high"}

#: La fenêtre lue par modèle (base, modèle) → n_ctx : une seule lecture
#: réussie de /props par modèle et par processus.
_FENETRES: dict[tuple[str, str], int | None] = {}

class OpenAICompatProvider(Fournisseur):
    def __init__(self, base_url: str, cle_api: str, modele: str, delai_connexion: float = 10.0,
                 delai_demarrage: float = 180.0, effort: str = "normal", cle_requise: bool = True,
                 format_reponse: dict | None = None):
        if not cle_api and cle_requise:
            # vérifié AVANT toute tentative de connexion — jamais une
            # erreur réseau qui masquerait qu'il manque juste une clé
            raise FournisseurMalConfigure(
                f"Aucune clé configurée pour le fournisseur API (modèle « {modele} »). "
                "Exporter OBSIA_UI_OPENAI_API_KEY avant de démarrer "
                "(voir .env.example)."
            )
        self.base_url = base_url.rstrip("/")
        self.cle_api = cle_api
        #: Phase 21 (US-58) : `reasoning_effort` du schéma officiel
        #: (`ReasoningEffort`, défaut `medium`). « Normal » n'envoie rien : le
        #: défaut du service, comme avant la phase.
        self.effort = effort
        #: M3 : un schéma JSON imposé à la réponse (`response_format`
        #: json_schema strict) — le registre du gestionnaire d'une boucle.
        self.format_reponse = format_reponse
        self.modele = modele
        self.delai_connexion = delai_connexion
        #: Le premier octet peut attendre un chargement à froid (swap
        #: llama-swap) ; le silence en cours de réponse garde `delai_connexion`.
        self.delai_demarrage = delai_demarrage
        #: Phase 29 : la réponse en cours de lecture, et l'arrêt demandé.
        self._reponse = None
        self._annulation = threading.Event()

    def _autorisation(self) -> dict:
        """L'en-tête de clé, absent pour un service local qui n'en veut pas :
        jamais un `Bearer ` vide."""
        return {"Authorization": f"Bearer {self.cle_api}"} if self.cle_api else {}

    def fenetre(self) -> int | None:
        """La fenêtre du modèle (n_ctx d'un slot), lue au serveur llama.cpp :
        `/upstream/<modèle>/props` via llama-swap, sinon `/props` en direct.
        Lue après un tour, quand le modèle est chargé — jamais pour en charger
        un. Gardée par modèle une fois lue ; None si aucun des deux ne répond."""
        cle = (self.base_url, self.modele)
        if cle in _FENETRES:
            return _FENETRES[cle]
        racine = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        fenetre = None
        chemins = [f"/upstream/{urllib.parse.quote(self.modele, safe='')}/props", "/props"]
        # llama-swap charge le modèle qu'on interroge : on ne lit sa fenêtre
        # que s'il est déjà prêt (`/running`), jamais au prix d'un swap.
        try:
            requete = urllib.request.Request(racine + "/running", headers=self._autorisation())
            with urllib.request.urlopen(requete, timeout=2) as reponse:
                prets = {m.get("model") for m in json.loads(reponse.read()).get("running", [])
                         if m.get("state") == "ready"}
            if self.modele not in prets:
                return None
        except (urllib.error.URLError, OSError, ValueError, AttributeError):
            chemins = ["/props"]  # pas de llama-swap : un llama.cpp en direct
        for chemin in chemins:
            try:
                requete = urllib.request.Request(racine + chemin, headers=self._autorisation())
                with urllib.request.urlopen(requete, timeout=2) as reponse:
                    n_ctx = (json.loads(reponse.read()).get("default_generation_settings") or {}).get("n_ctx")
            except (urllib.error.URLError, OSError, ValueError, AttributeError):
                continue
            if isinstance(n_ctx, int) and n_ctx > 0:
                fenetre = n_ctx
                break
        if fenetre is not None:
            _FENETRES[cle] = fenetre  # un serveur muet se redemande au tour suivant
        return fenetre

    def modeles(self) -> list[str]:
        requete = urllib.request.Request(
            f"{self.base_url}/models", headers=self._autorisation()
        )
        try:
            with urllib.request.urlopen(requete, timeout=self.delai_connexion) as reponse:
                return [m.get("id", "") for m in json.loads(reponse.read()).get("data", []) if m.get("id")]
        except (urllib.error.URLError, OSError) as exc:
            raise serveur_muet(self.base_url, exc, cle=self.cle_api) from exc
        except ValueError:
            return []

    def repondre(
        self, prompt_systeme: str, instruction: str, historique: list[dict] | None = None,
        outils: list[dict] | None = None, suite: list[dict] | None = None,
    ) -> Iterator[Morceau]:
        """`outils` : le schéma `tools` offert au modèle (harnais, H1) ;
        `suite` : les appels déjà faits et leurs résultats, après l'instruction."""
        corps = {
            "model": self.modele,
            "stream": True,
            "messages": [
                {"role": "system", "content": prompt_systeme},
                *(historique or []),
                {"role": "user", "content": instruction},
                *(suite or []),
            ],
        }
        if outils:
            corps["tools"] = outils
        if self.format_reponse:
            corps["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "reponse", "strict": True, "schema": self.format_reponse}}
            if outils:
                # Mesuré sur llama-swap le 2026-11-20 : outils offerts et schéma
                # imposé dans le même appel, la grammaire est refusée (400).
                corps["tool_choice"] = "none"
        #: Les appels du flux, recollés par `index` : le nom et l'identifiant
        #: arrivent au premier morceau, les arguments par fragments.
        appels: dict[int, dict] = {}
        if self.effort in VALEURS_EFFORT:
            corps["reasoning_effort"] = VALEURS_EFFORT[self.effort]
        # Étape 1 (plan optimisation) : demander l'usage réel en fin de stream.
        corps["stream_options"] = {"include_usage": True}
        charge = json.dumps(corps).encode("utf-8")

        requete = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=charge,
            headers={
                "Content-Type": "application/json",
                **self._autorisation(),
            },
            method="POST",
        )

        try:
            # Le premier octet peut attendre un chargement à froid (swap
            # llama-swap) : on lui donne `delai_demarrage`, plus long.
            reponse = urllib.request.urlopen(requete, timeout=self.delai_demarrage)
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise serveur_muet(self.base_url, exc, self.modele, cle=self.cle_api) from exc

        # Une fois la connexion ouverte (en-têtes reçus, le modèle est en train
        # de répondre), la lecture retrouve le délai de silence normal : un
        # modèle qui se tait en cours de route est signalé vite, sans attendre
        # `delai_demarrage`.
        try:
            reponse.fp.raw._sock.settimeout(self.delai_connexion)
        except (AttributeError, OSError):
            pass  # attribut privé CPython absent : on garde le délai de démarrage.

        self._reponse = reponse
        try:
            with reponse:
                for ligne_brute in reponse:
                    ligne = ligne_brute.decode("utf-8").strip()
                    if not ligne or not ligne.startswith("data:"):
                        continue
                    contenu = ligne[len("data:"):].strip()
                    if contenu == "[DONE]":
                        break
                    try:
                        objet = json.loads(contenu)
                    except json.JSONDecodeError:
                        continue
                    usage = objet.get("usage")
                    if isinstance(usage, dict) and isinstance(usage.get("prompt_tokens"), int):
                        # Chunk final d'usage : prompt_tokens = tokens de contexte
                        # réellement consommés par ce tour.
                        yield Morceau(type="usage", texte="", donnees={
                            "used": usage["prompt_tokens"],
                            # total_tokens = prompt + réponse : ce n'est pas
                            # la taille de la fenêtre, que l'API ne donne pas.
                            "size": self.fenetre(),
                            "cost": None,
                        })
                    choix = (objet.get("choices") or [{}])[0]
                    delta = choix.get("delta", {})
                    pensee = delta.get("reasoning_content") or delta.get("reasoning")
                    if pensee:
                        yield Morceau(type="raisonnement", texte=pensee)
                    texte = delta.get("content")
                    if texte:
                        yield Morceau(type="reponse", texte=texte)
                    for fragment in delta.get("tool_calls") or []:
                        if not isinstance(fragment, dict):
                            continue
                        # Un index absent ou qui n'est pas un entier ouvre un
                        # appel neuf : un flux hostile ne fait pas tomber le tour.
                        rang = fragment.get("index")
                        if not isinstance(rang, int) or isinstance(rang, bool):
                            rang = max(appels, default=-1) + 1
                        appel = appels.setdefault(rang, {"id": "", "nom": "", "arguments": ""})
                        fonction = fragment.get("function") or {}
                        appel["id"] = fragment.get("id") or appel["id"]
                        appel["nom"] = fonction.get("name") or appel["nom"]
                        appel["arguments"] += fonction.get("arguments") or ""
                if appels:
                    # Une API stricte refuse un résultat sans `tool_call_id` :
                    # un appel venu sans identifiant en reçoit un.
                    for rang, appel in appels.items():
                        appel["id"] = appel["id"] or f"appel-{rang}"
                    yield Morceau(type="appel", texte="",
                                  donnees={"appels": [appels[i] for i in sorted(appels)]})
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError, ValueError) as exc:
            # Phase 29 : une connexion coupée par `annuler` n'est pas une panne
            # (une lecture sur une réponse fermée lève `ValueError`).
            if self._annulation.is_set():
                return
            if isinstance(exc, ValueError):
                raise
            raise coupure(self.base_url, self.modele, self.delai_connexion, exc) from exc
        finally:
            self._reponse = None

    def nouveau_tour(self) -> None:
        self._annulation.clear()

    def annuler(self) -> None:
        """Phase 29 : coupe la connexion au serveur de modèles. Un serveur
        compatible OpenAI n'a pas de « cancel » : c'est la connexion fermée qui
        lui dit d'arrêter de générer (llama.cpp le fait — à mesurer sur
        llama-swap). On coupe la **socket** et non la réponse : `close()` d'un
        autre fil ne réveille pas une lecture bloquée, `shutdown` si."""
        self._annulation.set()
        reponse = self._reponse
        if reponse is None:
            return
        try:
            reponse.fp.raw._sock.shutdown(socket.SHUT_RDWR)
        except Exception as exc:  # noqa: BLE001 — attributs privés de CPython
            # Repli : le serveur cesse de lire au morceau suivant (`break`), ou
            # au délai de lecture si le flux s'est tu. On le **dit** : un arrêt
            # devenu lent doit avoir une trace.
            print(f"[obsia-ui] arrêt : la socket n'a pas pu être coupée ({type(exc).__name__}) ; "
                  f"repli sur la lecture suivante.", file=sys.stderr)
