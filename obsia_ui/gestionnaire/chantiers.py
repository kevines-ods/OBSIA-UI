"""Les chantiers du coffre, les équipes enregistrées et la disposition
de l'écran.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import os
import sys
from urllib.parse import parse_qs, urlparse
from .. import chantiers, equipes, etats, vault, disposition as module_disposition, versions as module_versions
from .commun import _agent_equipe_json, version_de_ligne

class ChantiersMixin:
    """Les chantiers du coffre, les équipes enregistrées et la disposition"""

    def _get_chantiers(self, chemin: str, morceaux: list[str]) -> None:
        # relu à chaque appel, jamais mis en cache : un carnet passé à
        # `clos` quitte la liste de lui-même, sans rien relancer (US-2).
        # Une seule lecture du coffre pour toute la réponse : les carnets de
        # chaque chantier se tirent de la même liste (relecture PR #196).
        tous = chantiers.carnets_en_cours(self.deps.config.chemin_coffre)
        trouves = chantiers.lister_chantiers(self.deps.config.chemin_coffre, tous)
        deplies = etats.deplies(self.deps.config.dossier_donnees).tous()
        self._json(
            200,
            {
                "chantiers": [self._chantier_json(c, tous, deplies) for c in trouves],
                # celui sur lequel l'interface ouvre (US-1) — le carnet
                # touché en dernier, ou rien s'il n'y a aucun chantier
                "courant": trouves[0].carnet if trouves else None,
                # US-106 (M5) : les projets sans carnet ouvert, par leur nom
                "projets_en_attente": chantiers.projets_en_attente(self.deps.config.chemin_coffre, tous),
            },
        )
        return

    def _get_carnet(self, chemin: str, morceaux: list[str]) -> None:
        # US-87 : un carnet en cours, lu pour l'écran. Seul un carnet que le
        # coffre présente comme en cours se lit ici (`resoudre`) ; le reste,
        # chemin inventé compris, est un 404. Relu à chaque appel (Q8).
        carnet = parse_qs(urlparse(self.path).query).get("carnet", [""])[0]
        trouve = chantiers.resoudre(self.deps.config.chemin_coffre, carnet) if carnet else None
        if trouve is None:
            self._json(404, {"erreur": "ce carnet n'est pas un carnet en cours du coffre"})
            return
        try:
            with open(os.path.join(self.deps.config.chemin_coffre, trouve.carnet), "r", encoding="utf-8") as f:
                texte = f.read()
        except OSError as exc:
            self._json(404, {"erreur": f"carnet illisible : {exc}"})
            return
        etape, source = chantiers.etape_en_cours(texte)
        _, corps = vault.lire_frontmatter(texte)
        self._json(200, {
            "carnet": trouve.carnet, "titre": trouve.titre, "agent": trouve.agent,
            "projet": trouve.nom, "etape": etape, "source_etape": source,
            "corps": corps, "modifie_le": trouve.modifie_le,
            # le premier message d'une discussion lancée d'ici (US-89) : le
            # serveur l'écrit, la page l'envoie tel quel (Q8)
            "amorce": chantiers.amorce(trouve.carnet, texte,
                                       chantiers.resume_du_chantier(self.deps.config.chemin_coffre, trouve)),
        })

    def _post_deplie(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """US-110 : déplier ou replier un projet de « Chantiers en cours »,
        pour tous les appareils. Le projet se désigne par un de ses carnets :
        l'identifiant qui circule reste le carnet, jamais un dossier."""
        carnet, deplie = (corps or {}).get("carnet"), (corps or {}).get("deplie")
        if not isinstance(carnet, str) or not carnet:
            self._json(400, {"erreur": "il manque le carnet du projet"})
            return
        if not isinstance(deplie, bool):
            self._json(400, {"erreur": "« deplie » vaut true ou false"})
            return
        coffre = self.deps.config.chemin_coffre
        tous = chantiers.carnets_en_cours(coffre)
        trouve = next((c for c in tous if c.carnet == carnet), None)  # comme `resoudre`, une lecture
        if trouve is None:
            self._json(404, {"erreur": "ce carnet n'est pas un carnet en cours du coffre"})
            return
        en_cours = {os.path.relpath(c.dossier, coffre) for c in chantiers.lister_chantiers(coffre, tous)}
        try:
            retenu = etats.deplies(self.deps.config.dossier_donnees).poser(
                os.path.relpath(trouve.dossier, coffre), deplie, en_cours)
        except OSError:
            self._json(503, {"erreur": "le registre des projets dépliés ne s'écrit pas"})
            return
        self._json(200, {"deplie": retenu})

    def _chantier_json(self, chantier: chantiers.Chantier, tous: list | None = None,
                       deplies: set[str] | None = None) -> dict:
        """Un chantier tel que l'interface le présente.

        `dossier` est **relatif à la racine du coffre** : c'est le dossier du
        **chantier**, celui dont on parle — **pas** celui dans lequel l'agent
        s'exécute, qui reste la racine du coffre (`_construire_fournisseur`).
        L'interface l'affiche pour dire de quoi il retourne ; aucun chemin
        absolu du serveur ne sort, et l'identifiant qui circule est le
        `carnet` — jamais un dossier.
        """
        dossier = os.path.relpath(chantier.dossier, self.deps.config.chemin_coffre)
        return {
            "carnet": chantier.carnet,
            "nom": chantier.nom,
            "agent": chantier.agent,
            "dossier": dossier,
            # US-110 : replié par défaut, déplié pour tous les appareils
            "deplie": dossier in (deplies or set()),
            "modifie_le": chantier.modifie_le,
            # ses carnets en cours, relus à chaque appel (US-86)
            "carnets": [
                {"carnet": c.carnet, "titre": c.titre, "agent": c.agent, "modifie_le": c.modifie_le}
                for c in chantiers.lister_carnets(self.deps.config.chemin_coffre, chantier.dossier, tous)
            ],
        }

    def _get_equipes(self, chemin: str, morceaux: list[str]) -> None:
        # relu à chaque appel, jamais mis en cache : une équipe écrite
        # « par le fil » apparaît de elle-même, sans rien relancer
        # (cadrage : « ce qu'un agent vient d'écrire se montre »).
        trouves = equipes.lister_equipes(self.deps.config.chemin_coffre)
        self._json(
            200,
            {"equipes": [self._equipe_json(e) for e in trouves]},
        )
        return

    def _equipe_json(self, equipe: equipes.Equipe) -> dict:
        """Une équipe telle que l'interface la présente.

        `chantier` est l'identifiant du **carnet** — le même que partout
        ailleurs (`POST /sessions`, `_chantier_json`) : l'interface n'a qu'une
        seule façon de nommer un chantier, et celui qui la lit n'a rien de
        nouveau à apprendre.

        Les agents sont dans **l'ordre du fichier** : c'est cet ordre qui
        décide qui parle en premier, et il n'existe nulle part ailleurs.

        Une ligne `version:` est résolue au mieux, pour montrer son agent ;
        introuvable, elle s'affiche par son nom — c'est le rappel qui la
        refuse, pas la liste.
        """
        registre = self.deps.registre_versions

        def resolue(a: equipes.AgentEquipe) -> dict | None:
            if not a.version:
                return None
            try:
                return version_de_ligne(registre, a.version)
            except module_versions.VersionsIllisibles:
                # Au mieux : un registre illisible ne fait pas tomber la
                # liste ; le rappel, lui, le dira (relecture de la PR #267).
                return None

        return {
            "nom": equipe.nom,
            "chantier": equipe.chantier,
            "fichier": equipe.fichier,
            "agents": [_agent_equipe_json(a, resolue(a)) for a in equipe.agents],
        }

    def _get_disposition(self, chemin: str, morceaux: list[str]) -> None:
        # La disposition de l'interface (tranche C2, US-52) : le preset
        # et les modules par colonne. Relue à chaque appel — jamais en
        # mémoire seule, pour qu'un redémarrage ne la perde pas.
        # Tranche D (US-53) : avec `?cible=chantier:<carnet>` ou
        # `?cible=session:<id>`, rend la copie propre de la cible, ou le
        # défaut global avec `propre: false` — et une `alerte` si la
        # copie existe mais ne se lit pas.
        cible = parse_qs(urlparse(self.path).query).get("cible", [None])[0]
        try:
            if cible is None:
                courante = self.deps.registre_disposition.obtenir()
                propre, alerte = False, None
            else:
                courante, propre, alerte = self.deps.registre_disposition.obtenir_pour(cible)
                # L'existence de la cible est une affaire de serveur :
                # le module valide la forme, ici on résout.
                if not self._cible_existe(cible):
                    self._json(400, {"erreur": (
                        f"Cible inconnue : « {cible} ». L'interface ne propose "
                        "que les chantiers en cours du coffre et les sessions ouvertes."
                    )})
                    return
        except module_disposition.CibleInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except module_disposition.DispositionIllisible as exc:
            # Le chemin du fichier est une affaire de serveur : il va
            # dans le journal, jamais dans le message à l'utilisateur
            # (relecture #84, 5e passe, FAIBLE-1).
            print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
            self._json(500, {"erreur": str(exc)})
            return
        reponse = {
            **courante,
            "presets": module_disposition.Registre.presets(),
            "propre": propre,
        }
        if alerte:
            reponse["alerte"] = alerte
        self._json(200, reponse)
        return

    def _post_disposition(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        # Enregistrer la disposition (tranche C2, US-52) — dans
        # `disposition.json`, au dossier de données, jamais dans le
        # coffre (critère 16). Tranche D (US-53) : avec une `cible`
        # (`chantier:<carnet>` ou `session:<id>`), enregistre la **copie
        # propre** de la cible ; sans, enregistre le défaut global.
        cible = (corps or {}).get("cible")
        try:
            if cible is None:
                enregistree = self.deps.registre_disposition.enregistrer(corps)
            else:
                # La forme d'abord (le module la valide), l'existence
                # ensuite (ici, où vivent le coffre et le magasin).
                module_disposition.valider_cible(cible)
                if not self._cible_existe(cible):
                    self._json(400, {"erreur": (
                        f"Cible inconnue : « {cible} ». L'interface ne propose "
                        "que les chantiers en cours du coffre et les sessions ouvertes."
                    )})
                    return
                enregistree = self.deps.registre_disposition.enregistrer_pour(cible, corps)
        except module_disposition.CibleInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except module_disposition.DispositionInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except module_disposition.DispositionIllisible as exc:
            # Même règle qu'au GET : le chemin va dans le journal,
            # pas dans le message (relecture #84, 5e passe, FAIBLE-1).
            print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, enregistree)

    def _post_disposition_defaut(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        # « Revenir à la disposition par défaut » (tranche D, US-53) :
        # efface la copie propre de la cible. Une cible sans copie est
        # refusée (404) — effacer deux fois n'est pas effacer une fois.
        cible = (corps or {}).get("cible")
        try:
            module_disposition.valider_cible(cible)
            if not self._cible_existe(cible):
                self._json(400, {"erreur": (
                    f"Cible inconnue : « {cible} ». L'interface ne propose "
                    "que les chantiers en cours du coffre et les sessions ouvertes."
                )})
                return
            self.deps.registre_disposition.effacer_pour(cible)
        except module_disposition.CibleInvalide as exc:
            self._json(400, {"erreur": str(exc)})
            return
        except module_disposition.CibleSansCopie as exc:
            self._json(404, {"erreur": str(exc)})
            return
        except module_disposition.DispositionIllisible as exc:
            print(f"disposition illisible : {exc.chemin} — {exc}", file=sys.stderr)
            self._json(500, {"erreur": str(exc)})
            return
        self._json(200, {"effacee": cible})

    def _cible_existe(self, cible) -> bool:
        """Si une cible de copie propre (tranche D, US-53) désigne quelque
        chose de réel : un chantier en cours du coffre, ou une session
        ouverte. Le module `disposition` valide la **forme** de la cible ;
        l'**existence** se vérifie ici, où vivent le coffre et le magasin.
        """
        if not isinstance(cible, str):
            return False
        prefixe, _, reste = cible.partition(":")
        if prefixe == "chantier":
            return chantiers.resoudre(self.deps.config.chemin_coffre, reste) is not None
        if prefixe == "session":
            # Un document illisible n'est pas une session : la cible
            # n'existe pas (relecture #85, F5). `lister` attrape les mêmes
            # exceptions pour la même raison.
            try:
                return self.deps.magasin.obtenir(reste) is not None
            except (OSError, ValueError, KeyError, TypeError):
                return False
        return False
