#!/usr/bin/env python3
"""Le serveur répond quand le coffre ne se lit pas — au lieu de couper.

Ce que cette suite prouve
-------------------------

Une panne du coffre doit se **dire** : un code, un corps, et le nom de ce qui
est cassé. Jamais une connexion coupée sans un octet.

Avant ce correctif, quatre chemins se taisaient de la même façon :

  * `GET /agents` — la liste laissait remonter un `ValueError` (frontmatter
    jamais refermé) ou un `KeyError` (clé `name` ou `description` absente),
    sans le moindre `try` ;
  * `POST /sessions` avec un `agent` nommé, et avec une `equipe` — même
    chose : seul `AgentIntrouvable` était attrapé ;
  * `POST /sessions/<id>/tours` — même chose encore ;
  * `GET /sessions/<id>` et le flux `SSE` — un dossier d'agents **disparu**
    levait `CoffreIntrouvable`, que rien n'attrapait non plus.

Or `vault.lister_agents` lit **tout** le dossier : un seul fichier mal formé
fait lever pour **tous** les noms, y compris ceux dont la fiche est intacte —
et même pour un agent qui n'appartient pas à l'équipe de la session. Et
`do_GET` / `do_POST` n'avaient aucun filet : l'exception montait jusqu'à la
fermeture de la connexion. L'écran affichait « le serveur ne répond pas »,
et l'auteur du coffre n'avait aucun moyen de savoir **quel fichier** corriger.
Une panne du coffre ne doit pas ressembler à une panne du réseau.

Ce qui est exigé ici, chemin par chemin : une réponse, un code, et le nom du
fichier fautif quand il y en a un. La sentinelle « aucune réponse » est le
défaut qu'on épingle — pas un détail du rapport.

Ce que cette suite ne prouve pas
--------------------------------

  * rien sur ce que l'**écran** affiche : elle interroge le serveur en direct.
    Le côté page de ce défaut appartient à `test_refus_http.py` ;
  * rien sur `_traiter_delegation`, qui tourne dans un fil et garde son propre
    filet (`_executer_tour`) : là, le défaut **dégrade** au lieu de couper, et
    le fil se plaint tout seul. Le trou est plus étroit, il existe ;
  * que le coffre soit **réparé** : seulement que sa panne se dit. Un fichier
    mal formé reste mal formé — c'est à son auteur de le corriger, et c'est
    précisément pourquoi la réponse le nomme ;
  * que le filet général rende le **bon** code pour toute panne imaginable :
    il répond 500 quand il ne sait pas, et c'est déjà tout ce qu'on lui
    demande. Les deux seules pannes qu'il sait nommer mieux que ça — une
    connexion client qui se referme, un corps qui n'est pas du JSON — y ont
    leur vérification, justement pour que le filet ne se mette pas à mentir.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ECHECS: list[str] = []
SERVEUR = None
FIL_SERVEUR: threading.Thread | None = None


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps=None, brut: bytes | None = None):
    """Une requête qui **rapporte l'absence de réponse** au lieu de la lever.

    Une connexion tombée est le défaut qu'on épingle : elle doit se lire dans le
    rapport — « telle chose n'a rien reçu » — et non faire mourir la suite sur un
    traceback, ce qui ne dirait ni quoi, ni où. Rend `(code, corps, panne)` ;
    `panne` vaut `None` quand la réponse est venue, et `code` vaut `None` quand
    elle n'est pas venue du tout.
    """
    data = brut if brut is not None else (
        json.dumps(corps).encode("utf-8") if corps is not None else None
    )
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, _corps_json(rep.read().decode("utf-8")), None
    except urllib.error.HTTPError as exc:
        return exc.code, _corps_json(exc.read().decode("utf-8")), None
    except Exception as exc:  # RemoteDisconnected, URLError, délai dépassé…
        return None, {}, f"{type(exc).__name__}: {exc}"


def _corps_json(texte: str) -> dict:
    try:
        return json.loads(texte)
    except json.JSONDecodeError:
        return {"_brut": texte}


def _presences(corps: dict) -> dict:
    """Ce que la session dit de ses agents : `presence_agents` est un
    dictionnaire `nom -> "present" | "manquant"`. Il porte l'agent de la session
    **et** ceux de son équipe — c'est le seul endroit où l'écran lit la
    présence, et il vaut `{}` si le serveur n'a rien pu dire."""
    return corps.get("presence_agents") or {}


