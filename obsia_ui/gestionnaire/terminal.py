"""Le terminal de l'interface, son flux, et la dictée vocale.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import base64
import binascii
import time
from urllib.parse import parse_qs, urlparse
from .. import reglages_voix, terminal, voix
from .commun import CorpsInvalide, FRAPPE_MAX

class TerminalMixin:
    """Le terminal de l'interface, son flux, et la dictée vocale."""

    def _get_terminal(self, chemin: str, morceaux: list[str]) -> None:
        # US-16 : le terminal de l'utilisateur sur la machine d'hébergement. Il n'est **jamais**
        # requis pour le reste, et l'interface ne l'annonce à aucun agent :
        # ce sont deux routes pour **lui**, pas une capacité ACP.
        courant = self.deps.terminaux.courant
        self._json(
            200,
            {
                "ouvert": courant is not None and courant.vivant,
                "curseur": courant.curseur if courant is not None else 0,
            },
        )
        return

    def _get_sortie_terminal(self, chemin: str, morceaux: list[str]) -> None:
        # US-16 : la seconde des deux routes du terminal (voir _get_terminal).
        self._flux_du_terminal()
        return

    def _post_terminal(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._ouvrir_terminal()

    def _ouvrir_terminal(self) -> None:
        """Ouvre le terminal, ou rend celui qui tourne déjà (US-16).

        Un seul par interface, et c'est le registre qui le tient : une page
        rechargée trois fois ne doit pas laisser trois shells sur la machine d'hébergement. Un
        second appel n'est donc pas une erreur — il dit seulement qu'il n'a
        rien créé.
        """
        try:
            courant, nouveau = self.deps.terminaux.ouvrir()
        except terminal.TerminalIndisponible as exc:
            # Windows n'a pas de pty : la fonctionnalité s'éteint nommée
            # (501), pas en panne (500) ni en silence.
            self._json(
                501,
                {"erreur": f"le terminal n'existe pas sur cette machine : {exc}"},
            )
            return
        except OSError as exc:
            self._json(
                500,
                {"erreur": f"le terminal n'a pas pu s'ouvrir sur cette machine : {exc}"},
            )
            return
        self._json(
            201 if nouveau else 200,
            {
                "ouvert": True,
                "nouveau": nouveau,
                "curseur": courant.curseur,
                "vivant": courant.vivant,
            },
        )

    def _pilotage_du_terminal(self, quoi: str, corps: dict) -> None:
        """Frappe, taille, fermeture — les trois gestes de l'utilisateur.

        Chaque refus est nommé : pas de terminal ouvert (404), frappe qui
        n'est pas des octets en base64 (400), taille hors de ce qu'un pty
        encode (400), terminal qui n'accepte plus d'écriture parce qu'il est
        mort (409). Rien ne tombe en silence.

        La fermeture est le seul geste qui n'exige qu'un terminal *présent* :
        un shell déjà sorti de lui-même est exactement ce qu'on veut fermer.
        L'exiger vivant rendrait le bouton « Fermer » du tiroir inopérant
        après un `exit`, et le mort resterait dans le registre.
        """
        courant = self.deps.terminaux.courant
        if courant is None:
            self._json(
                404,
                {"erreur": "aucun terminal ouvert : ouvrez-le avant de le piloter"},
            )
            return

        if quoi == "fermeture":
            self._json(200, {"ferme": self.deps.terminaux.fermer()})
            return

        if not courant.vivant:
            self._json(
                404,
                {"erreur": "aucun terminal ouvert : ouvrez-le avant de le piloter"},
            )
            return

        if quoi == "frappe":
            brut = corps.get("octets")
            if not isinstance(brut, str):
                self._json(
                    400,
                    {"erreur": "frappe sans octets : la page envoie ses frappes en base64"},
                )
                return
            try:
                donnees = base64.b64decode(brut, validate=True)
            except (binascii.Error, ValueError):
                self._json(400, {"erreur": "frappe illisible : base64 attendu"})
                return
            if not donnees:
                self._json(400, {"erreur": "frappe vide : rien n'a été envoyé au shell"})
                return
            if len(donnees) > FRAPPE_MAX:
                self._json(
                    400,
                    {
                        "erreur": (
                            f"frappe trop longue : {len(donnees)} octets, "
                            f"maximum {FRAPPE_MAX} par envoi"
                        )
                    },
                )
                return
            try:
                courant.ecrire(donnees)
            except terminal.TerminalFerme as exc:
                self._json(409, {"erreur": str(exc)})
                return
            self._json(200, {"ecrit": len(donnees)})
            return

        lignes = corps.get("lignes")
        colonnes = corps.get("colonnes")
        # `isinstance(True, int)` est vrai : un booléen passerait pour une
        # taille. On l'écarte nommément, sinon `true` vaut 1 sans que
        # personne ne l'ait décidé.
        if (
            isinstance(lignes, bool)
            or isinstance(colonnes, bool)
            or not isinstance(lignes, int)
            or not isinstance(colonnes, int)
        ):
            self._json(
                400,
                {"erreur": "taille attendue : deux entiers, lignes et colonnes"},
            )
            return
        if not 1 <= lignes <= terminal.TAILLE_MAX or not 1 <= colonnes <= terminal.TAILLE_MAX:
            self._json(
                400,
                {
                    "erreur": (
                        f"taille hors bornes : chaque valeur va de 1 à "
                        f"{terminal.TAILLE_MAX} (un pty encode 16 bits), "
                        f"reçu {lignes} x {colonnes}"
                    )
                },
            )
            return
        courant.redimensionner(lignes, colonnes)
        self._json(200, {"lignes": lignes, "colonnes": colonnes})

    def _post_pilotage_terminal(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._pilotage_du_terminal(morceaux[1], corps)

    def _flux_du_terminal(self) -> None:
        """Le flux de sortie du terminal, en SSE — le même sens unique que les sessions.

        L'aller se fait par `POST /terminal/frappe`, le retour par ici : c'est
        ce qui évite un WebSocket, et donc une dépendance, pour un besoin que
        le flux existant couvre. Le curseur `?depuis=` permet de reprendre
        après une coupure sans rediffuser l'écran depuis le début ; quand la
        reprise est trop tardive, l'événement le dit (`perdu`) au lieu de
        recoller un morceau de sortie au milieu.
        """
        demandes = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        depuis_brut = demandes.get("depuis", [""])[0]
        try:
            depuis = int(depuis_brut) if depuis_brut else None
        except ValueError:
            self._json(400, {"erreur": f"curseur illisible : {depuis_brut!r}"})
            return
        if depuis is not None and depuis < 0:
            self._json(400, {"erreur": f"curseur négatif : {depuis}"})
            return

        courant = self.deps.terminaux.courant
        if courant is None:
            self._json(404, {"erreur": "aucun terminal ouvert : ouvrez-le d'abord"})
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        dernier_envoi = time.monotonic()
        try:
            while True:
                sortie = courant.lire(depuis)
                depuis = sortie.curseur
                if sortie.octets or sortie.perdu:
                    self._envoyer_evenement(
                        {
                            "curseur": sortie.curseur,
                            "octets": base64.b64encode(sortie.octets).decode("ascii"),
                            "perdu": sortie.perdu,
                            "vivant": courant.vivant,
                        }
                    )
                    dernier_envoi = time.monotonic()
                if not courant.vivant:
                    self._envoyer_evenement(
                        {
                            "curseur": depuis,
                            "octets": "",
                            "perdu": False,
                            "vivant": False,
                            "fin": True,
                            "code": courant.code_sortie,
                        }
                    )
                    return
                if time.monotonic() - dernier_envoi > 15:
                    # Battement nommé (2026-11-19), comme le flux du fil : la
                    # page l'écoute et voit ainsi un flux mort sans fermeture.
                    self.wfile.write(b"event: ping\ndata: {}\n\n")
                    self.wfile.flush()
                    dernier_envoi = time.monotonic()
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            # La page s'est fermée ou a rechargé : le shell continue de
            # tourner — il est à l'utilisateur, pas à l'onglet qui l'a ouvert.
            pass

    def _get_voix(self, chemin: str, morceaux: list[str]) -> None:
        # L'état des deux services, tel que l'écran doit le dire :
        # configuré ou non, sous quel nom, à quelle adresse. Il ne
        # sonde rien (voir voix.etat) — l'écran s'ouvre vite, et la
        # panne se dit au geste.
        self._json(200, voix.etat(self._config_voix()))
        return

    def _registre_voix(self) -> reglages_voix.Registre:
        return reglages_voix.Registre(self.deps.config.dossier_donnees)

    def _config_voix(self):
        # Les réglages de Configuration → Voix par-dessus l'environnement, relus
        # à chaque geste : un réglage enregistré vaut sans redémarrage.
        return reglages_voix.appliquer(self.deps.config, self._registre_voix())

    def _get_reglages_voix(self, chemin: str, morceaux: list[str]) -> None:
        self._json(200, reglages_voix.decrire(self.deps.config, self._registre_voix()))

    def _post_reglages_voix(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        try:
            self._registre_voix().enregistrer(corps)
        except reglages_voix.ReglageRefuse as exc:
            self._json(400, {"erreur": str(exc)})
            return
        self._json(200, reglages_voix.decrire(self.deps.config, self._registre_voix()))

    def _post_test_voix(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._json(200, reglages_voix.tester(self.deps.config, self._registre_voix()))

    def _dicter(self) -> None:
        """Un fichier audio entre, du texte sort (US-28, phase 16).

        Le corps est **brut** : un son, pas du JSON. Le nom du fichier
        arrive dans `X-Nom-Fichier`, son type dans `Content-Type` — le
        service de reconnaissance vocale s'en sert pour décoder, et sans
        type il refuserait.

        Trois échecs, trois codes, et **jamais** un tour perdu : le message
        déjà tapé reste dans la zone de l'écran, c'est l'appel qui échoue,
        pas la saisie.
        """
        try:
            contenu = self._corps_brut(voix.TAILLE_MAX)
        except CorpsInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        nom_fichier = self.headers.get("X-Nom-Fichier", "dictee.webm")
        type_mime = self.headers.get("Content-Type", "application/octet-stream")
        try:
            texte = voix.transcrire(self._config_voix(), contenu, nom_fichier, type_mime)
        except voix.ServiceVocalInjoignable as exc:
            # 503 : le service manque, pas la demande. L'écran lit `service`
            # pour dire **lequel** et ne perd pas la zone de message.
            self._json(
                503,
                {"erreur": str(exc), "service": exc.nom, "adresse": exc.service},
            )
            return
        except voix.DicteeVide as exc:
            self._json(422, {"erreur": str(exc), "service": voix.NOM_DICTEE})
            return
        except voix.ReponseInattendue as exc:
            self._json(502, {"erreur": str(exc), "service": voix.NOM_DICTEE})
            return
        self._json(200, {"texte": texte})

    def _post_ecoute(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._lire(corps.get("texte", ""))
