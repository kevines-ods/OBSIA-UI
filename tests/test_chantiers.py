#!/usr/bin/env python3
"""Phase 7 — le coffre comme point de départ.

Critères d'acceptation, écrits **avant** le code (`construction-dune-tranche`).

  US-1  à l'ouverture, l'interface est sur le chantier en cours ;
  US-2  les chantiers en cours sont présentés, et la liste reflète le coffre
        au moment de l'affichage — un chantier clos disparaît sans action ;
  US-3  l'agent qui convient est chargé **sans qu'on le nomme** ;
  US-4  aucun dossier de travail n'est jamais désigné par l'utilisateur — et,
        tant qu'on y est, l'agent est lancé là où vit son cerveau : le carnet
        dit dans quel **chantier** on travaille, jamais où l'agent s'exécute ;
  US-5  l'interface rejoint OBSIA et le coffre là où ils tournent, **depuis une
        autre machine du réseau privé** — pas seulement sur la boucle locale.

Deux choses que ce fichier ne prouve **pas**, et qui sont dites ici plutôt que
sous-entendues :

  * le critère 1 du plan (« sept jours sans avoir besoin d'AionUi ») se compte
    sur une semaine d'usage réel, pas dans une suite de tests ;
  * l'adresse exacte de la machine d'hébergement (`OBSIA_UI_PUBLIC_HOST`)
    est bien la sienne. Ce qui est éprouvé ici est ce dont elle dépend : le serveur
    écoute bien sur l'hôte configuré, et répond à une adresse **non locale** de
    la machine — la vérification le dit dans sa sortie.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test pour la phase 7.
read_only: false
---

# {nom}

Corps minimal, tient lieu de prompt système pour cette vérification.
"""

CARNET = """---
agent: {agent}
projet: {projet}
statut: {statut}
---

# Carnet — {projet}

Corps de carnet, sans importance pour la vérification.
"""


def ecrire_carnet(coffre: str, dossier_chantier: str, nom_fichier: str, *, agent: str,
                  projet: str, statut: str, modifie_le: float) -> str:
    dossier = os.path.join(coffre, "PROJETS", dossier_chantier, "carnets")
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, nom_fichier)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(CARNET.format(agent=agent, projet=projet, statut=statut))
    os.utime(chemin, (modifie_le, modifie_le))
    return chemin


def fabriquer_coffre() -> str:
    """Un coffre de test, avec tout ce qui doit **et** ne doit pas apparaître."""
    coffre = tempfile.mkdtemp(prefix="obsia-ui-phase7-")
    # Le cerveau, à la racine : c'est ce que les harness chargent par remontée
    # depuis le dossier de travail. Un coffre de test sans lui ne ressemblerait
    # pas au vrai, et la vérification qui compte ne pourrait pas être faite.
    with open(os.path.join(coffre, "CLAUDE.md"), "w", encoding="utf-8") as f:
        f.write("# Le cerveau du coffre\n\nCorps minimal, pour cette vérification.\n")
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("# Index des agents\n\nCorps minimal, pour cette vérification.\n")
    dossier_agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))

    maintenant = time.time()
    # « alpha » : un chantier en cours, le plus ancien des deux
    ecrire_carnet(coffre, "alpha", "2026-09-01-alpha-demarrage.md",
                  agent="batisseur", projet="alpha", statut="en cours",
                  modifie_le=maintenant - 3000)
    # « beta » : un chantier **clos** — il ne doit jamais être présenté
    ecrire_carnet(coffre, "beta", "2026-08-01-beta-termine.md",
                  agent="assistant", projet="beta", statut="clos",
                  modifie_le=maintenant - 2000)
    # un chantier **imbriqué** (`PROJETS/gamma/delta/`), le plus récent :
    # c'est lui le « chantier en cours » à l'ouverture
    ecrire_carnet(coffre, os.path.join("gamma", "delta"), "2026-10-16-delta-en-cours.md",
                  agent="assistant", projet="delta", statut="en cours",
                  modifie_le=maintenant - 10)
    # un index sans frontmatter, qui ne doit pas faire tomber la lecture
    chemin_sommaire = os.path.join(coffre, "PROJETS", "alpha", "carnets", "sommaire.md")
    with open(chemin_sommaire, "w", encoding="utf-8") as f:
        f.write("# Sommaire — alpha\n\n- une ligne\n")
    return coffre