def instantane_du_flux(base: str, id_session: str, jeton: str):
    """Le premier morceau du flux SSE, ou `(None, panne)` s'il n'en vient rien.

    Sur le flux, une erreur du serveur tombe **après** l'en-tête : elle ne se
    voit que comme un flux qui s'arrête sans avoir rien dit. C'est exactement
    ce qu'on veut pouvoir nommer.
    """
    req = urllib.request.Request(
        f"{base}/sessions/{id_session}/events",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            for _ in range(20):
                ligne = rep.readline().decode("utf-8").strip()
                if ligne.startswith("data: "):
                    return json.loads(ligne[len("data: "):]), None
        return None, "le flux s'est fermé sans livrer d'instantané"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


AGENT = """---
schema: 1
kind: agent
name: {nom}
description: Agent de test, pour éprouver la lecture du coffre.
read_only: false
---

# {nom}

Corps minimal, tient lieu de prompt système pour cette vérification.
"""

CARNET = """---
agent: batisseur
projet: OBSIA-UI
statut: en cours
---

# Carnet — le chantier que l'équipe vise

Corps de carnet, sans importance pour la vérification.
"""

EQUIPE = """---
nom: Revue de code
chantier: {carnet}
agents:
  - contradicteur | acp | claude | relire le changement
  - batisseur | openai_compat | qwen3 | corriger ce que la relecture a trouvé
---

Une équipe pour relire un changement avant de le fusionner.
"""

CARN = os.path.join("0-PROJETS", "OBSIA-UI", "carnets",
                    "2026-10-16-OBSIA-UI-le-coffre-qui-ne-se-lit-pas.md")
DOSSIER_EQUIPES = os.path.join("0-PROJETS", "OBSIA-UI", "documents", "équipes")
DOSSIER_AGENTS = os.path.join("OBSIA", "IA", "agents")

FRONTMATTER_JAMAIS_REFERME = (
    "---\nschema: 1\nkind: agent\nname: casse\n"
    "description: le frontmatter s'ouvre et ne se referme jamais\n"
)
SANS_NAME = (
    "---\nschema: 1\nkind: agent\n"
    "description: une fiche d'agent sans nom\nread_only: false\n---\n\ncorps\n"
)
SANS_DESCRIPTION = (
    "---\nschema: 1\nkind: agent\nname: casse\nread_only: false\n---\n\ncorps\n"
)


def fabriquer_coffre() -> str:
    coffre = tempfile.mkdtemp(prefix="obsia-ui-coffre-illisible-")

    for nom in ("CLAUDE.md", "AGENTS.md"):
        with open(os.path.join(coffre, nom), "w", encoding="utf-8") as f:
            f.write(f"# {nom}\n\nCorps minimal, pour cette vérification.\n")

    dossier_agents = os.path.join(coffre, DOSSIER_AGENTS)
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur", "contradicteur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT.format(nom=nom))

    dossier_carnets = os.path.join(coffre, os.path.dirname(CARN))
    os.makedirs(dossier_carnets, exist_ok=True)
    with open(os.path.join(coffre, CARN), "w", encoding="utf-8") as f:
        f.write(CARNET)

    dossier_equipes = os.path.join(coffre, DOSSIER_EQUIPES)
    os.makedirs(dossier_equipes)
    with open(os.path.join(dossier_equipes, "revue-de-code.md"), "w", encoding="utf-8") as f:
        f.write(EQUIPE.format(carnet=CARN))

    return coffre


def _poser_fichier_casse(coffre: str, contenu: str) -> None:
    chemin = os.path.join(coffre, DOSSIER_AGENTS, "casse.md")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu)


def _retirer_dossier_agents(coffre: str) -> None:
    shutil.rmtree(os.path.join(coffre, DOSSIER_AGENTS))


#: (ce qui est cassé, comment le casser, ce que la réponse doit nommer)
PANNES = [
    ("un frontmatter jamais refermé",
     lambda coffre: _poser_fichier_casse(coffre, FRONTMATTER_JAMAIS_REFERME),
     "casse.md"),
    ("une fiche d'agent sans `name`",
     lambda coffre: _poser_fichier_casse(coffre, SANS_NAME),
     "casse.md"),
    ("une fiche d'agent sans `description`",
     lambda coffre: _poser_fichier_casse(coffre, SANS_DESCRIPTION),
     "casse.md"),
    ("un dossier d'agents qui a disparu",
     _retirer_dossier_agents,
     "agents"),
]


def demarrer(coffre: str) -> tuple[str, str]:
    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-de-test",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": os.path.join(coffre, "donnees-interface"),
    })
    from obsia_ui import config, server

    global SERVEUR, FIL_SERVEUR
    srv = server.construire_serveur(config.charger())
    SERVEUR = srv
    FIL_SERVEUR = threading.Thread(target=srv.serve_forever, daemon=True)
    FIL_SERVEUR.start()
    time.sleep(0.2)
    return f"http://127.0.0.1:{srv.server_address[1]}", "jeton-de-test"


