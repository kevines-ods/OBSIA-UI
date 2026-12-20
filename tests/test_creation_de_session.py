#!/usr/bin/env python3
"""Caractérisation de `POST /sessions` — figée avant l'extraction de T4-2.

T4-2 (`POST /demandes`) doit créer une session **par le même chemin** que
`POST /sessions`, sans en dupliquer la logique. Ce chemin est donc sorti de
la route en une méthode réutilisable. Cette suite fige, **avant** de toucher
une ligne, ce que chaque branche rend aujourd'hui : le statut, le message
d'erreur exact, et ce que porte la session créée (agent, fournisseur,
modèle, chantier, projet, version, niveau, équipe).

Elle ne juge pas que ces réponses soient bonnes : elle dit qu'elles ne
changent pas. Une réponse qui doit changer se change ici, à part, en le
disant.

Usage : python3 tests/test_creation_de_session.py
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

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

ECHECS = []

AGENT_MD = "---\nname: {nom}\ndescription: Un agent de test.\nread_only: false\n---\n\n# {nom}\n"
CARNET = "---\nagent: batisseur\nprojet: Alpha\nstatut: en cours\n---\n\n# Carnet\n"
EQUIPE = """---
nom: {nom}
chantier: {carnet}
agents:
{lignes}
---

Une équipe de test.
"""
DOSSIER_EQUIPES = os.path.join("PROJETS", "OBSIA-UI", "documents", "équipes")
CHAMPS = ("agent", "fournisseur", "modele", "chantier", "projet", "version", "niveau")


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def ecrire(chemin, contenu):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu)


def poster(base, corps):
    req = urllib.request.Request(
        base + "/sessions", data=json.dumps(corps).encode(), method="POST",
        headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def liberer(base, rendu):
    """M3 (US-104) : une conversation par carnet — la création suivante sur le
    même carnet serait redirigée ; celle-ci est donc supprimée."""
    if rendu.get("chantier") and rendu.get("id"):
        req = urllib.request.Request(
            f"{base}/sessions/{rendu['id']}/suppression", data=b"{}", method="POST",
            headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10):
            pass


def poster_tour(base, id_session, corps):
    req = urllib.request.Request(
        f"{base}/sessions/{id_session}/tours", data=json.dumps(corps).encode(), method="POST",
        headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def projection(corps):
    vue = {k: corps.get(k) for k in CHAMPS}
    equipe = corps.get("equipe")
    vue["equipe"] = equipe and {"nom": equipe["nom"], "agents": [a["agent"] for a in equipe["agents"]]}
    return vue


def main():
    tmp = tempfile.mkdtemp(prefix="obsia-creation-")
    try:
        coffre = os.path.join(tmp, "coffre")
        donnees = os.path.join(tmp, "donnees")
        for nom in ("assistant", "batisseur", "contradicteur"):
            ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), AGENT_MD.format(nom=nom))
        carnet_rel = "PROJETS/Alpha/carnets/2026-11-08-alpha.md"
        ecrire(os.path.join(coffre, carnet_rel), CARNET)
        from obsia_ui import chantiers
        carnet = chantiers.lister_chantiers(coffre)[0].carnet
        ecrire(os.path.join(coffre, DOSSIER_EQUIPES, "revue.md"), EQUIPE.format(
            nom="Revue", carnet=carnet,
            lignes="  - contradicteur | acp | claude | relire\n  - batisseur | openai_compat | qwen3 | corriger"))
        ecrire(os.path.join(coffre, DOSSIER_EQUIPES, "vieille.md"), EQUIPE.format(
            nom="Vieille", carnet=carnet, lignes="  - batisseur | ollama | llama3 | faire"))
        ecrire(os.path.join(coffre, DOSSIER_EQUIPES, "fantome.md"), EQUIPE.format(
            nom="Fantome", carnet=carnet, lignes="  - absent | openai_compat | qwen3 | faire"))
        for f in ("double-1.md", "double-2.md"):
            ecrire(os.path.join(coffre, DOSSIER_EQUIPES, f), EQUIPE.format(
                nom="Double", carnet=carnet, lignes="  - batisseur | openai_compat | qwen3 | faire"))

        from obsia_ui import versions
        registre = versions.Registre(donnees)
        v_ok = registre.creer("Bâtisseur local", "batisseur", "openai_compat", "qwen3", niveau="confiance")
        v_sous = registre.creer("Petite main", "batisseur", "openai_compat", "qwen3", catalogue="sous-agent")
        v_orph = registre.creer("Orpheline", "disparu", "openai_compat", "qwen3")
        v_outil = registre.creer("Sans outil", "batisseur", "acp:outil-inexistant", "m")
        v_assist = registre.creer("Contradicteur local", "contradicteur", "openai_compat", "qwen3")

        # Un fournisseur qui accepte la connexion et ne répond jamais : le
        # premier tour reste en vol, le second doit trouver le fil occupé.
        muet = socket.socket()
        muet.bind(("127.0.0.1", 0))
        muet.listen(8)
        os.environ["OBSIA_UI_OPENAI_BASE_URL"] = f"http://127.0.0.1:{muet.getsockname()[1]}"
        os.environ["OBSIA_UI_OPENAI_API_KEY"] = "cle-de-test"
        os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                           "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
        from obsia_ui import config, server
        srv = server.construire_serveur(config.charger())
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        time.sleep(0.2)
        try:
            refus = [
                ("équipe inconnue", {"equipe": "Personne"}, 400,
                 "Équipe inconnue : 'Personne'. L'interface ne propose que les équipes du coffre."),
                ("équipe sur Ollama", {"equipe": "Vieille"}, 400,
                 "Équipe « Vieille » : la ligne de « batisseur » vise Ollama, qui n'est plus pris en charge. "
                 "Corrigez son fournisseur dans le fichier de l'équipe (openai_compat ou acp)."),
                ("version inconnue", {"version": "nimporte"}, 400,
                 "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."),
                ("version non textuelle", {"version": 3}, 400,
                 "Version d'agent inconnue : elle a peut-être été supprimée du panneau Agents."),
                ("version de sous-agent", {"version": v_sous["id"]}, 400,
                 "La version « Petite main » est une version de sous-agent : elle ne peut pas ouvrir de "
                 "conversation. Choisissez une version d'agent."),
                ("version orpheline", {"version": v_orph["id"]}, 400,
                 "La version « Orpheline » est orpheline : l'agent « disparu » n'est plus déclaré par le coffre. "
                 "Elle reste au panneau Agents, où vous pouvez lui réaffecter un agent déclaré, ou la supprimer."),
                ("version sans outil", {"version": v_outil["id"]}, 400,
                 "La version « Sans outil » vise un outil qui n'est plus disponible sur cette machine "
                 "(« acp:outil-inexistant »). Corrigez-la ou supprimez-la au panneau Agents."),
                ("chantier inconnu", {"chantier": "rien"}, 400,
                 "Chantier inconnu : 'rien'. L'interface ne propose que les chantiers en cours du coffre."),
                # Tranche A : le chantier suit la version — un chantier inconnu
                # est refusé de la même façon, version choisie ou non.
                ("version et chantier inconnu", {"version": v_ok["id"], "chantier": "rien"}, 400,
                 "Chantier inconnu : 'rien'. L'interface ne propose que les chantiers en cours du coffre."),
                ("chantier non textuel", {"chantier": 7}, 400,
                 "Chantier inconnu : 7. L'interface ne propose que les chantiers en cours du coffre."),
                ("fournisseur Ollama", {"agent": "assistant", "fournisseur": "ollama"}, 400,
                 "Ollama n'est plus pris en charge : choisissez opencode (ACP) ou l'API compatible OpenAI (llama-swap)."),
                ("ACP sans nom d'agent", {"agent": "assistant", "fournisseur": "acp"}, 400,
                 "Un agent en ligne de commande se lance par son nom : choisissez-le dans la liste "
                 "(claude, vibe, opencode…)."),
            ]
            for nom, corps, statut_attendu, erreur in refus:
                statut, rendu = poster(base, corps)
                verifier(f"refus inchangé : {nom}", (statut, rendu) == (statut_attendu, {"erreur": erreur}),
                         f"{statut} {rendu!r}")

            for nom, corps, statut_attendu, mot in [
                ("équipe ambiguë", {"equipe": "Double"}, 400, "Double"),
                ("équipe à agent absent", {"equipe": "Fantome"}, 400, "Équipe « Fantome » : "),
                ("agent absent", {"agent": "absent"}, 400, "absent"),
            ]:
                statut, rendu = poster(base, corps)
                verifier(f"refus inchangé : {nom}",
                         statut == statut_attendu and list(rendu) == ["erreur"] and mot in rendu["erreur"],
                         f"{statut} {rendu!r}")

            vide = {"chantier": "", "projet": "", "version": "", "equipe": None}
            creations = [
                ("équipe", {"equipe": "Revue"}, {
                    "agent": "contradicteur", "fournisseur": "acp", "modele": "claude", "chantier": carnet,
                    "projet": "Alpha", "version": "", "niveau": "prudent",
                    "equipe": {"nom": "Revue", "agents": ["contradicteur", "batisseur"]}}),
                ("version", {"version": v_ok["id"], "agent": "ignoré"}, {
                    **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "qwen3",
                    "version": "Bâtisseur local", "niveau": "confiance"}),
                # Tranche A : la version ne court-circuite plus le chantier —
                # la session se rattache au chantier donné, l'agent restant
                # celui de la version.
                ("version et chantier", {"version": v_ok["id"], "chantier": carnet}, {
                    **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "qwen3",
                    "chantier": carnet, "projet": "Alpha", "version": "Bâtisseur local",
                    "niveau": "confiance"}),
                ("version et chantier vide", {"version": v_ok["id"], "chantier": ""}, {
                    **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "qwen3",
                    "version": "Bâtisseur local", "niveau": "confiance"}),
                ("rien de désigné, sans version par défaut", {}, {
                    **vide, "agent": "assistant", "fournisseur": "openai_compat", "modele": "", "niveau": "prudent"}),
                ("agent, fournisseur et modèle", {"agent": "batisseur", "fournisseur": "acp", "modele": " claude "}, {
                    **vide, "agent": "batisseur", "fournisseur": "acp", "modele": "claude", "niveau": "prudent"}),
                ("fournisseur nul", {"agent": "batisseur", "fournisseur": None}, {
                    **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "", "niveau": "prudent"}),
                ("chantier, version de l'agent du carnet", {"chantier": carnet}, {
                    **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "qwen3",
                    "chantier": carnet, "projet": "Alpha", "version": "Bâtisseur local", "niveau": "confiance"}),
                ("chantier et agent nommé : sans version", {"chantier": carnet, "agent": "assistant"}, {
                    **vide, "agent": "assistant", "fournisseur": "openai_compat", "modele": "",
                    "chantier": carnet, "projet": "Alpha", "niveau": "prudent"}),
                # Choix agent/version (2026-12-04) : un carnet ouvert avec le
                # mauvais agent se reprend sur la version d'un autre agent.
                ("version d'un autre agent rattachée au chantier", {"version": v_assist["id"], "chantier": carnet}, {
                    **vide, "agent": "contradicteur", "fournisseur": "openai_compat", "modele": "qwen3",
                    "chantier": carnet, "projet": "Alpha", "version": "Contradicteur local", "niveau": "prudent"}),
            ]
            for nom, corps, attendu in creations:
                statut, rendu = poster(base, corps)
                vue = projection(rendu) if statut == 201 else rendu
                verifier(f"création inchangée : {nom}", statut == 201 and vue == attendu, f"{statut} {vue!r}")
                if statut == 201:
                    liberer(base, rendu)

            registre.fixer_defaut(v_ok["id"])
            statut, rendu = poster(base, {})
            verifier("création inchangée : rien de désigné, version par défaut",
                     statut == 201 and projection(rendu) == {
                         **vide, "agent": "batisseur", "fournisseur": "openai_compat", "modele": "qwen3",
                         "version": "Bâtisseur local", "niveau": "confiance"}, f"{statut} {rendu!r}")

            # --- POST /sessions/<id>/tours (le chemin que T4-2 réutilise) ---
            statut, rendu = poster_tour(base, "inconnue", {"instruction": "bonjour"})
            verifier("tour inchangé : session introuvable", (statut, rendu) == (404, {"erreur": "session introuvable"}),
                     f"{statut} {rendu!r}")
            _, s_cible = poster(base, {"agent": "contradicteur", "fournisseur": "openai_compat", "modele": "m"})
            statut, rendu = poster_tour(base, s_cible["id"], {"instruction": "  "})
            verifier("tour inchangé : instruction vide", (statut, rendu) == (400, {"erreur": "instruction vide"}),
                     f"{statut} {rendu!r}")
            statut, rendu = poster_tour(base, s_cible["id"], {"instruction": "relis"})
            verifier("tour inchangé : 202 et l'instruction",
                     (statut, rendu) == (202, {"tour": {"instruction": "relis"}}), f"{statut} {rendu!r}")
            statut, rendu = poster_tour(base, s_cible["id"], {"instruction": "encore"})
            verifier("tour inchangé : fil occupé", statut == 409 and list(rendu) == ["erreur"]
                     and "encore en cours" in rendu["erreur"], f"{statut} {rendu!r}")
            _, s_absent = poster(base, {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
            os.remove(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"))
            statut, rendu = poster_tour(base, s_absent["id"], {"instruction": "bonjour"})
            verifier("tour inchangé : agent disparu", statut == 400 and list(rendu) == ["erreur"]
                     and "assistant" in rendu["erreur"], f"{statut} {rendu!r}")
        finally:
            srv.shutdown()
            muet.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
