"""Les serveurs MCP propres au poste : état, activation, réglages, outils
et leur interface.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from .. import mcp, versions as module_versions, sous_agents, vault
from ..providers.base import FournisseurInjoignable
from ..providers.base import FournisseurMalConfigure
from . import commun
from .commun import MCP_GRISE_DIRECT, NOTE_MCP, _outils_connus

class McpMixin:
    """Les serveurs MCP propres au poste : état, activation, réglages, outils"""

    def _get_mcp(self, chemin: str, morceaux: list[str]) -> None:
        # Ce que le coffre déclare, tel qu'il le déclare (US-22,
        # critère 10) : la liste vient des fiches de `IA/MCP/`, à
        # l'identique — une fiche retirée du coffre disparaît sans
        # qu'on ait rien à faire ici, et aucune route n'écrit de fiche.
        try:
            serveurs = mcp.lister(self.deps.config.chemin_coffre, self.deps.config.dossier_donnees)
        except mcp.McpIllisible as exc:
            # Une fiche qu'on n'a pas su lire n'est pas une fiche
            # absente : répondre une liste plus courte ferait croire à
            # un coffre en ordre. On nomme le fichier.
            self._json(500, {"erreur": str(exc)})
            return
        listing = []
        for serveur in serveurs:
            # Phase 21 (US-57) : le module contrôle — plus d'état
            # « actif », l'activation vit sur les versions. On éprouve
            # tout serveur configuré : c'est ce qu'on vient voir ici.
            joignable, raison = mcp.eprouver(serveur) if serveur.configurable else (None, "")
            listing.append(
                {
                    "nom": serveur.nom,
                    "description": serveur.description,
                    "transport": serveur.transport,
                    "permission": serveur.permission,
                    "configurable": serveur.configurable,
                    "joignable": joignable,
                    "raison": raison,
                }
            )
        self._json(200, {"serveurs": listing, "note": NOTE_MCP})
        return

    def _post_activation_mcp(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        # US-23 : activer ou désactiver **pour cette interface**. Aucune
        # de ces deux routes n'ouvre un fichier du coffre en écriture —
        # l'état va dans le dossier de données, et la fiche reste
        # intacte (critère 10).
        # Phase 21 (US-57) : l'activation pour toute l'interface n'existe
        # plus — on la dit partie, et où elle vit désormais.
        self._json(410, {"erreur": (
            "Les MCP ne s'activent plus pour toute l'interface : on les coche "
            "sur une version d'agent, au module Agents.")})

    def _mcp_interface(self, cle: str, corps: dict) -> None:
        """Le serveur MCP de l'interface (phase 22, B1) : un seul outil,
        `proposer_sous_agent`. Le jeton est déjà vérifié ; la clé dit la
        conversation."""
        identifiant = corps.get("id")
        if identifiant is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        id_session = self.deps.pupitre.session_de(cle)
        session = self.deps.magasin.obtenir(id_session) if id_session else None
        if session is None:
            self._json(200, sous_agents.erreur_mcp(identifiant, -32001, "conversation inconnue de l'interface"))
            return
        methode = corps.get("method")
        if methode == "initialize":
            params = corps.get("params") or {}
            self._json(200, sous_agents.reponse_mcp(identifiant, {
                "protocolVersion": params.get("protocolVersion", "2025-03-26"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "obsia-ui", "version": "1"},
            }))
            return
        if methode == "tools/list":
            # Le 2026-11-05, la mesure des trois harnais a montré que l'outil
            # était bien exposé mais muet sur ce qu'il peut lancer : `version`
            # était une chaîne libre. On sert donc le schéma rempli des
            # versions **lançables**, figées à l'ouverture de la conversation.
            propositions = self.deps.pupitre.propositions(id_session) or []
            self._json(200, sous_agents.reponse_mcp(identifiant, {"tools": [{
                "name": sous_agents.NOM_FONCTION,
                "description": sous_agents.DESCRIPTION_OUTIL,
                "inputSchema": sous_agents.schema_avec_versions(propositions),
            }]}))
            return
        if methode == "ping":
            self._json(200, sous_agents.reponse_mcp(identifiant, {}))
            return
        if methode != "tools/call":
            self._json(200, sous_agents.erreur_mcp(identifiant, -32601, f"« {methode} » n'est pas servie"))
            return
        params = corps.get("params") or {}
        if params.get("name") != sous_agents.NOM_FONCTION:
            self._json(200, sous_agents.erreur_mcp(identifiant, -32602, "outil inconnu"))
            return
        texte, erreur = self._appel_sous_agent(session, params.get("arguments") or {})
        self._json(200, sous_agents.reponse_mcp(identifiant, sous_agents.texte_mcp(texte, erreur)))

    def _post_mcp_interface(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        self._mcp_interface(morceaux[1], corps)

    def _post_mcp_passerelle(self, chemin: str, morceaux: list[str], corps: dict) -> None:
        """La passerelle MCP des ponts ACP (PR n°3a) : `/mcp-passerelle/<clé>/<serveur>`.
        Le jeton est déjà vérifié ; la clé dit la conversation."""
        reponse = self.deps.passerelle.traiter(morceaux[1], morceaux[2], corps)
        if reponse is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._json(200, reponse)

    def _regler_mcp(self, identifiant: str, noms) -> None:
        """Cocher les MCP d'une version (US-56). Le refus a lieu **ici**, à
        la coche, en nommant ce qui manque — jamais en pleine conversation."""
        version = self.deps.registre_versions.obtenir(identifiant)
        if version is None:
            self._json(404, {"erreur": "version introuvable"})
            return
        if not isinstance(noms, list) or not all(isinstance(n, str) for n in noms):
            self._json(400, {"erreur": "Les MCP d'une version s'envoient en liste de noms."})
            return
        # 2026-11-16 : un sous-agent ne lance pas de sous-agent —
        # `proposer-un-sous-agent` et `modele-local` ne se cochent pas sur une
        # version du catalogue « sous-agent », liste unique dans sous_agents.
        if version.get("catalogue") == "sous-agent":
            interdit = next((n for n in noms if n in sous_agents.INTERDITS_SOUS_AGENT), None)
            if interdit is not None:
                self._json(400, {"erreur": sous_agents.raison_interdit_au_sous_agent(interdit)})
                return
        reserve = next((n for n in module_versions.reserves_coches({**version, "mcp": noms})), None)
        if reserve is not None:
            self._json(400, {"erreur": module_versions.raison_reserve_sans_shell(
                reserve, version["outil"].startswith(module_versions.PREFIXE_ACP))})
            return
        try:
            declares = vault.lire_agent(self.deps.config.chemin_coffre, version["agent"]).mcp
            serveurs = {s.nom: s for s in mcp.lister(self.deps.config.chemin_coffre, self.deps.config.dossier_donnees)}
        except vault.AgentIntrouvable:
            self._json(400, {"erreur": f"La version est orpheline : l'agent « {version['agent']} » n'est plus déclaré."})
            return
        except (vault.CoffreIntrouvable, vault.FicheIllisible, mcp.McpIllisible) as exc:
            self._json(500, {"erreur": str(exc)})
            return
        for nom in noms:
            if nom not in declares:
                self._json(400, {"erreur": (
                    f"L'agent « {version['agent']} » ne déclare pas le MCP « {nom} » : une version "
                    "n'en prend jamais d'autres. L'ajouter à l'agent se fait dans le coffre.")})
                return
            if nom not in serveurs:
                self._json(400, {"erreur": f"Le MCP « {nom} » n'a pas de fiche dans {mcp.DOSSIER_FICHES}/."})
                return
            if not serveurs[nom].configurable:
                self._json(400, {"erreur": (
                    f"Le MCP « {nom} » n'a pas d'entrée dans {mcp.DOSSIER_FICHES}/{mcp.GABARIT} : "
                    "complétez ce fichier avant de le cocher.")})
                return
        self._json(200, self.deps.registre_versions.regler_mcp(identifiant, noms))

    def _outil_valide(self, outil: object) -> str:
        """L'outil s'il est connu de cette machine, sinon la chaîne vide."""
        if not isinstance(outil, str):
            return ""
        return outil if any(o["id"] == outil for o in _outils_connus(self.deps)) else ""

    def _modeles_d_un_outil(self, outil: str) -> None:
        """Les modèles que **l'outil** annonce (tranche E) — jamais une liste
        écrite dans le dépôt. Un pont ACP est sondé par sa poignée de main,
        sans prompt ; un fournisseur direct, par sa liste de modèles."""
        if not self._outil_valide(outil):
            self._json(400, {"erreur": f"Outil inconnu sur cette machine : « {outil} »."})
            return
        fournisseur, nom_agent, _ = module_versions.vers_session({"outil": outil, "modele": ""})
        try:
            if fournisseur == "acp":
                sonde = commun._construire_fournisseur(self.deps.config, "acp", nom_agent).sonder_modeles()
            else:
                annonces = commun._construire_fournisseur(self.deps.config, fournisseur, "").modeles()
                sonde = {"expose": bool(annonces), "modeles": annonces, "defaut": annonces[0] if annonces else ""}
        except (FournisseurInjoignable, FournisseurMalConfigure) as exc:
            self._json(200, {"repond": False, "erreur": str(exc), "expose": False, "modeles": []})
            return
        if not sonde["expose"]:
            sonde["message"] = "Cet outil n'expose aucun choix de modèle : saisissez-en un à la main, ou laissez vide pour son défaut."
        self._json(200, {"repond": True, **sonde})

    def _get_modeles_des_outils(self, chemin: str, morceaux: list[str]) -> None:
        outil = parse_qs(urlparse(self.path).query).get("outil", [""])[0]
        self._modeles_d_un_outil(outil)
        return