def arreter() -> bool:
    """Arrête le serveur de la suite et attend que son fil soit mort.

    Laissé vivant, il continue de tracer après la fin du script : la mesure de
    couverture lit alors des comptes qui bougent, et le total variait d'une ligne
    d'un tirage à l'autre. Un fil qu'on n'arrête pas, c'est une mesure qu'on ne
    peut pas citer."""
    if SERVEUR is None:
        return True
    SERVEUR.shutdown()
    SERVEUR.server_close()
    if FIL_SERVEUR is not None:
        FIL_SERVEUR.join(timeout=5)
        return not FIL_SERVEUR.is_alive()
    return True


def main() -> int:
    coffre = fabriquer_coffre()
    base, jeton = demarrer(coffre)

    # ---------------------------------------------------------------- témoin
    # Un coffre sain répond normalement : sans ce témoin, tout ce qui suit
    # passerait aussi si le serveur renvoyait 500 à tout le monde.
    print("=== le coffre est sain ===")
    code, corps, panne = requete("GET", f"{base}/agents", jeton)
    verifier("coffre sain : GET /agents répond, et liste les trois agents",
             panne is None and code == 200
             and sorted(a["nom"] for a in corps.get("agents", []))
             == ["assistant", "batisseur", "contradicteur"],
             f"code={code} panne={panne} corps={corps}")

    code, corps, panne = requete("POST", f"{base}/sessions", jeton, {"agent": "batisseur"})
    id_session = corps.get("id") if isinstance(corps, dict) else None
    verifier("coffre sain : POST /sessions ouvre une session (US-2)",
             panne is None and code == 201 and id_session, f"code={code} panne={panne}")

    code, _, panne = requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
                             {"instruction": "regarde ce changement"})
    verifier("coffre sain : POST /sessions/<id>/tours accepte le tour (US-9)",
             panne is None and code == 202, f"code={code} panne={panne}")

    # ------------------------------------------------------------- les pannes
    for quoi, casser, fautif in PANNES:
        print(f"\n=== {quoi} ===")
        casser(coffre)

        code, corps, panne = requete("GET", f"{base}/agents", jeton)
        verifier(f"{quoi} : lister les agents répond au lieu de couper",
                 panne is None and code is not None,
                 f"code={code} panne={panne}")
        verifier(f"{quoi} : lister les agents nomme le fichier fautif",
                 fautif in str(corps.get("erreur", "")),
                 f"corps={corps}")

        code, corps, panne = requete("POST", f"{base}/sessions", jeton, {"agent": "batisseur"})
        verifier(f"{quoi} : ouvrir une session nommée répond au lieu de couper",
                 panne is None and code is not None,
                 f"code={code} panne={panne}")
        verifier(f"{quoi} : ouvrir une session nommée nomme le fichier fautif",
                 fautif in str(corps.get("erreur", "")),
                 f"corps={corps}")

        code, corps, panne = requete("POST", f"{base}/sessions", jeton, {"equipe": "Revue de code"})
        verifier(f"{quoi} : rappeler une équipe répond au lieu de couper",
                 panne is None and code is not None,
                 f"code={code} panne={panne}")
        verifier(f"{quoi} : rappeler une équipe nomme le fichier fautif",
                 fautif in str(corps.get("erreur", "")),
                 f"corps={corps}")

        code, corps, panne = requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
                                     {"instruction": "regarde ce changement"})
        verifier(f"{quoi} : lancer un tour répond au lieu de couper",
                 panne is None and code is not None,
                 f"code={code} panne={panne}")
        verifier(f"{quoi} : lancer un tour nomme le fichier fautif",
                 fautif in str(corps.get("erreur", "")),
                 f"corps={corps}")

        # La session ouverte **avant** la panne doit rester lisible : elle ne
        # dépend pas du fichier cassé. C'est le chemin qui, avant ce correctif,
        # tombait pour un fichier d'agent **hors équipe**.
        code, corps, panne = requete("GET", f"{base}/sessions/{id_session}", jeton)
        verifier(f"{quoi} : la session déjà ouverte reste lisible (elle n'est pas cassée)",
                 panne is None and code == 200, f"code={code} panne={panne}")
        verifier(f"{quoi} : et elle dit « manquant » au lieu de se taire ou de mentir",
                 bool(corps) and bool(_presences(corps))
                 and all(v == "manquant" for v in _presences(corps).values()),
                 f"corps={corps}")

        instantane, panne = instantane_du_flux(base, id_session, jeton)
        verifier(f"{quoi} : le flux SSE a livré son instantané",
                 panne is None and bool(instantane),
                 f"panne={panne}")

        # On répare le coffre pour la panne suivante : chaque panne est éprouvée
        # seule, jamais en s'appuyant sur la précédente.
        if os.path.isdir(os.path.join(coffre, DOSSIER_AGENTS)):
            for nom in ("assistant", "batisseur", "contradicteur"):
                chemin = os.path.join(coffre, DOSSIER_AGENTS, f"{nom}.md")
                if not os.path.exists(chemin):
                    with open(chemin, "w", encoding="utf-8") as f:
                        f.write(AGENT.format(nom=nom))
            fichier_casse = os.path.join(coffre, DOSSIER_AGENTS, "casse.md")
            if os.path.exists(fichier_casse):
                os.remove(fichier_casse)
        else:
            os.makedirs(os.path.join(coffre, DOSSIER_AGENTS))
            for nom in ("assistant", "batisseur", "contradicteur"):
                with open(os.path.join(coffre, DOSSIER_AGENTS, f"{nom}.md"),
                          "w", encoding="utf-8") as f:
                    f.write(AGENT.format(nom=nom))

    # ------------------------------------------------- un fichier hors UTF-8
    # Une autre façon très ordinaire de casser un coffre : un éditeur qui
    # enregistre en Latin-1, un copier-coller d'un accent. La panne est du même
    # genre que les quatre précédentes, mais la **raison** ne l'est pas — et
    # c'est la raison qui dit quoi faire (« réenregistrer en UTF-8 »), pas un
    # « la fiche ne se lit pas » qui laisse chercher.
    print("\n=== un fichier d'agent qui n'est pas de l'UTF-8 ===")
    chemin_casse = os.path.join(coffre, DOSSIER_AGENTS, "casse.md")
    with open(chemin_casse, "wb") as f:
        f.write("---\nschema: 1\nkind: agent\nname: casse\n"
                .encode("utf-8") + "description: un caf\xe9 mal enregistr\xe9\n---\n"
                .encode("latin-1"))
    code, corps, panne = requete("GET", f"{base}/agents", jeton)
    verifier("un fichier hors UTF-8 se dit, nomme le fichier et dit quoi corriger",
             panne is None and code == 500
             and "casse.md" in str(corps.get("erreur", ""))
             and "UTF-8" in str(corps.get("erreur", "")),
             f"code={code} corps={corps} panne={panne}")
    os.remove(chemin_casse)

    # ------------------------------------------------- le filet général
    # Une panne **imprévue** — celle que personne n'a anticipée — doit elle
    # aussi répondre. C'est la panne qui, hier, coupait la connexion la plus
    # silencieusement : rien ne la nommait, rien ne la voyait.
    print("\n=== une panne imprévue ===")
    from obsia_ui import vault

    vraie_methode = vault.lister_agents

    def panne_inventee(chemin_coffre):
        raise RuntimeError("panne inventée, que rien n'attrapait")

    vault.lister_agents = panne_inventee
    try:
        code, corps, panne = requete("GET", f"{base}/agents", jeton)
        verifier("une panne imprévue répond quand même au lieu de couper la connexion",
                 panne is None and code is not None, f"code={code} panne={panne}")
        erreur = str(corps.get("erreur", ""))
        verifier("et elle se dit au lieu de se déguiser en silence",
                 "RuntimeError" in erreur or "interne" in erreur.lower(),
                 f"corps={corps}")
    finally:
        vault.lister_agents = vraie_methode

    # ------------------------------------------------- le filet ne ment pas
    # Deux pannes qui ne sont pas de la faute du serveur : le filet doit les
    # nommer pour ce qu'elles sont, sinon il remplace un silence par un
    # mensonge — et un 500 qui pourrait dire 400 est un mensonge.
    code, corps, panne = requete("POST", f"{base}/sessions", jeton,
                                 brut=b"{ceci n'est pas du JSON")
    verifier("un corps qui n'est pas du JSON reçoit un 400, pas un 500",
             panne is None and code == 400, f"code={code} corps={corps} panne={panne}")

    # --------------------------------------------------------- on referme
    verifier("le serveur de la suite est arrêté, pas seulement muet", arreter())

    print()
    if ECHECS:
        print(f"ÉCHECS ({len(ECHECS)}) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Tout est vert : le coffre illisible se dit au lieu de couper.")
    return 0


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