#: L'adresse de la machine d'hébergement (critère 7), lue dans l'environnement —
#: jamais écrite dans le dépôt. Éprouvée quand elle appartient à la machine qui
#: exécute la suite, ignorée sinon : elle n'est pas une propriété du logiciel,
#: seulement le lieu où il tourne.
def _adresse_du_plan() -> str:
    """`OBSIA_UI_PUBLIC_HOST` de l'environnement, sinon du `.env` du dépôt —
    celui que lit `lancer-obsia-ui.sh` : sur la machine d'hébergement, la
    vérification tourne sans rien exporter."""
    adresse = os.environ.get("OBSIA_UI_PUBLIC_HOST", "")
    # Le même fichier que lit le lanceur : OBSIA_UI_ENV, ~/.config/obsia-ui/.env,
    # puis l'ancien emplacement à côté du script.
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    env = next((c for c in (os.environ.get("OBSIA_UI_ENV", ""),
                            os.path.join(config, "obsia-ui", ".env"),
                            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))
                if c and os.path.isfile(c)), "")
    if not adresse and env:
        with open(env, encoding="utf-8") as f:
            for ligne in f:
                cle, _, valeur = ligne.strip().partition("=")
                if cle == "OBSIA_UI_PUBLIC_HOST":
                    adresse = valeur.strip().strip('"').strip("'")
    return adresse


ADRESSE_DU_PLAN = _adresse_du_plan()


def est_sur_cette_machine(adresse: str) -> bool:
    """Cette adresse est-elle l'une des adresses de la machine ?

    On essaie de s'y attacher : si l'adresse n'est pas à nous, le noyau refuse.
    Rien n'est ouvert, rien n'est envoyé — c'est la question posée au noyau.
    """
    sonde = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sonde.bind((adresse, 0))
        return True
    except OSError:
        return False
    finally:
        sonde.close()


def adresse_non_locale() -> str | None:
    """La première adresse IPv4 non locale de la machine, ou None.

    Deux méthodes, parce qu'aucune n'est fiable partout : la première ne
    contacte personne (une socket UDP « connectée » ne fait que choisir une
    route, aucun paquet ne part), la seconde n'aboutit que si le nom d'hôte
    est résolvable.
    """
    sonde = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sonde.connect(("192.0.2.1", 9))  # TEST-NET-1 : réservée, jamais routée
        adresse = sonde.getsockname()[0]
        if adresse and not adresse.startswith("127.") and adresse != "0.0.0.0":
            return adresse
    except OSError:
        pass
    finally:
        sonde.close()
    try:
        for adresse in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not adresse.startswith("127."):
                return adresse
    except OSError:
        pass
    return None


