"""La disposition de l'interface (phase 20, tranches C2 et D, US-52 et US-53).

Une disposition, c'est un **réglage** : un preset (les largeurs des colonnes,
choisies d'avance) et, par colonne, la liste ordonnée des modules qui s'y
partagent la hauteur à parts égales. Elle vit dans `disposition.json`, au
**dossier de données** de l'interface — jamais dans le coffre, jamais dans le
dépôt (critère 16).

Ce que ce module tient :

- les **cinq dispositions toutes faites** : deux-fil-large, trois-fil-centre,
  trois-egales, quatre-egales, une-colonne-fil-seul ;
- la **disposition par défaut** : deux colonnes, conversations à gauche, le fil
  sur le reste — elle sert la conversation d'abord ;
- le **fil est obligatoire** : une disposition sans le fil est refusée, la
  conversation ne disparaît jamais sans un mot ;
- un module n'apparaît qu'**une fois** : un doublon est refusé ;
- les **copies propres** (tranche D, US-53) : une par chantier
  (`chantier:<carnet>`) ou par session sans chantier (`session:<id>`), rangées
  sous la clé `propres` du même fichier. Un chantier ou une session sans copie
  suit le défaut global. « Revenir au défaut » efface la copie.
- ce module ne lit pas le coffre. Quels modules existent, c'est la page qui le
  sait ; le serveur valide seulement la forme et la présence du fil. **L'existence
  d'une cible aussi est une affaire de serveur** (`server.py` résout le chantier
  et connaît les sessions) : ce module valide la forme de la cible, pas son
  existence.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading

FICHIER = "disposition.json"

#: Les cinq dispositions toutes faites : preset → largeurs des colonnes (CSS grid).
PRESETS: dict[str, list[str]] = {
    "deux-fil-large": ["minmax(0, 1fr)", "minmax(0, 3fr)"],
    "trois-fil-centre": ["minmax(0, 1fr)", "minmax(0, 2fr)", "minmax(0, 1fr)"],
    "trois-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
    "quatre-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
    "une-colonne-fil-seul": ["minmax(0, 1fr)"],
}

#: La disposition par défaut : deux colonnes, conversations à gauche, le fil sur le reste.
PAR_DEFAUT: dict = {"preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]}

#: Le module qui porte la conversation : obligatoire dans toute disposition.
FIL = "fil"

#: Le module des conversations : obligatoire dans toute disposition
#: (US-70, phase 24, tranche E4) — le suivi des conversations ne disparaît
#: jamais sans un mot, comme le fil.
CONVERSATIONS = "conversations"

#: Les modules obligatoires dans toute disposition : le fil et les conversations.
OBLIGATOIRES = (FIL, CONVERSATIONS)

#: Le message d'erreur levé quand « conversations » manque — la migration
#: d'avant E4 (dans `_lire`) se déclenche sur cette chaîne exacte (relecture
#: #90, FAIBLE 8 : ne pas reformuler sans mettre à jour le test de migration).
MSG_CONVERSATIONS_OBLIGATOIRE = (
    "Le module Conversations est obligatoire : le suivi des conversations "
    "ne disparaît jamais sans un mot."
)

#: Les deux préfixes d'une cible de copie propre (tranche D, US-53).
PREFIXES_CIBLE = ("chantier", "session")


class DispositionInvalide(ValueError):
    """Une disposition mal formée — la raison dit quoi corriger."""


class CibleInvalide(ValueError):
    """Une cible de copie propre mal formée — la raison dit quoi corriger."""


class CibleSansCopie(LookupError):
    """La cible n'a aucune copie propre — « revenir au défaut » n'a rien à effacer.

    `LookupError`, pas `KeyError` : `str(KeyError("msg"))` entoure le message
    de quotes, et le message partirait doublement cité à l'utilisateur.
    """


class DispositionIllisible(Exception):
    """Le fichier existe mais ne se lit pas. Jamais lu comme vide : la
    prochaine écriture effacerait le réglage sans un mot.

    Le message ne porte **pas** le chemin du fichier : il est destiné à
    l'utilisateur, et le chemin est une affaire de serveur. L'attribut
    `chemin` est là pour le journal (relecture #84, 5e passe, FAIBLE-1 :
    un chemin contenant une espace fuyait le masquage côté page)."""

    def __init__(self, message: str, chemin: str):
        super().__init__(message)
        self.chemin = chemin


def valider(disposition: dict, modules_connus: list[str] | None = None) -> dict:
    """Valide une disposition ; lève `DispositionInvalide` avec la raison.

    `modules_connus` est la liste des modules que la page déclare ; si elle
    est fournie, un module inconnu est refusé. Le serveur ne connaît pas les
    modules — il valide la forme et la présence du fil.
    """
    if not isinstance(disposition, dict):
        raise DispositionInvalide("Une disposition est un objet : {\"preset\": …, \"colonnes\": [[…], …]}.")
    preset = disposition.get("preset")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise DispositionInvalide(
            f"Disposition inconnue : « {preset} ». Choisissez parmi : {', '.join(sorted(PRESETS))}."
        )
    colonnes = disposition.get("colonnes")
    if not isinstance(colonnes, list) or not colonnes:
        raise DispositionInvalide("Une disposition porte au moins une colonne : {\"colonnes\": [[…]]}.")
    # Le nombre de colonnes doit correspondre au preset.
    if len(colonnes) != len(PRESETS[preset]):
        raise DispositionInvalide(
            f"La disposition « {preset} » porte {len(PRESETS[preset])} colonne(s) ; "
            f"vous en avez donné {len(colonnes)}."
        )
    vus: set[str] = set()
    for i, colonne in enumerate(colonnes):
        if not isinstance(colonne, list):
            raise DispositionInvalide(f"La colonne {i + 1} n'est pas une liste de modules.")
        for id_module in colonne:
            if not isinstance(id_module, str) or not id_module:
                raise DispositionInvalide(f"La colonne {i + 1} porte un module sans nom.")
            if id_module in vus:
                raise DispositionInvalide(
                    f"Le module « {id_module} » apparaît deux fois : un module n'a qu'une place."
                )
            vus.add(id_module)
            if modules_connus is not None and id_module not in modules_connus:
                raise DispositionInvalide(f"Module inconnu : « {id_module} ».")
    if FIL not in vus:
        raise DispositionInvalide(
            "Le fil est obligatoire : la conversation ne disparaît jamais sans un mot."
        )
    # US-70 (phase 24, tranche E4) : le module Conversations est obligatoire
    # aussi — le suivi des conversations ne disparaît jamais sans un mot.
    if CONVERSATIONS not in vus:
        raise DispositionInvalide(MSG_CONVERSATIONS_OBLIGATOIRE)
    return {"preset": preset, "colonnes": [list(c) for c in colonnes]}


def valider_cible(cible) -> str:
    """Valide la forme d'une cible de copie propre ; lève `CibleInvalide`.

    Une cible, c'est `chantier:<carnet>` ou `session:<id>`. Le carnet est un
    chemin **relatif** au coffre : jamais absolu, jamais un `..` — la cible sert
    de clé dans un document JSON, pas de nom de fichier, mais une forme uniforme
    évite les cibles ambiguës. L'**existence** de la cible n'est pas vérifiée
    ici : c'est `server.py` qui résout le chantier et connaît les sessions.
    """
    if not isinstance(cible, str):
        raise CibleInvalide(
            "Une cible est une chaîne : « chantier:<carnet> » ou « session:<id> »."
        )
    prefixe, _, reste = cible.partition(":")
    if prefixe not in PREFIXES_CIBLE or not reste:
        raise CibleInvalide(
            f"Cible inconnue : « {cible} ». Attendu : « chantier:<carnet> » "
            "ou « session:<id> »."
        )
    if any(ord(c) < 32 for c in reste):
        raise CibleInvalide("La cible porte un caractère de contrôle.")
    if prefixe == "chantier":
        if reste.startswith("/") or reste.startswith("\\"):
            raise CibleInvalide(f"Le carnet est un chemin relatif au coffre : « {reste} ».")
        segments = reste.replace("\\", "/").split("/")
        if ".." in segments:
            raise CibleInvalide(f"Le carnet ne remonte pas hors du coffre : « {reste} ».")
    return cible


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    def _lire(self) -> dict:
        """Le document complet : `preset`, `colonnes` et `propres` (copies).

        Un fichier d'avant la tranche D (sans `propres`) se lit tel quel :
        `propres` vaut alors `{}`. Les entrées de `propres` ne sont **pas**
        validées ici — une entrée corrompue ne rend pas tout le fichier
        illisible, elle retombe sur le défaut à la lecture par cible, en le
        disant (tranche D, critère 4).
        """
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            # Copie profonde : `dict` ne copierait que la surface, et les listes
            # imbriquées resteraient celles du module — un `append` sur la
            # disposition courante modifierait le défaut pour tout le processus
            # (relecture #84, N1).
            return {**copy.deepcopy(PAR_DEFAUT), "propres": {}}
        except (OSError, ValueError) as exc:
            raise DispositionIllisible(
                f"Le fichier de disposition ne se lit pas ({type(exc).__name__}). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            ) from exc
        if not isinstance(donnees, dict):
            raise DispositionIllisible(
                "Le fichier de disposition n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            )
        # Une disposition d'avant C2, ou écrite à la main : on valide ce qu'on lit.
        try:
            valide = valider(donnees)
        except DispositionInvalide as exc:
            # US-70 (phase 24, tranche E4) : une disposition d'avant E4 peut ne
            # pas contenir « conversations » (le preset « une-colonne-fil-seul »
            # valait [["fil"]], et retirerModule("conversations") était permis).
            # On migre : ajouter « conversations » en tête de la première colonne
            # (en le retirant des autres, s'il y était), migrer aussi les copies
            # propres, puis re-valider. Si la migration échoue (autre problème),
            # le fichier reste illisible — on ne répare pas n'importe quoi en
            # silence.
            if str(exc) == MSG_CONVERSATIONS_OBLIGATOIRE:
                migre = self._migrer_avant_e4(donnees)
                if migre is None:
                    raise DispositionIllisible(
                        f"Le fichier de disposition n'a pas la forme attendue ({exc}). "
                        "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                        self.chemin,
                    ) from exc
                try:
                    valide = valider(migre)
                except DispositionInvalide as exc2:
                    raise DispositionIllisible(
                        f"Le fichier de disposition n'a pas la forme attendue ({exc2}). "
                        "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                        self.chemin,
                    ) from exc2
                # La migration a réussi : on réécrit le fichier pour qu'elle
                # persiste (le prochain _lire ne la refera pas). Une écriture
                # qui échoue (disque plein, lecture seule) ne rend pas la
                # lecture illisible : la migration reste en mémoire, elle
                # sera refaite à la prochaine lecture (relecture #90, FAIBLE 6).
                # L'échec est journalisé — pas avalé sans trace (3e passe, FAIBLE F).
                try:
                    self._ecrire(migre)
                except OSError as exc_ecriture:
                    print(
                        f"migration de disposition non persistée : {self.chemin} — {exc_ecriture}",
                        file=sys.stderr,
                    )
                donnees = migre
            else:
                raise DispositionIllisible(
                    f"Le fichier de disposition n'a pas la forme attendue ({exc}). "
                    "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                    self.chemin,
                ) from exc
        propres = donnees.get("propres", {})
        if not isinstance(propres, dict):
            raise DispositionIllisible(
                "Le fichier de disposition n'a pas la forme attendue "
                "(« propres » n'est pas un objet). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            )
        # MOYEN 1 (relecture #90) : migrer aussi les copies propres d'avant E4,
        # même quand le document global est valide — une copie sans
        # « conversations » serait sinon invalide à chaque lecture par cible.
        propres_migres = {}
        a_migre = False
        for cible, copie in propres.items():
            if not isinstance(copie, dict):
                propres_migres[cible] = copie
                continue
            try:
                valider(copie)
                propres_migres[cible] = copie
            except DispositionInvalide as exc_copie:
                if str(exc_copie) == MSG_CONVERSATIONS_OBLIGATOIRE:
                    copie_migree = self._migrer_colonnes(copie)
                    if copie_migree is not None:
                        propres_migres[cible] = copie_migree
                        a_migre = True
                    else:
                        propres_migres[cible] = copie
                else:
                    propres_migres[cible] = copie
        if a_migre:
            # FAIBLE D-bis (relecture #90, 4e passe) : conserver les clés
            # inconnues ici aussi — la même règle que la ligne 310 ci-dessous.
            document_migre = {**donnees, **valide, "propres": propres_migres}
            try:
                self._ecrire(document_migre)
            except OSError as exc_ecriture:
                print(
                    f"migration de disposition non persistée : {self.chemin} — {exc_ecriture}",
                    file=sys.stderr,
                )
            propres = propres_migres
        # FAIBLE 9 (relecture #90, 3e passe) : conserver les clés de premier
        # niveau inconnues du document original — `valider` ne renvoie que
        # `preset` et `colonnes`, mais une lecture ne jette pas les données
        # de l'utilisateur (une clé `version`, une note, etc.).
        document = {**donnees, **valide, "propres": copy.deepcopy(propres)}
        return document

    @staticmethod
    def _migrer_colonnes(disposition: dict) -> dict | None:
        """Migre les colonnes d'une disposition d'avant E4 ; None si impossible.

        Ajoute « conversations » en tête de la première colonne, en le
        retirant des autres colonnes s'il y figurait (sinon le document
        migré contiendrait le module deux fois, refusé par `valider` —
        relecture #90, MOYEN 2). Conserve les clés inconnues (relecture #90,
        FAIBLE 9).
        """
        colonnes = disposition.get("colonnes")
        if not (isinstance(colonnes, list) and colonnes and isinstance(colonnes[0], list)):
            return None
        nouvelles_colonnes = []
        for i, colonne in enumerate(colonnes):
            if not isinstance(colonne, list):
                return None
            if i == 0:
                nouvelles_colonnes.append([CONVERSATIONS] + [m for m in colonne if m != CONVERSATIONS])
            else:
                nouvelles_colonnes.append([m for m in colonne if m != CONVERSATIONS])
        return {**disposition, "colonnes": nouvelles_colonnes}

    @classmethod
    def _migrer_avant_e4(cls, donnees: dict) -> dict | None:
        """Migre un document d'avant E4 (sans « conversations ») ; None si impossible.

        - Migre les colonnes du document global.
        - Migre aussi chaque copie propre **qui en a besoin** (qui lève
          `MSG_CONVERSATIONS_OBLIGATOIRE`) — pas les autres : une copie
          valide d'avant E4 (conversations placé ailleurs) ne doit pas être
          réécrite (relecture #90, 3e passe, MOYEN B).
        - Une copie corrompue (pas un objet, colonnes illisibles) est laissée
          en place : elle retombera sur le défaut à la lecture par cible, en
          le disant — la migration ne rend pas tout le fichier illisible
          (relecture #90, 3e passe, MOYEN A ; tranche D, critère 4).
        - Refuse (None) si « propres » n'est pas un objet : le chemin sans
          migration le refuse aussi, la migration ne doit pas l'écraser en
          silence (relecture #90, FAIBLE 7).
        - Conserve les clés de premier niveau inconnues (relecture #90,
          FAIBLE 9 : une lecture ne jette pas les données de l'utilisateur).
        """
        migre = cls._migrer_colonnes(donnees)
        if migre is None:
            return None
        propres = donnees.get("propres", {})
        if not isinstance(propres, dict):
            return None
        nouveaux_propres = {}
        for cible, copie in propres.items():
            if not isinstance(copie, dict):
                # Copie corrompue : laissée en place (MOYEN A, 3e passe).
                nouveaux_propres[cible] = copie
                continue
            try:
                valider(copie)
                # Copie valide : laissée telle quelle (MOYEN B, 3e passe).
                nouveaux_propres[cible] = copie
            except DispositionInvalide as exc_copie:
                if str(exc_copie) == MSG_CONVERSATIONS_OBLIGATOIRE:
                    copie_migree = cls._migrer_colonnes(copie)
                    # Si la copie n'est pas migrable, laissée en place.
                    nouveaux_propres[cible] = copie_migree if copie_migree is not None else copie
                else:
                    # Autre erreur de validation : laissée en place, elle
                    # retombera sur le défaut à la lecture par cible.
                    nouveaux_propres[cible] = copie
        migre["propres"] = nouveaux_propres
        return migre

    def _ecrire(self, document: dict) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".disposition.", suffix=".tmp")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump(document, f, ensure_ascii=False, indent=2)
            os.replace(temporaire, self.chemin)
        except BaseException:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise

    def obtenir(self) -> dict:
        """La disposition par défaut (globale) — par défaut si rien n'est enregistré."""
        with self._verrou:
            document = self._lire()
        return {"preset": document["preset"], "colonnes": document["colonnes"]}

    def obtenir_pour(self, cible: str) -> tuple[dict, bool, str | None]:
        """La disposition d'une cible : (disposition, propre, alerte).

        `propre` dit si la disposition rendue est une copie propre à la cible
        (True) ou le défaut global (False). Une copie corrompue retombe sur le
        défaut avec une `alerte` qui le dit — jamais lue comme vide, jamais
        écrasée en silence.
        """
        cible = valider_cible(cible)
        with self._verrou:
            document = self._lire()
            defaut = {"preset": document["preset"], "colonnes": document["colonnes"]}
            copie = document["propres"].get(cible)
            if copie is None:
                return defaut, False, None
            try:
                return valider(copie), True, None
            except DispositionInvalide as exc:
                return defaut, False, (
                    f"La disposition enregistrée pour « {cible} » n'a pas la forme "
                    f"attendue ({exc}). La disposition par défaut est affichée."
                )

    def enregistrer(self, disposition: dict) -> dict:
        """Valide et enregistre la disposition par défaut ; lève `DispositionInvalide`.

        Lit d'abord le fichier : un fichier illisible est signalé, jamais
        écrasé en silence (même règle que les versions, relecture de la PR #60).
        Les copies propres sont **préservées** : changer le défaut global ne
        touche à aucun chantier réglé (tranche D, critère 2).
        """
        valide = valider(disposition)
        with self._verrou:
            document = self._lire()
            document.update(valide)
            self._ecrire(document)
        return valide

    def enregistrer_pour(self, cible: str, disposition: dict) -> dict:
        """Valide et enregistre la copie propre d'une cible ; lève `CibleInvalide`
        et `DispositionInvalide`.

        Même règle de lecture préalable : un fichier illisible est signalé,
        jamais écrasé en silence.
        """
        cible = valider_cible(cible)
        valide = valider(disposition)
        with self._verrou:
            document = self._lire()
            document["propres"][cible] = valide
            self._ecrire(document)
        return valide

    def effacer_pour(self, cible: str) -> None:
        """Efface la copie propre d'une cible (« revenir au défaut »).

        Lève `CibleInvalide` si la forme est mauvaise, `CibleSansCopie` si la
        cible n'a aucune copie — effacer deux fois n'est pas la même chose que
        effacer une fois, et le second geste doit le dire.
        """
        cible = valider_cible(cible)
        with self._verrou:
            document = self._lire()
            if cible not in document["propres"]:
                raise CibleSansCopie(
                    f"« {cible} » n'a pas de disposition propre : rien à effacer."
                )
            del document["propres"][cible]
            self._ecrire(document)

    @staticmethod
    def presets() -> list[str]:
        """Les cinq dispositions toutes faites, dans l'ordre du menu."""
        return list(PRESETS)
