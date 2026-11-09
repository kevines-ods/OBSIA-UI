"""Les fournisseurs enregistrés une fois pour toutes (phase 18, tranche D, US-44).

Un fournisseur porte un nom, une adresse (une API compatible OpenAI : DeepSeek,
Mistral, OpenRouter, un serveur local…) et une clé. Une clé d'API est un secret
(contrat du coffre, §4) ; ce module en tient le contrat, non négociable :

- elle ne vit **pas** dans `fournisseurs.json` : ce fichier ne garde que le
  nom, l'adresse et l'identifiant. La clé va dans le fichier de service chiffré
  (`sops`+`age`, `secrets.py`), réécrit entier à chaque saisie ; aucun clair
  n'y touche le disque, pas même temporaire (contrat §4, solution §5) ;
- elle n'est **jamais rendue** : `public()` dit seulement si une clé est
  présente, d'où elle vient, et une empreinte — huit hexadécimaux d'un sha256 ;
- elle n'entre dans **aucun message** : les erreurs nomment le fournisseur.

Les clés arrivent au service par l'environnement (`sops exec-env`) : il les
relit dans `OBSIA_UI_CLE_<identifiant>`, et `saisir` les lui rend en réécrivant
son fichier de service. La variable `OBSIA_UI_OPENAI_API_KEY` reste le **repli**
quand un fournisseur n'a pas de clé enregistrée : jamais deux sources actives à
la fois, et `public()` dit laquelle est effective.
"""

from __future__ import annotations

import json
import os
import re
import stat
import tempfile
import threading
import uuid

from . import secrets as module_secrets

FICHIER = "fournisseurs.json"
#: Préfixe du champ `fournisseur` d'une session qui utilise un fournisseur
#: enregistré : `enregistre:<id>`.
PREFIXE = "enregistre:"
NOM_MAX = 60
#: Une clé plus courte se lirait presque entière dans ses quatre derniers
#: caractères : elle est refusée (relecture de la PR #60).
CLE_MIN = 12


class FournisseurInvalide(ValueError):
    """Un fournisseur mal formé — la raison dit quoi corriger."""


class FournisseursIllisibles(Exception):
    """Le fichier des fournisseurs existe mais ne se lit pas. Jamais lu comme
    vide : la prochaine écriture effacerait alors toutes les clés sans un mot
    (relecture de la PR #60). Le message nomme le fichier."""


