"""Phase 13 — les serveurs MCP déclarés (US-22, US-23, US-24 ; critère 10).

Ce que ce fichier prouve, et rien de plus :

- **la liste vient du coffre** — les fiches de `OBSIA/IA/MCP/`, à l'identique :
  une fiche ajoutée apparaît, une fiche retirée disparaît, une fiche qu'on n'a
  pas su lire est **nommée** au lieu d'être tue ;
- **l'interface ne réécrit rien** — après activation, désactivation, 404 et
  refus, les fiches et le gabarit sont **identiques octet pour octet**
  (`sha256`), et aucun fichier n'est apparu dans le dossier des fiches ;
- **la traduction est celle du protocole** — forme ACP vérifiée dans le schéma
  officiel (`Stdio` sans champ `type`, `env` et `headers` en **listes** de
  `{name, value}` là où le gabarit du coffre emploie des objets) ;
- **ce que l'agent reçoit est ce qui est actif** — prouvé en le lui demandant à
  lui : le faux agent ACP écrit les `params` de `session/new` qu'il a reçus ;
- **un serveur muet est nommé, distinct d'un modèle injoignable** — stdio dont
  la commande manque, http dont le port ne répond pas : deux phrases
  différentes, jamais « en panne » ;
- **l'activation vit dans le dossier de données**, jamais dans le coffre.

Ce que ce fichier ne prouve pas : que le navigateur **peint** le panneau, ni
qu'un vrai serveur MCP parle MCP. La page est rejouée dans un DOM simulé
(`tests/harnais_page.mjs`), le rendu réel se montre à part ; et « éprouvé » ici
veut dire « la commande se résout » ou « le port répond » — pas « le serveur
parle le protocole », qui demanderait d'être un client MCP, ce que le cadrage
interdit à l'interface.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
ICI = os.path.dirname(os.path.abspath(__file__))

AGENT_MD = """---
schema: 1
kind: agent
name: assistant
description: Agent de test pour la phase 13.
skills:
  - obsidian-manager
read_only: false
---

# assistant de test
"""

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def preciser(condition: bool, detail: str) -> str:
    """Le détail ne s'affiche que s'il y a quelque chose à dire.

    Une ligne verte qui annonce un problème se lit comme un problème : c'est
    arrivé, et c'est la raison de cette fonction.
    """
    return "" if condition else detail


def requete(methode: str, url: str, jeton: str, corps: dict | None = None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode)
    req.add_header("Authorization", f"Bearer {jeton}")
    if donnees is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode() or "null")


def empreintes(dossier: str) -> dict:
    """Nom → sha256 de chaque fichier du dossier, pour prouver qu'il n'a pas bougé."""
    resultat = {}
    for nom in sorted(os.listdir(dossier)):
        chemin = os.path.join(dossier, nom)
        if os.path.isfile(chemin):
            with open(chemin, "rb") as f:
                resultat[nom] = hashlib.sha256(f.read()).hexdigest()
    return resultat


FICHE = """---
schema: 1
kind: mcp
name: {nom}
description: {description}
module: {module}
type: {type}
transport: {transport}
permission: {permission}
---