def main() -> int:
    coffre = fabriquer_coffre()

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = coffre
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(coffre, "data")

    from obsia_ui import chantiers, config, server, vault
    # Le fournisseur se construit dans le paquet `gestionnaire` : c'est son
    # module qu'on remplace, pas `server` qui ne fait plus que le réexporter.
    from obsia_ui.gestionnaire import commun

    jeton = "jeton-de-test"

    # --- lecture du coffre, sans serveur --------------------------------
    lus = chantiers.lister_chantiers(coffre)
    noms = [c.nom for c in lus]
    verifier(
        "US-2 : seuls les chantiers « en cours » du coffre sont lus",
        sorted(noms) == ["alpha", "delta"],
        f"lus : {noms}",
    )
    verifier(
        "US-2 : un chantier clos ne figure pas dans la liste",
        "beta" not in noms,
        f"lus : {noms}",
    )
    verifier(
        "un index sans frontmatter ne fait pas tomber la lecture",
        len(lus) == 2,
        f"{len(lus)} chantier(s) lu(s)",
    )
    courant = chantiers.chantier_courant(coffre)
    verifier(
        "US-1 : le chantier en cours est le carnet touché en dernier",
        courant is not None and courant.nom == "delta",
        f"courant : {courant.nom if courant else None!r}",
    )
    verifier(
        "US-3 : le carnet désigne l'agent qui convient",
        courant is not None and courant.agent == "assistant",
        f"agent : {courant.agent if courant else None!r}",
    )
    verifier(
        "US-4 : le dossier de travail vient du coffre, pas du nom du chantier",
        courant is not None
        and courant.dossier == os.path.join(coffre, "PROJETS", "gamma", "delta"),
        f"dossier : {courant.dossier if courant else None!r}",
    )

    # --- le serveur ------------------------------------------------------
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    code, _ = requete("GET", f"{base}/chantiers", "un-mauvais-jeton")
    verifier("les chantiers ne se lisent pas sans le jeton (401)", code == 401, f"reçu {code}")

    code, charge = requete("GET", f"{base}/chantiers", jeton)
    verifier("GET /chantiers répond 200", code == 200, f"reçu {code}")
    presentes = charge.get("chantiers", [])
    verifier(
        "US-2 : la liste présentée est celle du coffre, le plus récent en tête",
        [c["nom"] for c in presentes] == ["delta", "alpha"],
        f"présentés : {[c['nom'] for c in presentes]}",
    )
    verifier(
        "US-1 : le chantier en cours est désigné comme tel",
        charge.get("courant") == presentes[0]["carnet"] if presentes else False,
        f"courant : {charge.get('courant')!r}",
    )
    verifier(
        "chaque chantier annonce son agent et son dossier, relatifs au coffre",
        len(presentes) == 2
        and all(c.get("agent") and c.get("dossier") for c in presentes)
        and all(not os.path.isabs(c["dossier"]) for c in presentes),
        f"présentés : {presentes}",
    )
    carnet_delta = presentes[0]["carnet"]

    # --- création d'une session à partir d'un chantier -------------------
    code, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"chantier": carnet_delta, "fournisseur": "openai_compat", "modele": "llama3"},
    )
    verifier("une session se crée depuis un chantier (201)", code == 201, f"reçu {code}")
    verifier(
        "US-3 : l'agent chargé est celui du carnet, sans avoir été nommé",
        session.get("agent") == "assistant",
        f"agent de la session : {session.get('agent')!r}",
    )
    verifier(
        "US-4 : la session ne porte aucun dossier de travail",
        "dossier_travail" not in session,
        f"clés de la session : {sorted(session)}",
    )

    # M3 (US-104) : une conversation par carnet — chaque épreuve qui veut une
    # conversation neuve sur delta supprime d'abord la précédente.
    def liberer(rendu):
        if rendu.get("id"):
            requete("POST", f"{base}/sessions/{rendu['id']}/suppression", jeton, {})
    liberer(session)

    # --- où l'agent travaille vraiment -----------------------------------
    # Le seul endroit qui décide : ce que le serveur donne au fournisseur ACP.
    # On l'observe sans lancer d'agent — c'est la décision qui compte, pas le
    # lancement. Le dossier DOIT être celui qui porte le cerveau (`CLAUDE.md`,
    # `AGENTS.md`), que les harness chargent par remontée depuis lui : un agent
    # lancé ailleurs travaille sans son contrat.
    #
    # C'est la correction d'un choix de la phase 7, qui restreignait le dossier
    # au chantier en cours. Un chantier est un contexte à présenter, pas une
    # clôture : re-restreindre ce dossier fera tomber cette vérification.
    dossier_du_chantier = os.path.join(coffre, "PROJETS", "gamma", "delta")
    recus: dict = {}

    class FauxAcp:
        # Phase 13 : le fournisseur ACP reçoit aussi les serveurs MCP ; la phase 21 ajoute environnement, effort et noter_effort — reçus par **reglages, que ce double n'éprouve pas.
        # Le double doit accepter l'argument, sinon c'est le double qui casse,
        # pas le code qu'il éprouve.
        def __init__(self, modele, dossier_travail=None, demander_permission=None, serveurs_mcp=None, modele_outil="", **reglages):
            recus["modele"] = modele
            recus["dossier_travail"] = dossier_travail
            recus["serveurs_mcp"] = serveurs_mcp

    with mock.patch.object(commun, "AcpProvider", FauxAcp):
        commun._construire_fournisseur(cfg, "acp", "assistant")
    verifier(
        "US-4 : l'agent est lancé dans le dossier où vit son cerveau",
        recus.get("dossier_travail") == coffre
        and os.path.exists(os.path.join(recus["dossier_travail"], "CLAUDE.md")),
        f"dossier de travail : {recus.get('dossier_travail')!r}",
    )
    verifier(
        "US-4 : le dossier de travail n'est pas le dossier du chantier",
        recus.get("dossier_travail") != dossier_du_chantier,
        f"travail : {recus.get('dossier_travail')!r}, chantier : {dossier_du_chantier!r}",
    )

    # La décision produit la plus littérale de la phase : « Elle n'affiche
    # **aucun** sélecteur de dossier de travail, à aucun moment. » Un navigateur
    # ne désigne un dossier que par un `<input type="file">` qui porte
    # `webkitdirectory` (ou `directory`) : aucun ne doit apparaître. Depuis le
    # 2026-12-13 (décision de Kev, pièces jointes), la page porte **un seul**
    # sélecteur de **fichier**, `#champ-piece-jointe`, qui joint un fichier au
    # message — jamais un dossier ; aucun autre, ni dans la page ni créé par un
    # script.
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from page_source import lire_page
    import re as re_us4
    page = lire_page()  # un sélecteur créé par le script compte aussi
    selecteurs = re_us4.findall(r"type=[\"']?file", page)
    verifier(
        "US-4 : l'interface n'offre aucun sélecteur de dossier, à aucun moment",
        not re_us4.search(r"webkitdirectory|mozdirectory|\bdirectory\b", page),
        "un attribut de sélection de dossier dans obsia_ui/static/",
    )
    verifier(
        "US-4 : un seul sélecteur de fichier, celui des pièces jointes (2026-12-13)",
        len(selecteurs) == 1 and re_us4.search(r'<input[^>]*type="file"[^>]*id="champ-piece-jointe"', page) is not None,
        f"sélecteurs de fichier trouvés : {len(selecteurs)}",
    )

    code, refus = requete(
        "POST", f"{base}/sessions", jeton,
        {"chantier": os.path.join("PROJETS", "..", "..", "etc")},
    )
    verifier(
        "US-4 : un chantier qui n'est pas dans la liste est refusé (400)",
        code == 400,
        f"reçu {code} : {refus.get('erreur')!r}",
    )

    # 2026-11-25 : l'agent choisi à l'ouverture depuis le carnet l'emporte sur
    # celui du carnet (un chantier repris par un autre agent), sans avoir à
    # nommer de fournisseur ; un agent qui n'existe pas est refusé.
    # Relecture de #281 : une vraie version de l'agent choisi, sans quoi le
    # changement du serveur (garder la version de cet agent) n'est éprouvé
    # par rien. Le carnet delta est celui de l'assistant.
    code, version_bati = requete("POST", f"{base}/versions", jeton, {
        "nom": "bati-essai", "agent": "batisseur", "outil": "openai_compat", "modele": "m-essai"})
    verifier("une version du bâtisseur est posée pour l'épreuve", code == 201, f"reçu {code} : {version_bati}")
    code, choisie = requete("POST", f"{base}/sessions", jeton,
                            {"chantier": carnet_delta, "agent": "batisseur"})
    verifier("ouvrir un carnet avec un autre agent : la conversation part sur l'agent choisi",
             code == 201 and choisie.get("agent") == "batisseur" and choisie.get("chantier"),
             f"reçu {code} : {choisie}")
    verifier("… et garde la version de cet agent",
             choisie.get("version_id") == version_bati.get("id"), f"{choisie.get('version_id')!r}")
    liberer(choisie)
    code, temoin = requete("POST", f"{base}/sessions", jeton,
                           {"chantier": carnet_delta, "agent": "batisseur",
                            "fournisseur": "openai_compat", "modele": "llama3"})
    verifier("témoin : un fournisseur imposé part sans version",
             code == 201 and not temoin.get("version_id"), f"reçu {code} : {temoin}")
    liberer(temoin)
    code, refus = requete("POST", f"{base}/sessions", jeton,
                          {"chantier": carnet_delta, "agent": "agent-qui-n-existe-pas"})
    verifier("ouvrir un carnet avec un agent inconnu est refusé (4xx)",
             400 <= code < 500, f"reçu {code} : {refus}")

    code, refus = requete("POST", f"{base}/sessions", jeton, {"chantier": "inconnu"})
    verifier(
        "US-3 : un chantier inconnu ne fait inventer aucun rôle (400)",
        code == 400,
        f"reçu {code} : {refus.get('erreur')!r}",
    )

    # un agent nommé explicitement reste possible : le chantier n'impose rien
    try:
        vault.lire_agent(coffre, "batisseur")
        agent_existe = True
    except vault.AgentIntrouvable:
        agent_existe = False
    code, session_nommee = requete(
        "POST", f"{base}/sessions", jeton,
        {"chantier": carnet_delta, "agent": "batisseur", "fournisseur": "openai_compat",
         "modele": "llama3"},
    )
    verifier(
        "US-3 : un agent désigné à la main l'emporte sur celui du carnet",
        agent_existe and code == 201 and session_nommee.get("agent") == "batisseur",
        f"reçu {code}, agent={session_nommee.get('agent')!r}",
    )
    liberer(session_nommee)

    # --- la même chose sans chantier : le comportement d'avant tient -----
    code, session_libre = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "openai_compat", "modele": "llama3"},
    )
    verifier(
        "sans chantier, une session se crée comme avant",
        code == 201 and session_libre.get("agent") == "assistant",
        f"reçu {code}, agent={session_libre.get('agent')!r}",
    )

    # --- une requête ne désigne aucun dossier ----------------------------
    code, session_forcee = requete(
        "POST", f"{base}/sessions", jeton,
        {"chantier": carnet_delta, "fournisseur": "openai_compat", "modele": "llama3",
         "dossier_travail": "/etc"},
    )
    verifier(
        "US-4 : un dossier de travail glissé dans la requête ne produit rien",
        code == 201 and "dossier_travail" not in session_forcee,
        f"reçu {code}, clés : {sorted(session_forcee) if code == 201 else session_forcee}",
    )

    srv.shutdown()
    srv.server_close()

    # --- US-5 : joignable là où le service tourne, pas seulement en local
    adresse = adresse_non_locale()
    if adresse is None:
        verifier(
            "US-5 : la machine n'a aucune adresse non locale — joignable "
            "seulement en local",
            False,
            "aucune adresse réseau sur cette machine : la vérification n'a "
            "rien à éprouver ici",
        )
    else:
        os.environ["OBSIA_UI_HOST"] = "0.0.0.0"
        cfg_large = config.charger()
        srv_large = server.construire_serveur(cfg_large)
        port_large = srv_large.server_address[1]
        threading.Thread(target=srv_large.serve_forever, daemon=True).start()
        time.sleep(0.2)
        print(f"serveur à l'écoute sur 0.0.0.0:{port_large}\n")
        try:
            code, _ = requete(
                "GET", f"http://{adresse}:{port_large}/chantiers", "un-mauvais-jeton"
            )
            verifier(
                f"US-5 : joignable à l'adresse non locale {adresse}, et pas sans jeton",
                code == 401,
                f"reçu {code}",
            )
            code, charge = requete(
                "GET", f"http://{adresse}:{port_large}/chantiers", jeton
            )
            verifier(
                f"US-5 : les chantiers se lisent depuis {adresse} (le chemin d'une "
                "autre machine du réseau privé)",
                code == 200 and [c["nom"] for c in charge.get("chantiers", [])]
                == ["delta", "alpha"],
                f"reçu {code} : {[c['nom'] for c in charge.get('chantiers', [])]}",
            )
            if ADRESSE_DU_PLAN and est_sur_cette_machine(ADRESSE_DU_PLAN):
                # c'est bien la machine d'hébergement : l'adresse du critère 7 elle-même répond,
                # au lieu d'une adresse quelconque qui en tiendrait lieu
                code, charge = requete(
                    "GET", f"http://{ADRESSE_DU_PLAN}:{port_large}/chantiers", jeton
                )
                verifier(
                    f"US-5 : l'adresse du plan ({ADRESSE_DU_PLAN}) répond elle aussi",
                    code == 200
                    and [c["nom"] for c in charge.get("chantiers", [])]
                    == ["delta", "alpha"],
                    f"reçu {code}",
                )
            else:
                print(
                    f"[note] {ADRESSE_DU_PLAN or 'OBSIA_UI_PUBLIC_HOST (absente)'} n'est pas une adresse de cette machine : "
                    "la vérification porte sur une autre adresse non locale."
                )
        finally:
            srv_large.shutdown()
            srv_large.server_close()

    shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