class Registre:
    def __init__(self, dossier_donnees: str, secrets=None):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()
        #: Le fichier de service chiffré ; remplaçable pour éprouver le registre
        #: sans sops (les tests passent un faux).
        self.secrets = secrets if secrets is not None else module_secrets

    # --- lecture et écriture du fichier -----------------------------------

    def _lire(self) -> list[dict]:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            raise FournisseursIllisibles(
                f"Le fichier des fournisseurs {self.chemin} ne se lit pas ({type(exc).__name__}). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré : vos clés y sont peut-être encore."
            ) from exc
        if not isinstance(donnees, dict) or not isinstance(donnees.get("fournisseurs", []), list):
            raise FournisseursIllisibles(
                f"Le fichier des fournisseurs {self.chemin} n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré."
            )
        return [d for d in donnees.get("fournisseurs", []) if isinstance(d, dict) and d.get("id")]

    @staticmethod
    def _sans_cle(fournisseur: dict) -> dict:
        """Ce qui va dans `fournisseurs.json` : jamais la clé."""
        return {cle: valeur for cle, valeur in fournisseur.items() if cle != "cle"}

    def _ecrire(self, fournisseurs: list[dict]) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        # Le temporaire naît en 600 (`mkstemp`) : la clé n'est jamais, même un
        # instant, dans un fichier lisible par d'autres.
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".fournisseurs.", suffix=".tmp")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"fournisseurs": [self._sans_cle(f) for f in fournisseurs]}, f,
                          ensure_ascii=False, indent=2)
            os.chmod(temporaire, 0o600)
            os.replace(temporaire, self.chemin)
        except BaseException:
            try:
                os.remove(temporaire)
            except OSError:
                pass
            raise

    def avertissement_droits(self) -> str:
        """Un message si le fichier est lisible par d'autres que son
        propriétaire — dit, jamais bloquant ; vide sinon."""
        try:
            mode = stat.S_IMODE(os.stat(self.chemin).st_mode)
        except OSError:
            return ""
        if mode & 0o077:
            return (f"Le fichier de clés {self.chemin} est en {oct(mode)[2:]} : il devrait être en 600 "
                    f"(lisible par vous seul). Corrigez avec : chmod 600 {self.chemin}")
        return ""

    # --- ce qu'on montre --------------------------------------------------

    def cle_effective(self, fournisseur: dict, cle_environnement: str = "", adresse_environnement: str = "") -> tuple[str, str]:
        """(clé, source) — la clé du fichier de service (« fichier »), sinon
        celle restée en clair dans un ancien registre (« clair-a-migrer »,
        jamais « fichier » : elle n'est pas encore à sa place), sinon celle de
        l'environnement **seulement si le fournisseur pointe la même adresse**
        que `OBSIA_UI_OPENAI_BASE_URL` : la clé d'un service ne part jamais chez
        un autre (relecture de la PR #60)."""
        cle = self.secrets.cles().get(fournisseur["id"]) or ""
        if cle:
            return cle, "fichier"
        en_clair = fournisseur.get("cle") or ""
        if en_clair:
            return en_clair, "clair-a-migrer"
        meme_service = fournisseur.get("adresse", "").rstrip("/") == (adresse_environnement or "").rstrip("/")
        if cle_environnement and meme_service:
            return cle_environnement, "environnement"
        return "", "aucune"

    def cles_connues(self) -> dict[str, str]:
        """Les clés du fichier de service, plus celles qu'un ancien
        `fournisseurs.json` porte encore en clair — le temps que `migrer()` les
        reprenne (et seulement si le fichier de service est disponible)."""
        connues = dict(self.secrets.cles())
        for fournisseur in self._lire():
            if fournisseur.get("cle"):
                connues.setdefault(fournisseur["id"], fournisseur["cle"])
        return connues

    def public(self, fournisseur: dict, cle_environnement: str = "", adresse_environnement: str = "") -> dict:
        cle, source = self.cle_effective(fournisseur, cle_environnement, adresse_environnement)
        return {
            "id": fournisseur["id"],
            "nom": fournisseur.get("nom", ""),
            "adresse": fournisseur.get("adresse", ""),
            "cle": {"presente": bool(cle),
                    "empreinte": (self.secrets.empreinte(cle)
                                  if len(cle) >= CLE_MIN else ""),
                    "source": source},
        }

    def lister(self, cle_environnement: str = "", adresse_environnement: str = "") -> list[dict]:
        with self._verrou:
            return [self.public(f, cle_environnement, adresse_environnement) for f in self._lire()]

    # Toutes les écritures passent par l'instance unique du serveur, dont le
    # verrou couvre lire-modifier-écrire ; une autre instance ne fait que lire,
    # et `os.replace` lui rend l'ancien ou le nouveau fichier entier.

    def obtenir(self, identifiant: str) -> dict | None:
        """Le fournisseur **avec sa clé** — pour construire la connexion, jamais
        pour une réponse."""
        with self._verrou:
            return next((f for f in self._lire() if f["id"] == identifiant), None)

    # --- ce qu'on change --------------------------------------------------

    @staticmethod
    def _valider(nom: object, adresse: object) -> tuple[str, str]:
        nom = " ".join(str(nom or "").split())
        adresse = str(adresse or "").strip().rstrip("/")
        if not nom:
            raise FournisseurInvalide("le nom est vide")
        if len(nom) > NOM_MAX:
            raise FournisseurInvalide(f"le nom dépasse {NOM_MAX} caractères")
        if not re.match(r"^https?://[^\s/]+", adresse):
            raise FournisseurInvalide("l'adresse doit commencer par http:// ou https:// (ex. https://api.deepseek.com/v1)")
        if "@" in adresse.split("://", 1)[1].split("/", 1)[0]:
            # Une clé glissée dans l'adresse (https://clé@hôte/…) sortirait par
            # ce champ, qui s'affiche : elle va dans le champ clé.
            raise FournisseurInvalide("l'adresse ne doit pas contenir d'identifiant ni de clé (pas de « @ ») : mettez la clé dans son champ")
        return nom, adresse

    def _ranger(self, cles: dict[str, str]) -> None:
        """Réécrit le fichier de service. Lève `SecretsIndisponibles` — et dans
        ce cas rien n'a été écrit, ni là, ni dans le registre."""
        self.secrets.enregistrer(cles)

    def migrer(self) -> str:
        """Reprend, une fois, les clés qu'un registre d'avant la règle §4 porte
        encore en clair : elles passent dans le fichier de service, puis sont
        effacées de `fournisseurs.json`.

        Rend la ligne à journaliser — le nombre de clés reprises, jamais leur
        nom ni leur valeur — ou la chaîne vide s'il n'y avait rien à faire. Si
        le fichier de service n'est pas disponible (témoin absent ou d'un autre
        service, sops absent), rien n'est touché : `public()` dit alors
        `source: "clair-a-migrer"` et l'écran invite à ressaisir la clé.
        """
        with self._verrou:
            try:
                tous = self._lire()
            except FournisseursIllisibles:
                # Un registre cassé ne doit pas empêcher le service de démarrer :
                # la migration attend qu'il soit réparé, et le panneau le dit.
                return ""
            en_clair = [fournisseur for fournisseur in tous if fournisseur.get("cle")]
            if not en_clair:
                return ""
            connues = dict(self.secrets.cles())
            for fournisseur in en_clair:
                connues[fournisseur["id"]] = fournisseur["cle"]
            try:
                self._ranger(connues)
            except module_secrets.SecretsIndisponibles:
                return ""
            # `_ecrire` ne garde que nom, adresse et identifiant : la clé quitte
            # le JSON maintenant qu'elle est chiffrée. Un échec d'écriture — disque
            # plein, dossier en lecture seule — ne doit pas empêcher le service de
            # démarrer : la clé est déjà au fichier de service, le JSON la porte
            # encore, et le démarrage suivant reprend la migration.
            try:
                self._ecrire(tous)
            except OSError:
                return ""
            return (f"{len(en_clair)} clé(s) de fournisseur restée(s) en clair dans "
                    f"{self.chemin} : versée(s) dans le fichier de service, puis "
                    f"effacée(s) de ce fichier")

    def enregistrer(self, nom: object, adresse: object, cle: object) -> dict:
        """Ajoute un fournisseur. La clé part dans le fichier de service chiffré,
        **avant** que le registre ne soit écrit : un échec de sops ne laisse donc
        ni fournisseur sans clé ni clé sans fournisseur."""
        nom, adresse = self._valider(nom, adresse)
        cle = str(cle or "").strip()
        if cle and len(cle) < CLE_MIN:
            raise FournisseurInvalide(f"la clé est trop courte ({len(cle)} caractères, {CLE_MIN} au moins) : vérifiez qu'elle est entière")
        with self._verrou:
            identifiant = uuid.uuid4().hex[:12]
            if cle:
                connues = self.cles_connues()
                connues[identifiant] = cle
                self._ranger(connues)
            fournisseur = {"id": identifiant, "nom": nom, "adresse": adresse, "cle": cle}
            tous = self._lire()
            tous.append(fournisseur)
            self._ecrire(tous)
        return fournisseur

    def effacer_cle(self, identifiant: str) -> dict | None:
        with self._verrou:
            tous = self._lire()
            trouve = next((f for f in tous if f["id"] == identifiant), None)
            if trouve is None:
                return None
            connues = self.cles_connues()
            if identifiant in connues:
                connues.pop(identifiant)
                self._ranger(connues)
            trouve["cle"] = ""
            self._ecrire(tous)
            return trouve

    def supprimer(self, identifiant: str) -> bool:
        with self._verrou:
            tous = self._lire()
            restants = [f for f in tous if f["id"] != identifiant]
            if len(restants) == len(tous):
                return False
            connues = self.cles_connues()
            if identifiant in connues:
                connues.pop(identifiant)
                self._ranger(connues)
            self._ecrire(restants)
            return True
