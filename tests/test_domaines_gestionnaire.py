"""Le gestionnaire découpé par domaine : la répartition, et rien qui se masque.

Étape 5 du découpage de `server.py` (P1) : les 90 méthodes du gestionnaire sont
réparties en huit modules de mixins, assemblés par une seule classe.

Ce que ce fichier fige :
- la répartition elle-même, méthode par méthode (mesurée avant le déplacement) ;
- l'absence de doublon entre mixins — un même nom défini deux fois serait
  masqué en silence par l'ordre des classes, personne ne le verrait ;
- l'ordre d'assemblage, et le fait que le serveur emploie bien cette classe ;
- les réponses HTTP des deux tables, pour que la répartition ne change rien.

Le comportement lui-même est déjà figé par `test_routes_post.py` et
`test_routes_get.py` ; ici on vérifie qu'il traverse toujours le même code.
"""
import contextlib
import importlib
import inspect
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


#: Un module par domaine, et les méthodes qu'il porte — relevées sur le
#: gestionnaire d'avant l'étape 5, avant que rien ne bouge.
DOMAINES = {
    "socle": {
        "__init__", "send_response", "log_message", "_json", "_occupe", "_autorise", "_cle_d_un_outil", "_octets",
        "_corps_brut", "_corps_json", "_erreur_imprevue", "do_GET", "do_POST",
        "_traiter_get", "_traiter_post", "_servir_sans_jeton",
        # Le cookie de flux (2026-12-16) : les flux sans jeton dans l'URL.
        "_route_de_flux", "_valeur_cookie_flux", "_post_flux_cookie",
    },
    "statique": {"_lire", "_get_coffre", "_get_recherche_coffre"},
    "sessions": {
        "_get_sessions", "_get_session", "_get_flux_session", "_session_json", "_flux_sse",
        "_envoyer_evenement", "_post_sessions", "_creer_session", "_preparer_tour", "_lancer_tour", "_demarrer_tour", "_executer_tour",
        "_arreter_tour", "_post_tours", "_post_arret", "_traiter_delegation",
        # H4 (harnais d'outils) : arrêter la commande en cours, le tour continue
        "_post_arret_commande",
        "_usage_du_contexte", "_post_permission", "_post_piece_jointe",
        "_decider_permission", "_demander_permission", "_ouvrir_mcp_direct",
        "_serveur_de_l_interface",
        # Réveil général : le juge et le contexte, partagés avec une commande longue
        "_juger_demande", "_contexte_terminal",
        # T2b : le réveil au compte rendu d'un sous-agent (`_reveil_en_echec`
        # n'est pas là : c'est une fonction de classe, sans `self`)
        "_reveiller_sur_sous_agent", "_derouler_reveils", "_reveiller_un_compte_rendu",
        "_personne_a_agi",
        # T5, lot 2 : ce que l'outil de délégation peut lancer, figé au premier tour
        "_propositions_de_sous_agent",
        # O2 : le carnet où consigner un compte rendu, dit au réveil
        "_carnet_a_tenir",
        # T2 du courrier : la carte d'un message annoncé, et la décision qui
        # l'envoie (annexe contrat-courrier.md)
        "_carte_de_courrier", "_post_courrier",
        # T3a du courrier : la boîte relue en fin de tour, et le tour neuf que
        # les non-lus ouvrent — éteint par défaut (cadrage T3, Q1)
        "_courrier_apres_tour", "_courrier_un_tour",
        "_rattacher_apres_tour",
        "_projet_demande",
        # T3b du courrier : le geste de la personne qui traite un message reçu —
        # marque `traité:` et rangement §7.4 dans MEMOIRES/courrier/
        "_post_courrier_traite", "_post_tache",
        "_post_carte_reseau",
        "_post_lu",
    },
    "versions": {
        "_get_versions", "_post_versions", "_post_version", "_post_reinitialisation",
        "_post_nom", "_post_suppression", "_versions", "_version_json", "_mcp_proposes", "_get_mcp_proposes",
        "_version_pour_agent", "_changer_version", "_renommer", "_supprimer",
        "_reinitialiser",
        # Quotas et relais, R1 (2026-12-16) : le relais d'un tour en erreur et
        # la garde de version qu'il partage avec le changement de version.
        "_post_relais", "_relayer", "_version_pour",
        # Cadrage des versions d'agent (2026-12-09) : le modèle change à la
        # volée, la version reste.
        "_post_modele", "_changer_modele", "_apres_changement_de_moteur",
    },
    "agents": {
        "_get_agents", "_get_agents_cli", "_get_appairage", "_get_fournisseurs",
        "_post_fournisseurs", "_fournisseurs", "_fournisseurs_geste", "_regler_effort",
        "_post_niveau", "_regler_niveau", "_appel_sous_agent", "_post_sous_agent",
        # Les modèles favoris, au panneau Fournisseurs (2026-12-09).
        "_get_favoris", "_post_favoris",
        # La relance d'un sous-agent à sa limite (R3, 2026-12-17).
        "_relancer_sous_agent",
    },
    "mcp": {
        "_get_mcp", "_post_activation_mcp", "_mcp_interface", "_post_mcp_interface",
        "_post_mcp_commiter", "_servir_un_outil", "_servir_des_outils",
        "_regler_mcp", "_outil_valide", "_modeles_d_un_outil", "_get_modeles_des_outils",
    },
    "terminal": {
        "_get_terminal", "_get_sortie_terminal", "_post_terminal", "_ouvrir_terminal",
        "_pilotage_du_terminal", "_post_pilotage_terminal", "_flux_du_terminal",
        "_get_voix", "_dicter", "_post_ecoute",
        # 2026-11-16 : Configuration → Voix.
        "_registre_voix", "_config_voix", "_get_reglages_voix", "_post_reglages_voix", "_post_test_voix",
    },
    "chantiers": {
        "_get_chantiers", "_get_carnet", "_chantier_json",
        "_get_disposition", "_post_disposition", "_post_disposition_defaut", "_cible_existe",
        "_post_deplie",
    },
    # Réveil général (US-137) : les commandes confiées à l'interface.
    "commandes": {"_post_mcp_commande_longue", "_demande_longue", "_repeter", "_droit_perdu",
                  "_appel_commande_longue", "_derouler_commande_longue",
                  "_mener_commande_longue", "_signal_de", "_post_commande_longue", "_oublier_commandes_longues",
                  "_conclure_commande_longue", "_reprendre_les_commandes", "_reprendre_une_commande",
                  "_suivre_commande_reprise", "_abandonner_commande", "_prise_de",
                  # RG6 : la surveillance de la CI.
                  "_appel_surveiller_ci", "_suivre_la_ci", "_reprendre_la_ci"},
    # T4-2 : la file des demandes déposées sans écran.
    "demandes": {"_demande_json", "_get_demandes", "_get_demande", "_post_demandes"},
    # Tranche S5 : le relevé du relais réseau — lire le journal, et rien d'autre.
    "relais": {"_get_relais_journal"},
    # Tranche U1 : la section « Mise à jour » — lire le clone, et rien d'autre.
    "mise_a_jour": {"_get_mise_a_jour",
                    # Tranche U2 : Redémarrer, et la garde unique des gestes (M4).
                    "_garde_geste", "_get_geste_refuse", "_noter_geste_sans_jeton", "_post_redemarrage",
                    # Tranche U3 : le mode et « Mettre à jour », par la même garde.
                    "_post_mode", "_post_demande"},
    # La section « Tests » : l'unité des suites, lue depuis l'écran, et
    # « Lancer les tests » (une demande déposée, servie par l'unité) — par la
    # même garde que « Mise à jour », sans la recopier.
    "tests": {"_get_tests", "_post_tests_passer"},
    # Tranche 2b du carnet bornes : le réglage des bornes de sortie, lu et
    # écrit depuis l'écran — deux routes, rien d'autre.
    "bornes": {"_get_bornes", "_post_bornes"},
    # O1 (US-111, US-112) : la configuration d'un projet, et la version sur
    # laquelle un de ses carnets s'ouvre.
    "projets": {"_get_configuration_projet", "_post_configuration_projet", "_projet_connu",
                "_agents_declares", "_rendre_configuration", "_version_de_l_equipe", "_version_du_carnet",
                # O3 : les versions de sous-agent, avec le verdict de la carte.
                "_catalogue_sous_agents",
                # O3b : le seuil du projet et la réinitialisation en fin de tour.
                "_regler_champs", "_seuil_du_projet", "_noter_seuil", "_reinitialiser_au_carnet",
                # O4a : l'interrupteur de l'orchestration.
                "_get_orchestration", "_post_orchestration",
                # O4b : le modèle de l'orchestrateur et son journal.
                "_get_orchestrateur", "_post_orchestrateur", "_fournisseurs_de_l_orchestrateur", "_vue_orchestrateur"},
    # O6 (US-118) : les messages de l'orchestrateur, tranchés en lot, et leur départ.
    "messages": {"_post_messages_orchestrateur", "_trancher_message", "_journaliser", "_rendre_si_empeche", "_envoyer_message", "_ouvrir_le_tour"},
}

