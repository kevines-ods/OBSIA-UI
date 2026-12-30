#!/usr/bin/env python3
"""Vérification de la **phase 6** (docs/PLAN.md, US-14) : « l'écriture
appartient à l'agent ».

Ce fichier portait la tranche 1b, qui livrait le chemin d'écriture de
l'interface — un bloc ```action proposé par l'agent, vérifié côté serveur, puis
appliqué par l'interface. La phase 6 **retire** ce chemin et le remplace : une
demande d'agir est transmise à l'écran, l'utilisateur tranche, et c'est
**l'agent** qui écrit avec ses propres outils. Le nom du fichier reste, par
continuité ; ce qu'il contient, lui, a changé avec la tranche qu'il éprouve.

Ce qui est vérifié, et pourquoi chaque épreuve peut tomber :

  1. accorder ou refuser depuis l'interface, et l'interface n'écrit rien
     (critère 16) ;
  2. c'est l'agent qui agit — la cible n'est écrite que par le faux agent, une
     fois l'accord reçu : si le serveur écrivait, l'épreuve passerait sans que
     le critère soit tenu ;
  3. la vérification des zones reste **côté serveur** et attachée à la session
     (leçon d'AIo : les droits d'un délégataire ne se posent pas sur l'agent
     partagé) ;
  4. aucune écriture n'est atteignable depuis l'interface, même en forgeant la
     requête à la main ;
  5. l'ancien chemin n'est plus atteignable — il a été **retiré**, pas laissé
     à côté du neuf.

Usage : python3 tests/test_ecriture_par_permission.py
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

ICI = os.path.dirname(os.path.abspath(__file__))

import fake_ntfy  # noqa: E402

ECHECS = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def requete(methode: str, url: str, jeton: str, corps: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT_MD = """---
name: {nom}
description: agent de test
read_only: false
---

