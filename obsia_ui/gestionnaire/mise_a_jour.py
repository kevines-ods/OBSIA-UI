"""La section « Mise à jour » — lire l'état du clone (U1), redémarrer (U2).

Le lecteur et la voie de redémarrage sont établis au démarrage
(`server.construire_serveur`). Les gestes (M3) passent tous par **une seule
garde**, `_garde_geste` (M4) : U3 la réutilise pour « Mettre à jour » et le
mode, sans la recopier.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import hmac
import json
import os
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

try:
    # POSIX seulement : le verrou du journal des gestes. Sous Windows, la
    # consignation continue sans verrou — jamais un ImportError sur une route.
    import fcntl
except ImportError:  # Windows
    fcntl = None

from .. import deploiement as module_deploiement
from .. import redemarrage as module_redemarrage

#: Chaque geste, et le mot que son corps doit porter dans `confirmation` :
#: la boîte de dialogue de la page ne suffit pas, le serveur le revérifie.
#: `passer` est le geste unique de la section « Tests » (lancer les suites).
CONFIRMATIONS = {"redemarrage": "redemarrer", "mode": "changer-de-mode",
                 "demande": "mettre-a-jour", "passer": "lancer-les-tests"}

#: Le journal des gestes, dans le dossier de données de l'interface : une
#: **copie** — ce qui a été déployé se lit dans la trace du déployeur et Git.
FICHIER_GESTES = "journal-des-gestes.jsonl"

#: Au-delà, le journal tourne : l'ancien passe en `.1` (un seul gardé).
TAILLE_MAX_JOURNAL = 256 * 1024

#: Le temps laissé à la réponse pour partir avant le geste.
DELAI_AVANT_GESTE = 0.5


def consigner_geste(dossier: str, geste: str, issue: str, raison: str = "",
                    fichier: bool = True) -> None:
    """Une ligne par clic, acceptée ou refusée, sur la sortie d'erreur (le
    journal du service) et, si `fichier`, au journal des gestes — borné par
    rotation. Un refus non authentifié ne va qu'à la sortie d'erreur : un
    anonyme ne remplit pas un fichier. Jamais le jeton."""
    ligne = {"horodatage": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "geste": geste,
             "issue": issue, "raison": raison}
    print(f"geste {geste} : {issue}" + (f" ({raison})" if raison else ""), file=sys.stderr)
    if not fichier:
        return
    try:
        os.makedirs(dossier, exist_ok=True)
        journal = os.path.join(dossier, FICHIER_GESTES)
        # Un verrou autour de la rotation et de l'écriture : deux gestes
        # simultanés ne tournent pas deux fois (l'archive .1 écrasée par un
        # journal neuf) et aucune ligne ne part dans un fichier renommé.
        # POSIX seulement : sous Windows (fcntl absent), consigné sans verrou,
        # en le disant — le geste lui-même ne perd jamais sa réponse.
        if fcntl is None:
            # Sous Windows : écrit sans verrou. La rotation est le seul geste
            # à risque : si un autre geste tient le journal au moment du
            # `os.replace` (PermissionError), elle est laissée au suivant —
            # la ligne, elle, est écrite quand même.
            print("journal des gestes : écrit sans verrou (fcntl absent sous Windows)",
                  file=sys.stderr)
            try:
                if os.path.exists(journal) and os.path.getsize(journal) > TAILLE_MAX_JOURNAL:
                    os.replace(journal, journal + ".1")
            except OSError:
                pass
            with open(journal, "a", encoding="utf-8") as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
            return
        with open(journal + ".verrou", "a") as verrou:
            fcntl.flock(verrou, fcntl.LOCK_EX)
            if os.path.exists(journal) and os.path.getsize(journal) > TAILLE_MAX_JOURNAL:
                os.replace(journal, journal + ".1")
            with open(journal, "a", encoding="utf-8") as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"journal des gestes illisible : {exc}", file=sys.stderr)


class MiseAJourMixin:
    """La section « Mise à jour » du menu de configuration."""

    def _get_mise_a_jour(self, chemin: str, morceaux: list[str]) -> None:
        """GET /mise-a-jour — l'état du clone qui sert l'interface ; une
        supposition qui échoue se rend en refus nommé (`refus`), en 200 :
        c'est un état à afficher, pas une erreur de la requête. Le
        redémarrage s'y ajoute toujours, même sans dépôt (M1)."""
        etat = self.deps.mise_a_jour.etat()
        etat["redemarrage"] = self.deps.redemarrage.etat()
        # Quand ce processus a démarré : la page sait qu'un redémarrage a
        # abouti quand cette date change, pas seulement quand le serveur répond.
        etat["demarre_a"] = module_redemarrage.DEMARRE_A
        # U3 : le mode et « Mettre à jour », et la demande suivie par son
        # identifiant (`?demande=<id>`) — sa ligne de trace, ou « en attente ».
        etat["deploiement"] = self.deps.deploiement.etat()
        identifiant = parse_qs(urlparse(self.path).query).get("demande", [""])[0]
        if module_deploiement.FORME_IDENTIFIANT.match(identifiant):
            ligne = self.deps.deploiement.ligne_de_trace(identifiant)
            etat["demande"] = {"id": identifiant, "ligne": ligne, "en_attente": ligne is None}
        self._json(200, etat)

    def _get_geste_refuse(self, chemin: str, morceaux: list[str]) -> None:
        """Un geste ne se fait jamais en GET (M4) : 405, et c'est consigné."""
        consigner_geste(self.deps.config.dossier_donnees, morceaux[-1], "refusé", "méthode GET")
        self._json(405, {"erreur": "ce geste ne se fait qu'en POST", "code": "methode"})

    def _noter_geste_sans_jeton(self, chemin: str) -> None:
        """Appelé par le socle sur tout POST sans jeton valable : s'il visait
        un geste, le refus se consigne comme les autres."""
        morceaux = [p for p in chemin.split("/") if p]
        if len(morceaux) == 2 and morceaux[0] in ("mise-a-jour", "tests") and morceaux[1] in CONFIRMATIONS:
            consigner_geste(self.deps.config.dossier_donnees, morceaux[1], "refusé", "sans jeton", fichier=False)

    def _garde_geste(self, geste: str, corps: dict) -> bool:
        """La garde unique des gestes (M4), commune à U2 et U3. Vrai si le
        geste passe ; sinon la réponse est déjà partie, et le refus consigné.

        - POST seulement : la route n'existe qu'en POST (le GET est refusé
          par `_get_geste_refuse`) ;
        - le jeton **en en-tête**, jamais dans l'URL — une URL se recopie,
          s'historise et se journalise ;
        - le mot de confirmation du geste dans le corps, vérifié ici."""
        dossier = self.deps.config.dossier_donnees
        if "token" in parse_qs(urlparse(self.path).query):
            consigner_geste(dossier, geste, "refusé", "jeton dans l'URL")
            self._json(400, {"erreur": "le jeton ne passe pas dans l'URL pour un geste : en-tête Authorization seulement",
                             "code": "jeton-dans-url"})
            return False
        recu = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not recu or not hmac.compare_digest(recu.encode("utf-8"), self.deps.config.jeton.encode("utf-8")):
            consigner_geste(dossier, geste, "refusé", "jeton absent de l'en-tête")
            self._json(401, {"erreur": "jeton manquant ou invalide", "code": "jeton"})
            return False
        if corps.get("confirmation") != CONFIRMATIONS[geste]:
            consigner_geste(dossier, geste, "refusé", "sans confirmation")
            self._json(400, {"erreur": f"geste non confirmé : le corps doit porter "
                                       f"« confirmation »: « {CONFIRMATIONS[geste]} »", "code": "confirmation"})
            return False
        return True

    def _post_redemarrage(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """POST /mise-a-jour/redemarrage — la réponse part **avant** le geste,
        lancé hors du fil de la requête : le processus qui répond va mourir."""
        if not self._garde_geste("redemarrage", corps):
            return
        lanceur = self.deps.redemarrage
        dossier = self.deps.config.dossier_donnees
        if lanceur.voie is None:
            consigner_geste(dossier, "redemarrage", "refusé", "aucune voie : " + ", ".join(lanceur.raisons))
            self._json(409, {"erreur": "l'interface ne sait pas comment elle a été lancée",
                             "code": "sans-lanceur", "raisons": lanceur.raisons})
            return
        consigner_geste(dossier, "redemarrage", "accepté", lanceur.voie + (f" {lanceur.unite}" if lanceur.unite else ""))
        self._json(202, {"redemarrage": "en-cours", "voie": lanceur.voie, "unite": lanceur.unite})
        self.wfile.flush()

        def plus_tard():
            time.sleep(DELAI_AVANT_GESTE)
            module_redemarrage.lancer(
                lanceur, dossier,
                noter=lambda echec: consigner_geste(dossier, "redemarrage", "échec", echec))

        threading.Thread(target=plus_tard, daemon=True).start()

    def _post_mode(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """POST /mise-a-jour/mode — écrit OBSIA_UI_MISE_A_JOUR dans le fichier de
        réglages que l'interface et le déployeur partagent (M2)."""
        if not self._garde_geste("mode", corps):
            return
        dossier = self.deps.config.dossier_donnees
        mode = corps.get("mode")
        if mode not in module_deploiement.MODES:
            consigner_geste(dossier, "mode", "refusé", f"mode inconnu : {str(mode)[:20]}")
            self._json(400, {"erreur": "le mode est « auto » ou « manuel »", "code": "mode-inconnu"})
            return
        deploiement = self.deps.deploiement
        etat = deploiement.etat()
        if not etat["mode_modifiable"]:
            consigner_geste(dossier, "mode", "refusé", ", ".join(etat["raisons_mode"]))
            self._json(409, {"erreur": "le mode ne peut pas être changé d'ici", "code": "mode-indisponible",
                             "raisons": etat["raisons_mode"]})
            return
        try:
            copie, restauration = module_deploiement.ecrire_mode(deploiement.contexte()["reglages"], mode)
        except module_deploiement.RefusMode as exc:
            consigner_geste(dossier, "mode", "refusé", exc.code)
            self._json(409, {"erreur": "le mode n'a pas été écrit", "code": exc.code, "raisons": [exc.code]})
            return
        if copie is None:
            consigner_geste(dossier, "mode", "accepté", f"déjà {mode} : rien à écrire")
            self._json(200, {"mode": mode, "deja": True, "message": f"déjà {mode}"})
            return
        consigner_geste(dossier, "mode", "accepté", f"{mode} (copie : {copie})")
        self._json(200, {"mode": mode, "copie": copie, "restauration": restauration})

    def _post_demande(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """POST /mise-a-jour/demande — « Mettre à jour » (M3) : une demande
        déposée, le déployeur lancé dans sa propre unité. 202 : la réponse
        dit « en attente » ; la trace dira le verdict, sous cet identifiant."""
        if not self._garde_geste("demande", corps):
            return
        dossier = self.deps.config.dossier_donnees
        deploiement = self.deps.deploiement
        etat = deploiement.etat()
        if not etat["disponible"]:
            consigner_geste(dossier, "demande", "refusé", ", ".join(etat["raisons"]))
            self._json(409, {"erreur": "« Mettre à jour » n'est pas possible d'ici", "code": "deploiement-indisponible",
                             "raisons": etat["raisons"]})
            return
        try:
            identifiant = deploiement.demander()
        except OSError as exc:
            consigner_geste(dossier, "demande", "échec", type(exc).__name__)
            self._json(500, {"erreur": f"la demande n'a pas pu être déposée ({type(exc).__name__})", "code": "demande-impossible"})
            return
        consigner_geste(dossier, "demande", "accepté", f"demande {identifiant}")
        self._json(202, {"id": identifiant, "etat": "en-attente"})