#: L'ordre d'assemblage dans `Gestionnaire`, du plus général au plus précis.
ORDRE = ["SocleMixin", "StatiqueMixin", "SessionsMixin", "BornesMixin", "VersionsMixin",
         "AgentsMixin", "McpMixin", "TerminalMixin", "ChantiersMixin", "CommandesMixin", "ProjetsMixin", "MessagesMixin", "DemandesMixin",
         "RelaisMixin", "MiseAJourMixin", "TestsMixin"]

racine = tempfile.mkdtemp(prefix="obsia-domaines-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
                   "OBSIA_UI_TERMINAL": ""})
from obsia_ui import server  # noqa: E402
from obsia_ui.config import charger  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402


def demander(base, chemin, corps=None, jeton=True, methode="GET"):
    url = f"{base}{chemin}" + ("?token=j" if jeton else "")
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode)
    try:
        with urllib.request.urlopen(req) as reponse:
            return reponse.status, reponse.read()
    except urllib.error.HTTPError as erreur:
        return erreur.code, erreur.read()


with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"

try:
    classe = server.Gestionnaire
    verifier("le serveur emploie le gestionnaire assemblé", srv.RequestHandlerClass is classe,
             srv.RequestHandlerClass)

    # 1. Chaque domaine porte exactement les méthodes qui lui reviennent.
    vus = {}
    for domaine, attendues in DOMAINES.items():
        module = importlib.import_module(f"obsia_ui.gestionnaire.{domaine}")
        classes = [v for v in vars(module).values() if inspect.isclass(v) and v.__module__ == module.__name__]
        verifier(f"{domaine} : un mixin, et un seul", len(classes) == 1, [c.__name__ for c in classes])
        if not classes:
            continue
        mixin = classes[0]
        portees = {n for n, v in vars(mixin).items() if inspect.isfunction(v)}
        vus[domaine] = portees
        manquantes = sorted(attendues - portees)
        en_trop = sorted(portees - attendues)
        verifier(f"{domaine} : les {len(attendues)} méthodes de son domaine et pas d'autre",
                 not manquantes and not en_trop, {"manquantes": manquantes, "en trop": en_trop})
        verifier(f"{domaine} : les méthodes sont bien des fonctions du module",
                 all(getattr(mixin, n).__module__ == module.__name__ for n in portees & attendues),
                 [n for n in portees & attendues if getattr(mixin, n).__module__ != module.__name__])

    # 2. Aucun nom ne se masque : chaque méthode a un seul propriétaire.
    tout = [n for portees in vus.values() for n in portees]
    doublons = sorted({n for n in tout if tout.count(n) > 1})
    verifier("aucune méthode définie dans deux domaines", not doublons, doublons)
    # 145 → 148 : les trois méthodes du changement de modèle (2026-12-09) ;
    # → 150 : les deux des modèles favoris ; → 151 : la pièce jointe (2026-12-13) ;
    # → 154 : le cookie de flux (2026-12-16) ; → 157 : le relais (R1, 2026-12-16) ;
    # → 158 : la relance d'un sous-agent à sa limite (R3, 2026-12-17) ;
    # → 159 : le « lu » d'une conversation (M2 du menu, 2026-12-20).
    # → 160 : le repli d'un projet du menu (US-110, 2026-12-20).
    # → 161 : le rattachement d'une conversation à son carnet (M4, 2026-12-22).
    # → 162 : le projet où naît une conversation (M5, 2026-12-22).
    # → 142 : le retrait de la boucle et du rappel d'équipe (O0, 2026-12-22).
    # → 149 : la configuration d'un projet (O1, 2026-12-24).
    # → 150 : le carnet nommé au réveil (O2, 2026-12-24).
    # → 153 : l'outil `commiter` et la clé d'un outil (I3a, 2026-12-26).
    # → 154 : le catalogue des sous-agents d'un projet (O3, 2026-12-28).
    # → 158 : le seuil et la réinitialisation programmée (O3b, 2026-12-28).
    # → 160 : l'interrupteur de l'orchestration (O4a, 2026-12-28).
    # → 163 : le modèle et le journal de l'orchestrateur (O4b, 2026-12-28).
    # → 164 : les deux accords d'une tâche planifiée proposée (2026-12-29).
    # → … 193 : l'outil `surveiller_ci` et le service de plusieurs outils (RG6, 2027-01-02).
    verifier("les 193 méthodes du gestionnaire sont toutes réparties", len(tout) == 193, len(tout))

    # 3. L'assemblage : même ordre, une seule classe, tous les domaines.
    mixins = [c.__name__ for c in classe.__mro__ if c.__name__.endswith("Mixin")]
    verifier("les seize mixins sont assemblés dans l'ordre prévu", mixins == ORDRE, mixins)
    verifier("le gestionnaire reste une seule classe du module",
             inspect.isclass(classe) and classe.__module__ == "obsia_ui.gestionnaire")

    # 4. Les tables nomment toujours des méthodes que la classe porte.
    for table, nom in ((server.ROUTES_GET, "ROUTES_GET"), (server.ROUTES_POST, "ROUTES_POST"),
                       (server.SESSIONS_POST, "SESSIONS_POST")):
        orphelines = sorted({m for m in table.values() if not callable(getattr(classe, m, None))})
        verifier(f"{nom} : toutes ses méthodes existent sur le gestionnaire", not orphelines, orphelines)

    # 5. Le point d'injection du fournisseur est `gestionnaire.commun`. `server`
    #    ne le réexporte plus : un alias y serait un no-op silencieux pour qui
    #    remplacerait `server._construire_fournisseur` — c'est exactement ce qui
    #    a rendu douze suites rouges pendant le déplacement.
    verifier("le fournisseur se remplace dans commun", callable(commun._construire_fournisseur))
    verifier("server ne réexporte pas _construire_fournisseur (alias trompeur)",
             not hasattr(server, "_construire_fournisseur"))
    verifier("server ne réexporte pas AcpProvider (alias trompeur)",
             not hasattr(server, "AcpProvider"))

    # 6. Toutes les annotations se résolvent. Le paquet commence par
    #    `from __future__ import annotations` : un nom cité dans une annotation
    #    mais jamais importé reste inerte jusqu'à ce qu'on résolve, donc
    #    `get_type_hints` est le seul contrôle qui le voie.
    import typing

    non_resolues = []
    for domaine in [*DOMAINES, "commun"]:
        module = importlib.import_module(f"obsia_ui.gestionnaire.{domaine}")
        for objet in vars(module).values():
            if not (inspect.isfunction(objet) or inspect.isclass(objet)):
                continue
            cibles = [objet]
            if inspect.isclass(objet):
                cibles += [v for v in vars(objet).values() if inspect.isfunction(v)]
            for cible in cibles:
                globaux = vars(sys.modules.get(getattr(cible, "__module__", ""), module))
                try:
                    typing.get_type_hints(cible, globalns=globaux)
                except NameError as e:
                    non_resolues.append(f"{cible.__qualname__} : {e}")
    verifier("toutes les annotations se résolvent", not non_resolues, non_resolues[:5])

    # 7. Le comportement HTTP, mesuré avant le déplacement.
    st, corps = demander(base, "/")
    verifier("GET / : la page, sans jeton", st == 200 and b"<!doctype html" in corps, (st, corps[:60]))
    st, corps = demander(base, "/versions")
    verifier("GET /versions : 200 et les versions", st == 200 and b'"versions"' in corps, (st, corps[:60]))
    st, corps = demander(base, "/sessions")
    verifier("GET /sessions : 200 et les sessions", st == 200 and b'"sessions"' in corps, (st, corps[:60]))
    st, corps = demander(base, "/versions", jeton=False)
    verifier("GET /versions sans jeton : 401", st == 401 and b"jeton manquant" in corps, (st, corps[:60]))
    st, corps = demander(base, "/sessions/inconnue/tours", {"instruction": "x"}, methode="POST")
    verifier("POST d'une action de session : 404 « session introuvable »",
             st == 404 and b"session introuvable" in corps, (st, corps[:60]))
    st, corps = demander(base, "/inconnue", {}, methode="POST")
    verifier("POST d'une route inconnue : 404 « route inconnue »",
             st == 404 and b"route inconnue" in corps, (st, corps[:60]))
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
