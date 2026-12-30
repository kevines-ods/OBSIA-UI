"""La plomberie HTTP : jeton, corps, réponses, JSON, erreurs, et les deux
entrées `do_GET`/`do_POST` qui lisent les tables de `routage`.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import traceback
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
from .commun import CorpsInvalide, DOSSIER_STATIQUE, FICHIERS_SANS_JETON, POLICES, TAILLE_MAX_JSON, VERSION_SERVIE
from .routage import ROUTES_GET, ROUTES_POST, SESSIONS_POST

NOM_COOKIE_FLUX = "obsia_flux"

class SocleMixin:
    """La plomberie HTTP : jeton, corps, réponses, JSON, erreurs, et les deux"""

    def __init__(self, requete, adresse_client, serveur):
        # `BaseHTTPRequestHandler` sert la requête dans son propre `__init__` :
        # ce que le gestionnaire emprunte au serveur est lu avant de l'appeler.
        self.deps = serveur.dependances
        super().__init__(requete, adresse_client, serveur)

    def send_response(self, code, message=None):
        # Retenu pour le filet d'erreur : une fois l'en-tête parti, on ne
        # peut plus répondre 500 — il s'écrirait **dans** un corps déjà
        # commencé. C'est le cas du flux SSE, qui envoie son en-tête puis
        # streame, et de tout fichier statique.
        self._reponse_engagee = True
        super().send_response(code, message)

    def log_message(self, format, *args):
        pass

    def _occupe(self) -> bool:
        """Vrai si un tour, ou un sous-agent, travaille encore quelque part."""
        for session in self.deps.magasin.lister():
            for tour in session.tours:
                if not tour.termine:
                    return True
                sous_agent = tour.sous_agent if isinstance(tour.sous_agent, dict) else {}
                if sous_agent.get("statut") in ("en_file", "en_cours"):
                    return True
        return False

    def _json(self, code: int, contenu: dict) -> None:
        corps = json.dumps(contenu, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        # 2026-11-19 : la version du code servi, pour qu'une page ouverte avant
        # un déploiement sache qu'elle tourne sur l'ancien et propose de recharger.
        self.send_header("X-Obsia-Version", VERSION_SERVIE)
        self.end_headers()
        self.wfile.write(corps)

    def _autorise(self) -> bool:
        recu = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not recu and self._route_de_flux():
            # 2026-12-16 : un flux s'ouvre par `EventSource`, qui ne sait pas
            # envoyer d'en-tête. Le jeton passait donc dans l'URL, que Caddy
            # recopie dans son journal à chaque flux coupé. Un flux s'ouvre
            # désormais par le cookie de flux, et jamais par le jeton en URL.
            recu_cookie = SimpleCookie(self.headers.get("Cookie", "")).get(NOM_COOKIE_FLUX)
            return recu_cookie is not None and hmac.compare_digest(
                recu_cookie.value.encode("utf-8"), self._valeur_cookie_flux().encode("utf-8"))
        if not recu:
            recu = parse_qs(urlparse(self.path).query).get("token", [""])[0]
        # En temps constant (US-47) : une comparaison `==` s'arrête au
        # premier caractère faux, et sa durée dit combien étaient justes.
        return hmac.compare_digest(recu.encode("utf-8"), self.deps.config.jeton.encode("utf-8"))

    def _route_de_flux(self) -> bool:
        morceaux = [p for p in urlparse(self.path).path.split("/") if p]
        return self.command == "GET" and (
            morceaux == ["terminal", "sortie"]
            or (len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "events"))

    def _valeur_cookie_flux(self) -> str:
        # Dérivée du jeton, jamais le jeton lui-même : volé, ce cookie
        # n'ouvre qu'un flux en lecture, et il tombe quand le jeton change.
        return hmac.new(self.deps.config.jeton.encode("utf-8"), b"obsia-ui cookie de flux",
                        hashlib.sha256).hexdigest()

    def _post_flux_cookie(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """Le cookie de flux, demandé jeton en en-tête avant d'ouvrir un flux."""
        attributs = [f"{NOM_COOKIE_FLUX}={self._valeur_cookie_flux()}", "Path=/", "HttpOnly", "SameSite=Strict"]
        # Secure seulement derrière le proxy https : servie en clair, la page
        # verrait son cookie refusé par le navigateur, et ses flux fermés.
        if self.headers.get("X-Forwarded-Proto", "").lower() == "https":
            attributs.append("Secure")
        self.send_response(204)
        self.send_header("Set-Cookie", "; ".join(attributs))
        self.end_headers()

    def _octets(self, code: int, corps: bytes, type_mime: str) -> None:
        # Le son traverse tel quel : on ne le décode pas, on ne le retouche
        # pas. Ce que le service de synthèse a rendu est ce que le
        # navigateur lira — le réencoder ici en changerait le format pour
        # rien, et il ne saurait pas toujours quoi en faire.
        self.send_response(code)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        # Un son ne doit pas rester dans un cache partagé : la réponse
        # dépend du texte envoyé, et ce texte n'est pas dans l'URL.
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _corps_brut(self, limite: int) -> bytes:
        """Le corps tel quel. `Content-Length` annoncé fait foi.

        Une limite est nécessaire : un corps de plusieurs gigaoctets
        remplirait la mémoire du serveur, et la voix n'a aucune raison de
        recevoir plus qu'un fichier audio de message (voix.TAILLE_MAX). Le
        refus tombe **avant** la lecture, sur la longueur annoncée, pour ne
        pas lire ce qu'on s'apprête à jeter.
        """
        try:
            longueur = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise CorpsInvalide("Content-Length illisible") from exc
        if longueur > limite:
            raise CorpsInvalide(
                f"corps trop gros : {longueur} octets, {limite} au plus"
            )
        if longueur <= 0:
            return b""
        return self.rfile.read(longueur)

    def _corps_json(self) -> dict:
        # Mêmes garde-fous que `_corps_brut` : une longueur illisible ou au-delà
        # du plafond est la faute du client (400, refusée **avant** de lire ce
        # qu'on s'apprête à jeter), et le filet ne doit jamais répondre 500 à
        # une requête mal formée.
        try:
            longueur = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise CorpsInvalide("Content-Length illisible") from exc
        if longueur > TAILLE_MAX_JSON:
            raise CorpsInvalide(
                f"corps trop gros : {longueur} octets, {TAILLE_MAX_JSON} au plus"
            )
        # `<= 0`, pas `== 0` (même garde que `_corps_brut`) : une longueur
        # négative ne doit pas partir en `read()` — une taille négative y
        # serait lue comme « tout jusqu'à la fin », et la connexion attendrait.
        if longueur <= 0:
            return {}
        try:
            corps = json.loads(self.rfile.read(longueur))
        except json.JSONDecodeError as exc:
            # Un corps illisible est une faute du **client**, pas du
            # serveur : il mérite un 400 qui le dit, pas le 500 du filet.
            raise CorpsInvalide(f"corps JSON illisible : {exc}") from exc
        if not isinstance(corps, dict):
            # Toute route POST attend un objet : un tableau ou une chaîne
            # éclaterait plus loin en `AttributeError` — au filet, donc en 500.
            raise CorpsInvalide(f"corps JSON inattendu : un objet est attendu, pas {type(corps).__name__}")
        return corps

    def _erreur_imprevue(self, exc: Exception) -> None:
        """Une panne imprévue **répond** au lieu de couper la connexion.

        Sans ce filet, la moindre exception qui remonte d'un `do_GET` ou
        d'un `do_POST` fermait la connexion sans un octet de réponse :
        l'écran affichait « le serveur ne répond pas », et l'auteur du
        coffre n'avait aucun moyen de savoir ce qui avait échoué ni où.
        Une panne du coffre ne doit pas ressembler à une panne du réseau.

        Il ne remplace pas les rattrapages précis — ceux-ci répondent 400 ou
        500 **en nommant le fichier fautif**, ce que ce filet ne sait pas
        faire. Il est le dernier recours, pour ce que personne n'a anticipé.

        La trace part sur la sortie d'erreur : un 500 muet côté serveur
        serait aussi aveugle que la connexion coupée qu'il remplace.
        """
        if isinstance(exc, ConnectionError):
            # Le client a refermé la connexion (onglet fermé, flux
            # abandonné). Ce n'est pas un incident : rien à signaler.
            self.close_connection = True
            return
        if isinstance(exc, CorpsInvalide):
            # Une faute du client se dit **au client**, en 400 : elle n'a
            # rien à faire dans le journal du serveur, où une trace ferait
            # croire à une panne là où il n'y a qu'une requête mal formée.
            if getattr(self, "_reponse_engagee", False):
                self.close_connection = True
            else:
                self._json(400, {"erreur": str(exc)})
            return
        traceback.print_exc()
        if getattr(self, "_reponse_engagee", False):
            # L'en-tête est parti : il ne reste qu'à fermer proprement. Un
            # 500 s'écrirait **dans** un corps déjà commencé.
            self.close_connection = True
            return
        try:
            self._json(500, {"erreur": f"erreur interne : {type(exc).__name__} — {exc}"})
        except Exception:
            self.close_connection = True

    def do_GET(self):
        try:
            self._traiter_get()
        except Exception as exc:
            self._erreur_imprevue(exc)

    def do_POST(self):
        try:
            self._traiter_post()
        except Exception as exc:
            self._erreur_imprevue(exc)

    def _traiter_get(self):
        chemin = urlparse(self.path).path
        morceaux = [p for p in chemin.split("/") if p]

        if chemin == "/favicon.ico":
            # demandé automatiquement par tout navigateur, sans jeton
            # possible — répondre vide plutôt que de laisser un 401
            # muet polluer la console ; l'icône réelle est `/icone.svg`
            self.send_response(204)
            self.end_headers()
            return

        # Les fichiers servis sans jeton (`FICHIERS_SANS_JETON`) : la page,
        # son style, son script, l'icône et les polices.
        if self._servir_sans_jeton(chemin, morceaux):
            return

        # 2026-11-19 : le déployeur demande, sans jeton, si un tour est en
        # cours avant de redémarrer. Un booléen, rien d'autre : ni nom de
        # conversation, ni agent, ni contenu.
        if chemin == "/occupation":
            self._json(200, {"occupe": self._occupe()})
            return

        if not self._autorise():
            self._json(401, {"erreur": "jeton manquant ou invalide"})
            return

        # ----------------------------------------------------- terminal
        # Éteint par défaut (US-47) : ses routes n'existent pas.
        if morceaux and morceaux[0] == "terminal" and not self.deps.config.terminal_actif:
            self._json(404, {"erreur": "le terminal est éteint sur ce serveur (OBSIA_UI_TERMINAL=1 l'allume)"})
            return

        # Le routage : une route exacte (`ROUTES_GET`), ou une session et
        # son flux, dont l'identifiant varie.
        gestion = ROUTES_GET.get(tuple(morceaux))
        if gestion is None and len(morceaux) == 2 and morceaux[0] == "sessions":
            gestion = "_get_session"
        if gestion is None and len(morceaux) == 2 and morceaux[0] == "demandes":
            gestion = "_get_demande"
        if gestion is None and len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "events":
            gestion = "_get_flux_session"
        if gestion is not None:
            getattr(self, gestion)(chemin, morceaux)
            return

        self._json(404, {"erreur": "route inconnue"})

    def _cle_d_un_outil(self) -> bool:
        """Un agent appelle un outil de l'interface : la clé de l'adresse suffit, et
        n'ouvre que lui. Le jeton de l'interface ne part jamais vers un agent."""
        morceaux = [p for p in urlparse(self.path).path.split("/") if p]
        if len(morceaux) != 2:
            return False
        lire = {"mcp-interface": self.deps.pupitre.session_de,
                "mcp-commande-longue": self.deps.pupitre.session_de,
                "mcp-commiter": self.deps.pupitre.commiteur}.get(morceaux[0])
        return lire is not None and lire(morceaux[1]) is not None

    def _traiter_post(self):
        if not self._cle_d_un_outil() and not self._autorise():
            # Un geste de la section « Mise à jour » se consigne même refusé
            # ici, avant sa garde (M4 : chaque clic au journal).
            self._noter_geste_sans_jeton(urlparse(self.path).path)
            self._json(401, {"erreur": "jeton manquant ou invalide"})
            return

        chemin = urlparse(self.path).path
        morceaux = [p for p in chemin.split("/") if p]

        if morceaux == ["voix", "dictee"]:
            # **Avant** `_corps_json` : ce corps n'est pas du JSON, c'est un
            # son. Passer par le lecteur JSON le déclarerait illisible et
            # renverrait 400 sur une dictée parfaitement valide.
            self._dicter()
            return

        if len(morceaux) == 3 and morceaux[0] == "sessions" and morceaux[2] == "pieces-jointes":
            # Pièce jointe (2026-12-13) : le corps est le fichier, pas du JSON —
            # même raison que la dictée.
            self._post_piece_jointe(morceaux[1])
            return

        if morceaux and morceaux[0] == "terminal" and not self.deps.config.terminal_actif:
            self._json(404, {"erreur": "le terminal est éteint sur ce serveur (OBSIA_UI_TERMINAL=1 l'allume)"})
            return

        corps = self._corps_json()

        # Le routage : une route exacte (`ROUTES_POST`), une action de
        # session (`SESSIONS_POST`), puis les routes à préfixe, dont un
        # segment varie.
        gestion = ROUTES_POST.get(tuple(morceaux))
        if gestion is None and len(morceaux) == 3 and morceaux[0] == "sessions":
            gestion = SESSIONS_POST.get(morceaux[2])
        if gestion is not None:
            getattr(self, gestion)(chemin, morceaux, corps)
            return

        if (
            len(morceaux) == 3
            and morceaux[0] == "mcp"
            and morceaux[2] in ("activation", "desactivation")
        ):
            self._post_activation_mcp(chemin, morceaux, corps)
            return

        if morceaux and morceaux[0] == "versions":
            self._post_versions(chemin, morceaux, corps)
            return

        if morceaux and morceaux[0] == "fournisseurs":
            self._post_fournisseurs(chemin, morceaux, corps)
            return

        if len(morceaux) == 2 and morceaux[0] == "mcp-interface":
            self._post_mcp_interface(chemin, morceaux, corps)
            return

        if len(morceaux) == 2 and morceaux[0] == "mcp-commiter":
            self._post_mcp_commiter(chemin, morceaux, corps)
            return

        if len(morceaux) == 2 and morceaux[0] == "mcp-commande-longue":
            self._post_mcp_commande_longue(chemin, morceaux, corps)
            return

        if len(morceaux) in (4, 5) and morceaux[0] == "sessions" and morceaux[2] == "commande-longue":
            self._post_commande_longue(chemin, morceaux, corps)
            return

        # 4 : la décision, 5 : l'arrêt, 6 : la réponse à une écriture (T3b).
        if len(morceaux) in (4, 5, 6) and morceaux[0] == "sessions" and morceaux[2] == "sous-agent":
            self._post_sous_agent(chemin, morceaux, corps)
            return

        self._json(404, {"erreur": "route inconnue"})

    def _servir_sans_jeton(self, chemin: str, morceaux: list[str]) -> bool:
        """Sert un fichier de `FICHIERS_SANS_JETON` s'il en est un, et le
        dit ; sinon ne touche à rien."""
        # Les polices : chargées par `@font-face`, sans en-tête qui
        # porterait le jeton. Le nom doit être **dans** `POLICES` : aucun
        # chemin ne se construit depuis la requête (pas de traversée).
        if len(morceaux) == 2 and morceaux[0] == "fonts" and morceaux[1] in POLICES:
            fichier, type_contenu, entetes = os.path.join("fonts", morceaux[1]), "font/woff2", {}
        elif chemin in FICHIERS_SANS_JETON:
            fichier, type_contenu, entetes = FICHIERS_SANS_JETON[chemin]
        else:
            return False
        with open(os.path.join(DOSSIER_STATIQUE, fichier), "rb") as f:
            corps = f.read()
        # Tranche 2 (relecture, point 5) : un ETag marque le **contenu** du
        # fichier, recalculé à chaque demande — un fichier modifié change
        # d'ETag sans redémarrage. Le `Cache-Control: no-cache` reste : c'est
        # lui qui oblige le navigateur à revalider au lieu de servir une
        # version périmée ; l'ETag donne à cette revalidation quelque chose
        # à épargner — le `If-None-Match` rend 304, sans un octet de corps.
        etag = '"%s"' % hashlib.sha1(corps).hexdigest()
        presents = self.headers.get("If-None-Match", "")
        # Un `If-None-Match` peut porter une liste d'ETag ; on compare
        # jeton par jeton, et tout ce qui n'est pas l'ETag exact — inconnu ou
        # mal formé — rend le fichier entier en 200.
        if any(t.strip() == etag for t in presents.split(",")):
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            for nom, valeur in entetes.items():
                self.send_header(nom, valeur)
            self.end_headers()
            return True
        self.send_response(200)
        self.send_header("Content-Type", type_contenu)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("ETag", etag)
        for nom, valeur in entetes.items():
            self.send_header(nom, valeur)
        self.end_headers()
        self.wfile.write(corps)
        return True