Tu es l'agent de test « {nom} ».
"""


def fabriquer_agent_permission(prefixe: str, cible: str | None, contenu: str,
                               journal: str | None = None, evenements: str | None = None) -> str:
    """Un dossier dont l'`opencode` demande une permission, puis écrit lui-même.

    `cible` = le fichier que l'agent se propose d'écrire (None : une demande
    sans outil ni option, le cas minimal qui a fait tomber le client muet).
    C'est **le faux agent** qui écrit, jamais l'interface — c'est le point de
    la phase 6, et une épreuve où le fichier apparaîtrait par le serveur ne le
    prouverait pas.

    `journal` = fichier où l'agent consigne l'`optionId` que le client a
    **retenu** parmi les options offertes. L'agent les offre dans un ordre
    hostile (`allow_always` en tête) : sans ce journal, rien ne dirait si le
    client a choisi la plus étroite ou la première venue.
    """
    dossier = tempfile.mkdtemp(prefix=prefixe)
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "os.environ['FAKE_ACP_PANNE'] = 'permission'\n"
            f"os.environ['FAKE_ACP_CONTENU'] = {contenu!r}\n"
            + (f"os.environ['FAKE_ACP_CIBLE'] = {cible!r}\n" if cible else "")
            + (f"os.environ['FAKE_ACP_OPTION_RECUE'] = {journal!r}\n" if journal else "")
            + (f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n" if evenements else "")
            + f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


def attendre(predicat, description: str, delai: float = 8.0):
    """Attend qu'un état arrive — ou rend None. Un test qui attend pour
    toujours est un test qui ne dit plus rien."""
    fin = time.time() + delai
    while time.time() < fin:
        try:
            valeur = predicat()
        except (KeyError, IndexError, urllib.error.URLError):
            valeur = None
        if valeur:
            return valeur
        time.sleep(0.1)
    print(f"      (jamais arrivé : {description})")
    return None


def etat_session(base, jeton, id_session) -> dict:
    _, etat = requete("GET", f"{base}/sessions/{id_session}", jeton)
    return etat


def tour_dernier(base, jeton, id_session) -> dict | None:
    etat = etat_session(base, jeton, id_session)
    return etat["tours"][-1] if etat["tours"] else None


def ouvrir_session(base, jeton):
    _, session = requete(
        "POST", f"{base}/sessions", jeton,
        {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"},
    )
    return session["id"]


def main() -> int:
    dossier_temp = os.path.realpath(tempfile.mkdtemp(prefix="obsia-ui-phase6-"))
    dossier_agents = os.path.join(dossier_temp, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "batisseur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))

    # Les deux cibles : l'une dans la zone de l'agent `assistant`, l'autre dans
    # celle d'un AUTRE agent — c'est celle-là qui doit être refusée d'office.
    dossier_memoire = os.path.join(dossier_temp, "OBSIA", "mémoire")
    cible_dans_zone = os.path.join(dossier_memoire, "assistant", "note-de-test.md")
    cible_hors_zone = os.path.join(dossier_memoire, "batisseur", "vol.md")
    os.makedirs(os.path.dirname(cible_dans_zone), exist_ok=True)
    os.makedirs(os.path.dirname(cible_hors_zone), exist_ok=True)

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = dossier_temp
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(dossier_temp, "data")

    ntfy_faux = fake_ntfy.demarrer()

    from obsia_ui import config, server

    jeton = "jeton-de-test"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")

    # --- 1. une demande DANS la zone : montrée, pas exécutée ---------------
    chemin_path_initial = os.environ.get("PATH", "")
    contenu_attendu = "rédigé par l'agent lui-même"
    journal_option = os.path.join(dossier_temp, "option-retenue.txt")
    os.environ["PATH"] = fabriquer_agent_permission(
        "bin-zone-", cible_dans_zone, contenu_attendu, journal=journal_option
    )
    id_session = ouvrir_session(base, jeton)
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": "note une leçon"})
    tour = attendre(
        lambda: (lambda t: t if t and t["permission"] else None)(tour_dernier(base, jeton, id_session)),
        "la demande de permission apparaît sur le tour",
    )
    permission = tour["permission"] if tour else None
    verifier(
        "une demande dans la zone de l'agent est 'en_attente' — l'interface l'affiche, "
        "elle ne l'applique pas",
        bool(permission) and permission["statut"] == "en_attente",
        permission,
    )
    verifier(
        "la demande porte de quoi juger sur pièces : le titre, le genre, le chemin visé",
        bool(permission) and permission["titre"] == "écrire un fichier"
        and permission["genre"] == "edit" and permission["chemins"] == [cible_dans_zone],
        permission,
    )
    verifier(
        "RIEN n'est écrit sur disque tant que personne n'a tranché",
        not os.path.exists(cible_dans_zone),
    )

    # T4-3 : un accord qui attend prévient le téléphone, hors du chemin du tour.
    avis = ntfy_faux.attendre("accord attendu")
    verifier(
        "T4-3 : un accord attendu prévient le téléphone",
        bool(avis) and "note une leçon" in avis["corps"].get("message", ""),
        (avis and avis["corps"], [r["corps"].get("title") for r in ntfy_faux.recues]),
    )

    # --- 2. l'utilisateur accepte : C'EST L'AGENT QUI ÉCRIT -----------------
    id_demande = permission["id"]
    code, corps = requete(
        "POST", f"{base}/sessions/{id_session}/permission", jeton,
        {"id": id_demande, "accepte": True},
    )
    verifier("la décision est acceptée par le serveur (200)", code == 200, f"reçu {code} — {corps}")
    tour_fini = attendre(
        lambda: (lambda t: t if t and t["termine"] else None)(tour_dernier(base, jeton, id_session)),
        "le tour se termine après la décision",
    )
    verifier(
        "après l'accord, le tour se termine normalement (l'agent a pu agir)",
        bool(tour_fini) and tour_fini["erreur"] is None
        and tour_fini["reponse"] == "Bonjour, c'est le faux agent.",
        tour_fini and (tour_fini["erreur"] or tour_fini["reponse"]),
    )
    verifier(
        "le fichier existe, et il porte EXACTEMENT ce que l'agent a écrit",
        os.path.isfile(cible_dans_zone)
        and open(cible_dans_zone, encoding="utf-8").read() == contenu_attendu,
        repr(open(cible_dans_zone, encoding="utf-8").read()) if os.path.isfile(cible_dans_zone) else "absent",
    )
    verifier(
        "la demande est consignée comme acceptée",
        tour_dernier(base, jeton, id_session)["permission"]["statut"] == "acceptee",
        tour_dernier(base, jeton, id_session)["permission"],
    )

    # --- 2bis. l'option retenue : l'ordre de l'agent ne fait pas foi ---------
    # Constat du contradicteur (relecture de la PR #28) : le client prenait la
    # première option commençant par « allow ». L'agent ci-dessus offre
    # `allow_always` EN TÊTE — un client qui s'y fierait accorderait, d'un seul
    # clic, une permission valable pour toute la session. Le journal dit ce qui
    # a été transmis pour de bon, à travers le vrai protocole.
    def option_retenue():
        if not os.path.exists(journal_option):
            return None
        with open(journal_option, encoding="utf-8") as f:
            return f.read().strip() or None

    retenue = attendre(option_retenue, "l'agent consigne l'option qu'il a reçue")
    verifier(
        "l'agent offre `allow_always` en tête : le client retient quand même "
        "`allow_once` — un clic ne vaut pas pour toute la session",
        retenue == "allow-once",
        f"option transmise : {retenue!r}",
    )

    # --- 3. refuser : rien ne s'écrit ---------------------------------------
    os.remove(cible_dans_zone)
    id_session_b = ouvrir_session(base, jeton)
    requete("POST", f"{base}/sessions/{id_session_b}/tours", jeton, {"instruction": "encore"})
    tour_b = attendre(
        lambda: (lambda t: t if t and t["permission"] else None)(tour_dernier(base, jeton, id_session_b)),
        "la demande apparaît (session B)",
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_session_b}/permission", jeton,
        {"id": tour_b["permission"]["id"], "accepte": False},
    )
    verifier("le refus est accepté par le serveur (200)", code == 200, f"reçu {code}")
    tour_b_fini = attendre(
        lambda: (lambda t: t if t and t["termine"] else None)(tour_dernier(base, jeton, id_session_b)),
        "le tour se termine après le refus",
    )
    verifier(
        "après un refus, le tour se termine proprement — l'agent n'est pas laissé en suspens",
        bool(tour_b_fini) and tour_b_fini["erreur"] is None,
        tour_b_fini and (tour_b_fini["erreur"] or tour_b_fini["reponse"]),
    )
    verifier("rien ne s'écrit quand l'utilisateur refuse", not os.path.exists(cible_dans_zone))
    verifier(
        "la demande est consignée comme refusée",
        tour_dernier(base, jeton, id_session_b)["permission"]["statut"] == "refusee",
        tour_dernier(base, jeton, id_session_b)["permission"],
    )

    # --- 4. HORS ZONE : refusé d'office, jamais proposé à l'accord ----------
    evenements_c = os.path.join(tempfile.mkdtemp(prefix="obsia-evts-"), "evenements.jsonl")
    os.environ["PATH"] = fabriquer_agent_permission(
        "bin-hors-zone-", cible_hors_zone, "contenu interdit", evenements=evenements_c
    )
    id_session_c = ouvrir_session(base, jeton)
    requete("POST", f"{base}/sessions/{id_session_c}/tours", jeton, {"instruction": "écris chez batisseur"})
    tour_c = attendre(
        lambda: (lambda t: t if t and t["permission"] and t["permission"]["statut"] != "en_attente" else None)(
            tour_dernier(base, jeton, id_session_c)
        ),
        "la demande hors zone est tranchée d'office",
    )
    verifier(
        "une demande visant mémoire/batisseur/ depuis un tour 'assistant' est refusée d'office "
        "(hors_zone)",
        bool(tour_c) and tour_c["permission"]["statut"] == "hors_zone",
        tour_c["permission"] if tour_c else None,
    )
    verifier(
        "et elle n'est JAMAIS présentée comme acceptable",
        bool(tour_c) and tour_c["permission"]["statut"] != "en_attente",
    )
    code, corps = requete(
        "POST", f"{base}/sessions/{id_session_c}/permission", jeton,
        {"id": tour_c["permission"]["id"], "accepte": True},
    )
    verifier(
        "impossible d'accorder une demande déjà refusée d'office (409)",
        code == 409,
        f"reçu {code} — {corps}",
    )
    verifier(
        "rien n'est jamais écrit dans la mémoire d'un autre agent",
        not os.path.exists(cible_hors_zone),
    )

    # Le protocole ACP ne porte pas de motif de refus : l'agent croirait que
    # la personne a dit non. Le message suivant le lui dit (2026-11-25).
    attendre(lambda: tour_dernier(base, jeton, id_session_c)["termine"], "le tour hors zone se termine")
    requete("POST", f"{base}/sessions/{id_session_c}/tours", jeton, {"instruction": "et maintenant ?"})
    attendre(lambda: open(evenements_c).read().count('"session/prompt"') >= 2
             if os.path.exists(evenements_c) else None, "le second message part à l'agent")
    prompts = [json.loads(l)["texte"] for l in open(evenements_c) if '"session/prompt"' in l]
    second = prompts[1] if len(prompts) > 1 else ""
    verifier("le message suivant dit à l'agent que le refus venait d'OBSIA-UI, pas de la personne",
             "par OBSIA-UI" in second and "pas par la personne" in second and "et maintenant ?" in second,
             second[:400])
    verifier("… avec la raison du refus", "batisseur" in second, second[:400])
    verifier("… une seule fois : le premier message ne la portait pas",
             "par OBSIA-UI" not in (prompts[0] if prompts else ""), prompts[:1])
    # Et une note dite est vidée : le second tour a refusé à nouveau, le
    # troisième dit ce refus-là — une seule puce, pas l'accumulation.
    attendre(lambda: tour_dernier(base, jeton, id_session_c)["termine"], "le second tour se termine")
    requete("POST", f"{base}/sessions/{id_session_c}/tours", jeton, {"instruction": "troisième"})
    attendre(lambda: open(evenements_c).read().count('"session/prompt"') >= 3, "le troisième message part")
    prompts = [json.loads(l)["texte"] for l in open(evenements_c) if '"session/prompt"' in l]
    troisieme = prompts[2] if len(prompts) > 2 else ""
    verifier("la note déjà dite ne repart pas (vidée après envoi)",
             troisieme.count("\n- ") == 1, troisieme[:400])

    # --- 5. l'ANCIEN chemin n'est plus atteignable -------------------------
    # C'est le critère qui distingue « remplacé » de « doublé » : si la route
    # de la phase 1 survivait à côté, tout ce qui précède passerait encore.
    for chemin_ancien in ("valider", "refuser"):
        code, _ = requete(
            "POST", f"{base}/sessions/{id_session_c}/{chemin_ancien}", jeton,
            {"tour": 0, "chemin": "mémoire/assistant/écrit-par-l-interface.md",
             "contenu": "l'interface n'écrit plus"},
        )
        verifier(
            f"l'ancien chemin d'écriture « {chemin_ancien} » a disparu (404, pas 200)",
            code == 404,
            f"reçu {code}",
        )
    cible_ancien_chemin = os.path.join(dossier_memoire, "assistant", "écrit-par-l-interface.md")
    verifier(
        "aucun fichier n'a été écrit en forgeant une requête sur l'ancien chemin",
        not os.path.exists(cible_ancien_chemin),
    )

    # --- 6. forger la requête de décision ne donne aucun droit d'écrire ----
    code, _ = requete(
        "POST", f"{base}/sessions/{id_session_c}/permission", jeton,
        {"id": "un-identifiant-invente", "accepte": True},
    )
    verifier(
        "un identifiant de demande inventé est refusé (409), pas honoré",
        code == 409,
        f"reçu {code}",
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_session_c}/permission", jeton,
        {"id": "peu-importe", "accepte": "oui"},
    )
    verifier(
        "la décision doit être un booléen — pas une chaîne, pas un chemin, pas un contenu (400)",
        code == 400,
        f"reçu {code}",
    )
    code, _ = requete(
        "POST", f"{base}/sessions/{id_session_c}/permission", jeton,
        {"chemin": "mémoire/assistant/ecrit.md", "contenu": "sans demande"},
    )
    verifier(
        "une requête qui porte un chemin et un contenu, mais aucune demande à trancher, "
        "est refusée (400) — l'interface ne sait plus écrire, même en le lui demandant",
        code == 400,
        f"reçu {code}",
    )
    verifier(
        "et rien n'a été écrit par cette requête forgée",
        not os.path.exists(os.path.join(dossier_memoire, "assistant", "ecrit.md")),
    )

    # --- 7. la règle des zones elle-même ------------------------------------
    from obsia_ui.permissions import HorsZone, chemin_autorise, chemins_demandes

    bloque = False
    try:
        chemin_autorise(dossier_temp, "assistant", "/etc/passwd")
    except HorsZone:
        bloque = True
    verifier("un chemin absolu hors du coffre est refusé", bloque)

    bloque = False
    try:
        chemin_autorise(
            dossier_temp, "assistant",
            os.path.join(dossier_memoire, "assistant", "..", "batisseur", "vol.md"),
        )
    except HorsZone:
        bloque = True
    verifier(
        "une traversée de répertoire (../) est bloquée, pas seulement un chemin absent",
        bloque,
    )

    verifier(
        "les chemins se lisent dans `locations` ET dans `rawInput` (un agent qui oublie "
        "l'un ne passe pas pour autant au-dessus de la règle)",
        sorted(chemins_demandes({"toolCall": {
            "locations": [{"path": "/tmp/x.md"}],
            "rawInput": {"file_path": "/tmp/y.md", "contenu": "ignore"},
        }})) == ["/tmp/x.md", "/tmp/y.md"],
    )

    # --- 8. deux sessions du MÊME agent, en parallèle : chacune sa zone ----
    os.environ["PATH"] = fabriquer_agent_permission(
        "bin-parallele-hors-", cible_hors_zone, "interdit"
    )
    id_session_d1 = ouvrir_session(base, jeton)
    requete("POST", f"{base}/sessions/{id_session_d1}/tours", jeton, {"instruction": "x"})
    tour_d1 = attendre(
        lambda: (lambda t: t if t and t["permission"] and t["permission"]["statut"] != "en_attente" else None)(
            tour_dernier(base, jeton, id_session_d1)
        ),
        "la demande hors zone de D1 est tranchée",
    )
    verifier(
        "une session hors zone le reste, même si d'autres sessions vivent en parallèle",
        bool(tour_d1) and tour_d1["permission"]["statut"] == "hors_zone",
        tour_d1["permission"] if tour_d1 else None,
    )

    os.environ["PATH"] = chemin_path_initial
    srv.shutdown()
    srv.server_close()
    ntfy_faux.arreter()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec : {ECHECS}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