# {nom}
"""


def ecrire_fiche(dossier: str, nom: str, transport: str, permission: str = "normal",
                 description: str = "", module: str = "mcp-local") -> None:
    with open(os.path.join(dossier, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(FICHE.format(
            nom=nom, description=description or f"Le serveur {nom}.",
            module=module, type="local", transport=transport, permission=permission,
        ))


def main() -> int:
    from obsia_ui import mcp

    dossier_temp = tempfile.mkdtemp(prefix="obsia-phase13-")
    coffre = os.path.join(dossier_temp, "coffre")
    dossier_fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    dossier_donnees = os.path.join(dossier_temp, "donnees")
    os.makedirs(dossier_fiches)

    ecrire_fiche(dossier_fiches, "alpha", "stdio", description="Le serveur alpha.")
    ecrire_fiche(dossier_fiches, "beta", "http", permission="elevated",
                 description="Le serveur beta, en http.")
    ecrire_fiche(dossier_fiches, "gamma", "stdio", description="Déclaré, jamais configuré.")

    # Le gabarit : alpha et beta se lancent, gamma non.
    with open(os.path.join(dossier_fiches, mcp.GABARIT), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            "alpha": {
                "type": "stdio",
                "command": "python3",
                "args": ["-m", "serveur_alpha", "--muet"],
                "env": {"CLE_ALPHA": "valeur-alpha"},
            },
            "beta": {
                "type": "http",
                "url": "http://127.0.0.1:{port}/mcp",
                "headers": {"Authorization": "Bearer secret-de-test"},
            },
        }}, f)

    # --- ce que le coffre déclare -------------------------------------------
    serveurs = mcp.lister(coffre)
    noms = [s.nom for s in serveurs]
    verifier(
        "les fiches du coffre sont listées, triées par nom",
        noms == ["alpha", "beta", "gamma"],
        preciser(noms == ["alpha", "beta", "gamma"], f"liste rendue : {noms}"),
    )

    alpha = next(s for s in serveurs if s.nom == "alpha")
    verifier(
        "la fiche est lue jusqu'à son contenu : description, transport, permission",
        (alpha.description, alpha.transport, alpha.permission)
        == ("Le serveur alpha.", "stdio", "normal"),
        preciser(
            (alpha.description, alpha.transport, alpha.permission)
            == ("Le serveur alpha.", "stdio", "normal"),
            f"lu : {alpha.description!r}, {alpha.transport!r}, {alpha.permission!r}",
        ),
    )
    beta = next(s for s in serveurs if s.nom == "beta")
    verifier(
        "un serveur http est reconnu comme tel, avec sa permission",
        (beta.transport, beta.permission) == ("http", "elevated"),
        preciser((beta.transport, beta.permission) == ("http", "elevated"),
                 f"lu : {beta.transport!r}, {beta.permission!r}"),
    )

    gamma = next(s for s in serveurs if s.nom == "gamma")
    verifier(
        "une fiche déclarée sans configuration est listée, mais pas configurable",
        gamma.configurable is False and gamma.lancement is None,
        preciser(gamma.configurable is False and gamma.lancement is None,
                 f"configurable={gamma.configurable}"),
    )

    # Une note ordinaire dans le dossier ne devient pas un serveur.
    with open(os.path.join(dossier_fiches, "brouillon.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: note\nname: brouillon\n---\n\nUne idée, pas un serveur.\n")
    verifier(
        "un fichier qui n'est pas une fiche MCP n'entre pas dans la liste",
        "brouillon" not in [s.nom for s in mcp.lister(coffre)],
    )

    # Une fiche qu'on n'a pas su lire est nommée, pas tue.
    with open(os.path.join(dossier_fiches, "casse.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: casse\ndescription: frontmatter jamais refermé\n")
    try:
        mcp.lister(coffre)
        illisible_nomme = False
    except mcp.McpIllisible as exc:
        illisible_nomme = "casse.md" in str(exc)
    verifier(
        "une fiche au frontmatter non refermé est nommée, pas silencieusement écartée",
        illisible_nomme,
        preciser(illisible_nomme, "la liste a rendu une liste courte, ou un message sans le fichier"),
    )
    os.unlink(os.path.join(dossier_fiches, "casse.md"))

    # --- la traduction vers l'agent ------------------------------------------
    traduction_alpha = mcp.traduire(alpha.lancement, "alpha")
    attendu_alpha = {
        "name": "alpha",
        "command": "python3",
        "args": ["-m", "serveur_alpha", "--muet"],
        "env": [{"name": "CLE_ALPHA", "value": "valeur-alpha"}],
    }
    verifier(
        "un serveur stdio se traduit dans la forme ACP : env en liste de {name, value}",
        traduction_alpha == attendu_alpha,
        preciser(traduction_alpha == attendu_alpha, f"traduit : {traduction_alpha}"),
    )
    verifier(
        "un serveur stdio ne porte pas de champ « type » — le schéma ACP ne l'en veut pas",
        "type" not in traduction_alpha,
        preciser("type" not in traduction_alpha, f"traduit : {traduction_alpha}"),
    )

    traduction_beta = mcp.traduire(beta.lancement, "beta")
    attendu_beta = {
        "name": "beta",
        "type": "http",
        "url": beta.lancement["url"],
        "headers": [{"name": "Authorization", "value": "Bearer secret-de-test"}],
    }
    verifier(
        "un serveur http se traduit avec son url et ses en-têtes en liste",
        traduction_beta == attendu_beta,
        preciser(traduction_beta == attendu_beta, f"traduit : {traduction_beta}"),
    )

    try:
        mcp.traduire({"type": "websocket", "url": "ws://x"}, "delta")
        inconnu_refuse = False
    except mcp.McpIllisible as exc:
        inconnu_refuse = "delta" in str(exc)
    verifier(
        "un transport inconnu est refusé en nommant le serveur, pas traduit au hasard",
        inconnu_refuse,
        preciser(inconnu_refuse, "un transport inconnu a été traduit sans rien dire"),
    )

    # --- l'état d'activation -------------------------------------------------
    etat = mcp.EtatMcp(dossier_donnees)
    verifier(
        "par défaut, aucun serveur n'est actif — embarquer un outil est une décision",
        etat.actifs() == [],
        preciser(etat.actifs() == [], f"actifs par défaut : {etat.actifs()}"),
    )
    verifier(
        "aucun fichier d'état n'est créé tant que rien n'est décidé",
        not os.path.exists(os.path.join(dossier_donnees, "mcp.json")),
    )

    avant = empreintes(dossier_fiches)
    actifs = etat.activer("alpha")
    verifier(
        "activer un serveur l'écrit dans le dossier de données",
        actifs == ["alpha"] and os.path.exists(os.path.join(dossier_donnees, "mcp.json")),
        preciser(actifs == ["alpha"], f"actifs : {actifs}"),
    )
    apres = empreintes(dossier_fiches)
    verifier(
        "activer ne touche à aucune fiche ni au gabarit — le coffre est intact (critère 10)",
        avant == apres,
        preciser(avant == apres, f"fichiers modifiés : {sorted(set(apres) - set(avant)) or 'empreintes différentes'}"),
    )
    verifier(
        "désactiver retire le serveur de la liste des actifs",
        etat.desactiver("alpha") == [],
    )

    # --- éprouver : ce qu'on peut prouver sans être un client MCP ------------
    joignable, raison = mcp.eprouver(alpha)
    verifier(
        "un serveur stdio dont la commande existe est éprouvé joignable",
        joignable is True and raison == "",
        preciser(joignable is True and raison == "", f"joignable={joignable} raison={raison!r}"),
    )

    sans_commande = mcp.ServeurMcp(
        nom="fantome", description="", transport="stdio", permission="normal",
        lancement={"type": "stdio", "command": "commande-qui-n-existe-pas-2026", "args": []},
    )
    joignable, raison = mcp.eprouver(sans_commande)
    verifier(
        "un serveur stdio dont la commande manque est nommé : « commande absente du PATH »",
        joignable is False and "commande absente du PATH" in raison
        and "commande-qui-n-existe-pas-2026" in raison,
        preciser(joignable is False and "commande absente du PATH" in raison, f"raison : {raison!r}"),
    )

    joignable, raison = mcp.eprouver(gamma)
    verifier(
        "un serveur sans configuration dit où manque la configuration",
        joignable is False and mcp.GABARIT in raison,
        preciser(joignable is False and mcp.GABARIT in raison, f"raison : {raison!r}"),
    )

    # Un port réel : on ouvre une écoute, on éprouve, on ferme, on rééprouve.
    ecoute = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ecoute.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ecoute.bind(("127.0.0.1", 0))
    ecoute.listen(1)
    port = ecoute.getsockname()[1]
    adresse = f"http://127.0.0.1:{port}/mcp"
    # Le gabarit porte le placeholder de port ; on remplace ici pour l'épreuve.
    with open(os.path.join(dossier_fiches, mcp.GABARIT), encoding="utf-8") as f:
        gabarit = json.load(f)
    gabarit["mcpServers"]["beta"]["url"] = adresse
    with open(os.path.join(dossier_fiches, mcp.GABARIT), "w", encoding="utf-8") as f:
        json.dump(gabarit, f)
    beta = next(s for s in mcp.lister(coffre) if s.nom == "beta")

    joignable, raison = mcp.eprouver(beta, delai=0.5)
    verifier(
        "un serveur http dont le port écoute est éprouvé joignable",
        joignable is True and raison == "",
        preciser(joignable is True and raison == "", f"joignable={joignable} raison={raison!r}"),
    )
    ecoute.close()
    joignable, raison = mcp.eprouver(beta, delai=0.5)
    verifier(
        "un serveur http dont le port ne répond pas est nommé « ne répond pas »",
        joignable is False and "ne répond pas" in raison,
        preciser(joignable is False and "ne répond pas" in raison, f"raison : {raison!r}"),
    )
    verifier(
        "la phrase d'un serveur muet ne dit jamais « en panne » ni « injoignable »",
        "panne" not in raison.lower() and "injoignable" not in raison.lower(),
        preciser("panne" not in raison.lower() and "injoignable" not in raison.lower(), f"raison : {raison!r}"),
    )

    # --- le serveur HTTP -----------------------------------------------------
    dossier_agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents, exist_ok=True)
    with open(os.path.join(dossier_agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = coffre
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = dossier_donnees

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import time

    time.sleep(0.2)

    avant_http = empreintes(dossier_fiches)
    statut, corps = requete("GET", f"{base}/mcp", jeton)
    liste = corps.get("serveurs") or []
    verifier(
        "GET /mcp rend les serveurs du coffre, aucun actif au départ",
        statut == 200 and [s["nom"] for s in liste] == ["alpha", "beta", "gamma"]
        and all(s["actif"] is False for s in liste),
        preciser(statut == 200, f"statut {statut}, serveurs {[s.get('nom') for s in liste]}"),
    )
    gamma_http = next((s for s in liste if s["nom"] == "gamma"), {})
    verifier(
        "le serveur non configurable est montré comme tel, pas caché",
        gamma_http.get("configurable") is False,
        preciser(gamma_http.get("configurable") is False, f"gamma : {gamma_http}"),
    )
    verifier(
        "un serveur inactif n'est pas éprouvé : ni joignable ni raison inventés",
        all(s["joignable"] is None and s["raison"] == "" for s in liste),
        preciser(all(s["joignable"] is None for s in liste), f"liste : {liste}"),
    )

    statut, corps = requete("POST", f"{base}/mcp/alpha/activation", jeton, {})
    verifier(
        "POST /mcp/alpha/activation active le serveur et le rend",
        statut == 200 and corps.get("actifs") == ["alpha"],
        preciser(statut == 200 and corps.get("actifs") == ["alpha"], f"statut {statut}, corps {corps}"),
    )

    statut, corps = requete("GET", f"{base}/mcp", jeton)
    alpha_http = next((s for s in (corps.get("serveurs") or []) if s["nom"] == "alpha"), {})
    verifier(
        "un serveur actif est éprouvé et dit joignable",
        alpha_http.get("actif") is True and alpha_http.get("joignable") is True,
        preciser(alpha_http.get("actif") is True and alpha_http.get("joignable") is True,
                 f"alpha : {alpha_http}"),
    )

    statut, corps = requete("POST", f"{base}/mcp/gamma/activation", jeton, {})
    verifier(
        "activer un serveur sans configuration est refusé (409) en nommant le gabarit",
        statut == 409 and mcp.GABARIT in str(corps.get("erreur", "")),
        preciser(statut == 409 and mcp.GABARIT in str(corps.get("erreur")), f"statut {statut}, corps {corps}"),
    )

    statut, corps = requete("POST", f"{base}/mcp/inconnu/activation", jeton, {})
    verifier(
        "activer un serveur que le coffre ne déclare pas est refusé (404)",
        statut == 404,
        preciser(statut == 404, f"statut {statut}"),
    )

    statut, corps = requete("POST", f"{base}/mcp/alpha/desactivation", jeton, {})
    verifier(
        "désactiver retire le serveur de la liste des actifs",
        statut == 200 and corps.get("actifs") == [],
        preciser(statut == 200 and corps.get("actifs") == [], f"statut {statut}, corps {corps}"),
    )

    apres_http = empreintes(dossier_fiches)
    verifier(
        "après activation, refus et désactivation, le coffre est intact — fichier par fichier",
        avant_http == apres_http,
        preciser(avant_http == apres_http,
                 f"différence : {sorted(set(apres_http) - set(avant_http)) or 'empreintes'}"),
    )

    # --- ce que l'agent reçoit réellement ------------------------------------
    # On ne lit pas la constante dans le code : on demande au faux agent ACP ce
    # qu'il a reçu sur le tuyau, et on le relit.
    from obsia_ui.providers.acp import AcpProvider

    journal = os.path.join(dossier_temp, "journal-acp.jsonl")
    os.environ["FAKE_ACP_JOURNAL"] = journal
    dossier_bin = os.path.join(dossier_temp, "bin")
    os.makedirs(dossier_bin, exist_ok=True)
    for nom_binaire in ("vibe", "vibe-acp"):
        chemin = os.path.join(dossier_bin, nom_binaire)
        with open(chemin, "w", encoding="utf-8") as f:
            f.write(
                f"#!{sys.executable}\n"
                f"import sys, os\n"
                f"sys.path.insert(0, {ICI!r})\n"
                "import fake_agent_acp\n"
                "fake_agent_acp.main()\n"
            )
        os.chmod(chemin, 0o755)
    os.environ["PATH"] = dossier_bin + os.pathsep + os.environ["PATH"]

    def mcp_servers_recus(actifs_attendus: list[str]) -> list:
        if os.path.exists(journal):
            os.unlink(journal)
        fournisseur = AcpProvider(
            "vibe",
            dossier_travail=coffre,
            serveurs_mcp=mcp.configurer(
                [s for s in mcp.lister(coffre) if s.nom in actifs_attendus]
            ),
        )
        list(fournisseur.repondre("Tu es un test.", "Bonjour."))
        if not os.path.exists(journal):
            return None
        with open(journal, encoding="utf-8") as f:
            lignes = [json.loads(ligne) for ligne in f if ligne.strip()]
        params = lignes[-1] if lignes else {}
        return params.get("mcpServers")

    recus = mcp_servers_recus(["alpha"])
    attendu = [mcp.traduire(alpha.lancement, "alpha")]
    verifier(
        "à l'ouverture de sa session, l'agent reçoit le serveur actif, traduit",
        recus == attendu,
        preciser(recus == attendu, f"reçu : {recus}"),
    )
    recus = mcp_servers_recus([])
    verifier(
        "sans serveur actif, l'agent reçoit une liste vide — pas « tous »",
        recus == [],
        preciser(recus == [], f"reçu : {recus}"),
    )

    # --- l'interface ---------------------------------------------------------
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    verifier(
        "le module MCP est déclaré une fois — son entrée de Configuration en naît",
        # Depuis la phase 20, l'entrée naît du registre des modules : on exige sa
        # déclaration, qui fait naître le bouton `bouton-mcp` dans Configuration.
        # Le geste lui-même — cliquer et charger — est éprouvé plus bas, rejoué
        # dans la page (scénario « serveurs MCP »), et dans un vrai Chromium par
        # tests/test_phase20b.py ; cette assertion-ci ne lit que la déclaration.
        '{ id: "mcp", titre: "MCP", element: "mcp", entree: true, charger: () => chargerMcp() }' in page,
        preciser('{ id: "mcp", titre: "MCP", element: "mcp", entree: true, charger: () => chargerMcp() }' in page, "le module MCP n'est pas déclaré dans app.html"),
    )
    verifier(
        "le panneau des serveurs MCP existe et lit GET /mcp",
        'id="mcp" class="panel"' in page and 'appel("GET", "/mcp")' in page,
        preciser('id="mcp" class="panel"' in page, "panneau #mcp absent de app.html"),
    )

    # --- la page, rejouée dans un DOM simulé --------------------------------
    # Les vérifications de `app.html` ci-dessus lisent le texte de la page ; elles
    # ne prouvent pas que le panneau se remplit. Ce scénario, lui, clique et lit.
    import shutil as shutil_module
    import subprocess

    node = shutil_module.which("node")
    if node is None:
        # Pas de saut silencieux : sans node, la page n'est pas rejouée, et le
        # dire vaut mieux que de laisser croire que le geste a été éprouvé.
        verifier("la page est rejouée (node présent)", False,
                 "node introuvable : le scénario « serveurs MCP » n'a pas pu être rejoué")
    else:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "harnais_page.mjs"), PAGE],
            capture_output=True, text=True, timeout=180,
        )
        brut = sortie.stdout
        debut = brut.find("{")
        rapport = json.loads(brut[debut:]) if debut >= 0 else {}
        du_scenario = [
            v for v in rapport.get("verifications", []) if v.get("scenario") == "serveurs MCP"
        ]
        verifier(
            "le harnais rejoue le scénario « serveurs MCP »",
            len(du_scenario) >= 5,
            preciser(len(du_scenario) >= 5, f"{len(du_scenario)} vérification(s) trouvée(s)"),
        )
        tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
        verifier(
            "le panneau des serveurs MCP tient ses promesses, rejoué dans la page",
            not tombees,
            preciser(not tombees, " ; ".join(tombees)),
        )

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nPhase 13 : tout passe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
