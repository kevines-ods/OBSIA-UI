#!/usr/bin/env python3
"""2026-11-15 — le bac à sable des sous-agents (bubblewrap), décision du jour.

Tout sous-agent lancé (claude, opencode, vibe) tourne sous `bwrap` : le coffre
monté en lecture seule, un seul dossier ouvert en écriture —
`0-EN-VRAC/<nom-assaini-de-la-version>/` —, `$HOME` en tmpfs avec seulement
ce que le pont exige en lecture, `/proc` isolé (`--unshare-pid`) et
l'environnement épuré **avant** exec (jamais de valeur dans argv). Le réseau
est fermé depuis le relais (mode journal) : tout passe par lui, tout y est
consigné — la carte et la page le disent.

Et : le juge de la voie sous-agent et le bac disent **la même chose** — la
zone d'écriture devient le dossier ouvert, rien d'autre (option A validée).

Cette suite prouve :

  1. `bwrap` absent : aucun sous-agent lançable, raison affichée (fail-closed) ;
  2. le nom de dossier assaini, le dossier créé s'il manque, et le juge qui
     n'accorde l'écriture QUE dans ce dossier — le reste de `0-EN-VRAC/`
     compris ;
  3. les murs de la commande : coffre en lecture seule, dossier ouvert et
     dossier de travail en écriture, `--unshare-pid`, réseau fermé (`--unshare-net`)
     — réseau fermé, relais du jour — et l'environnement épuré ;
  4. preuve réelle dans un faux coffre : écrire dans le dossier ouvert
     réussit, écrire ailleurs dans le coffre échoue, lire un fichier hors
     bac échoue, lire le coffre marche ;
  5. vibe : « ask » posé à l'ouverture et **vérifié** par les modes annoncés
     (vibe accepte un mode inconnu en silence) ; sans modes annoncés le
     sous-agent ne part pas ; sa permission, qui ne porte que `toolCallId`,
     reçoit le genre et le chemin de la notification `tool_call`.

Usage : python3 tests/test_bac_sous_agents.py
"""

import json
import os
import subprocess
import sys
import shutil
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import bac, sous_agents  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


#: Le faux pont vibe : `{modes}` et `{chemin}` sont les deux trous du format,
#: tout le reste est littéral (les accolades ACP y sont doublées).
SOURCE_PONT = """#!{python}
import json, os, sys

JOURNAL = os.environ["FAUX_VIBE_JOURNAL"]

def note(m):
    with open(JOURNAL, "a") as j:
        j.write(json.dumps({{"lu": m}}) + "\\n")

def envoyer(m):
    sys.stdout.write(json.dumps(m) + "\\n")
    sys.stdout.flush()

id_prompt = None
for ligne in sys.stdin:
    try:
        m = json.loads(ligne)
    except ValueError:
        continue
    note(m)
    if m.get("method") == "initialize":
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": {{"sessionId": "s1"}}}})
    elif m.get("method") == "session/new":
        r = {{"sessionId": "s1", "modes": {modes}}}
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": r}})
    elif m.get("method") == "session/set_mode":
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": {{}}}})
    elif m.get("method") == "session/prompt":
        id_prompt = m["id"]
        chemin = {chemin}
        envoyer({{"jsonrpc": "2.0", "method": "session/update", "params": {{"sessionId": "s1",
            "update": {{"sessionUpdate": "tool_call", "toolCallId": "t1", "kind": "write",
                       "title": "écrire", "name": "write",
                       "locations": [{{"path": chemin}}],
                       "rawInput": {{"file_path": chemin, "content": "x"}}}}}}}})
        envoyer({{"jsonrpc": "2.0", "id": 50, "method": "session/request_permission",
            "params": {{"sessionId": "s1", "toolCall": {{"toolCallId": "t1"}},
                       "options": [{{"optionId": "allow-once", "name": "Yes", "kind": "allow_once"}},
                                   {{"optionId": "reject", "name": "No", "kind": "reject_once"}}]}}}})
        demande = {{"sessionId": "s1", "toolCall": {{"toolCallId": "t1"}},
                    "options": [{{"optionId": "allow-once", "name": "Yes", "kind": "allow_once"}},
                                {{"optionId": "reject", "name": "No", "kind": "reject_once"}}]}}
        note({{"envoyee": demande}})
        envoyer({{"jsonrpc": "2.0", "id": 50, "method": "session/request_permission",
            "params": demande}})
    elif "result" in m and isinstance(m.get("result"), dict) and m["result"].get("outcome"):
        # La décision arrive : le tour finit, sur l'id du prompt.
        envoyer({{"jsonrpc": "2.0", "id": id_prompt, "result": {{"stopReason": "end_turn",
                   "usage": {{"totalTokens": 1, "inputTokens": 1, "outputTokens": 1,
                             "contextWindow": 100}}}}}})
"""


def main():
    # Le relais du bac (réseau fermé depuis la tranche A1) : la suite vit
    # sous un `$XDG_RUNTIME_DIR` jetable et démarre son propre relais — les
    # murs refusent de se bâtir sans (fail-closed).
    from obsia_ui import relais as module_relais
    xdg_garde = os.environ.get("XDG_RUNTIME_DIR")
    faux_xdg = tempfile.mkdtemp(prefix="obsia-xdg-")
    os.environ["XDG_RUNTIME_DIR"] = faux_xdg
    le_relais = module_relais.Relais(os.path.join(faux_xdg, "donnees"))
    le_relais.demarrer()
    faux = tempfile.mkdtemp(prefix="obsia-bac-")
    coffre = os.path.join(faux, "coffre")
    travail = os.path.join(faux, "chantier")
    os.makedirs(os.path.join(coffre, "0-EN-VRAC"))
    os.makedirs(travail)

    # ------------------------------------------------- 1. fail-closed bwrap
    reel = bac.disponible()
    verifier("bwrap présent : la preuve réelle court" if reel
             else "bwrap absent ici : la preuve réelle est sautée, le reste juge", True)
    intact = bac._BINAIRE
    for outil in ("acp:opencode", "acp:claude", "acp:vibe"):
        version = {"id": "x", "nom": "s", "agent": "assistant", "outil": outil,
                   "niveau": "confiance", "catalogue": "sous-agent"}
        ok, raison = sous_agents.lancable(version)
        if reel:
            verifier(f"bwrap présent : {outil} lançable", ok, raison)
        else:
            verifier(f"bwrap absent : {outil} refusé (fail-closed)",
                      ok is False and "bwrap" in raison, raison)
    try:
        bac._BINAIRE = "/bwrap/inexistant-pour-le-test"
        for outil in ("acp:opencode", "acp:claude", "acp:vibe"):
            ok, raison = sous_agents.lancable({"outil": outil})
            verifier(f"bwrap introuvable : {outil} refusé, raison affichée",
                     ok is False and "bwrap" in raison and "sous-agent" in raison, raison)
    finally:
        bac._BINAIRE = intact

    # ------------------------------------- 2. le dossier ouvert et le juge
    verifier("le nom de la version s'assanit pour le dossier",
             bac.assainir("Écrivain (claude) — 3 !") == "ecrivain-claude-3",
             bac.assainir("Écrivain (claude) — 3 !"))
    verifier("un nom absent ne donne pas un dossier vide", bac.assainir("   ") != "")
    dossier = bac.dossier_ouvert(coffre, "Écrivain (claude)")
    verifier("le dossier ouvert se crée manquant, au nom assaini",
             os.path.isdir(dossier)
             and dossier == os.path.join(coffre, "0-EN-VRAC", "ecrivain-claude"), dossier)
    verifier("un dossier déjà là ne se recrée pas",
             bac.dossier_ouvert(coffre, "Écrivain (claude)") == dossier)

    from obsia_ui.gestionnaire.agents import est_dans_le_bac
    dans = os.path.join(dossier, "compte-rendu.md")
    verifier("le juge accorde l'écriture dans le dossier ouvert",
             est_dans_le_bac([dans], dossier))
    verifier("le juge refuse le reste de 0-EN-VRAC",
             not est_dans_le_bac([os.path.join(coffre, "0-EN-VRAC", "ailleurs.md")], dossier))
    verifier("le juge refuse les autres zones du coffre",
             not est_dans_le_bac([os.path.join(coffre, "0-SAVOIRS", "une-note.md")], dossier))
    verifier("le juge refuse une demande sans chemin", not est_dans_le_bac([], dossier))

    # ------------------------------------------- 3. les murs et l'environnement
    murs = bac.commande([sys.executable, "-c", "pass"], socket_rela=le_relais.chemin,
                        racine=coffre, ouvert=dossier, dossier_travail=travail)
    texte = " ".join(murs)
    verifier("la cible suit les murs, sans valeur d'environnement",
             murs[-3:] == [sys.executable, "-c", "pass"], str(murs[-3:]))
    verifier("le coffre est monté en lecture seule",
             f"--ro-bind {coffre} {coffre}" in texte)
    verifier("le seul dossier du coffre ouvert en écriture est celui de la version",
             f"--bind {dossier} {dossier}" in texte
             and f"--bind {coffre} {coffre}" not in texte)
    verifier("le dossier de travail reste inscriptible (le contrat y vit)",
             f"--bind {travail} {travail}" in texte)
    verifier("/proc est isolé", "--unshare-pid" in texte)
    verifier("le réseau est fermé dans le bac", "--unshare-net" in texte)
    verifier("$HOME est jetable", f"--tmpfs {os.path.expanduser('~')}" in texte)

    env = {"PATH": "/usr/bin:/bin", "HOME": "/home/qqun", "MISTRAL_API_KEY": "cle-du-modele",
           "OBSIA_UI_TOKEN": "le-jeton-que-lagent-ne-doit-pas-voir",
           "OBSIA_UI_DATA": "/partout/donnees", "TERM": "xterm", "USER": "kevines",
           "OPENCODE_CONFIG_CONTENT": "{}", "ANTHROPIC_AUTH_TOKEN": "at"}
    propre = bac.epurer(env, supplement={"OPENCODE_CONFIG_CONTENT": "{}"})
    verifier("le jeton de l'interface n'entre pas dans le bac",
             "OBSIA_UI_TOKEN" not in propre and "OBSIA_UI_DATA" not in propre, str(sorted(propre)))
    verifier("le complément du pont entre en entier dans le bac",
             propre.get("OPENCODE_CONFIG_CONTENT") == "{}")
    verifier("la clé du modèle entre dans le bac (le pont en a besoin)",
             propre.get("MISTRAL_API_KEY") == "cle-du-modele"
             and propre.get("ANTHROPIC_AUTH_TOKEN") == "at")
    verifier("l'épure garde le minimum vital et jette le reste",
             propre.get("PATH") == "/usr/bin:/bin" and propre.get("TERM") == "xterm"
             and "USER" not in propre, str(sorted(propre)))

    # --------------------------------- 4. preuve réelle dans un faux coffre
    if bac.disponible():
        temoin_hors_bac = os.path.join(faux, "temoin-hors-bac.txt")
        with open(temoin_hors_bac, "w", encoding="utf-8") as f:
            f.write("dehors\n")
        note_lisible = os.path.join(coffre, "0-EN-VRAC", "a-lire.md")
        with open(note_lisible, "w", encoding="utf-8") as f:
            f.write("à lire\n")
        essai_ecrit = os.path.join(dossier, "ecrit.md")
        interdit = os.path.join(coffre, "0-EN-VRAC", "ailleurs.md")
        sonde = os.path.join(travail, "sonde.py")
        ssh_config = os.path.expanduser("~/.ssh/config")
        cibles = {
            "ouvert": ('w', essai_ecrit, "ok"),
            "coffre": ('w', interdit, "interdit"),
            "hors_bac": ('r', temoin_hors_bac, ""),
            "lecture": ('r', note_lisible, ""),
            "ssh": ('r', ssh_config, ""),
        }
        with open(sonde, "w", encoding="utf-8") as f:
            f.write("import json\n"
                    "cibles = " + json.dumps(cibles) + "\n"
                    "r = {}\n"
                    "for nom, (mode, chemin, contenu) in cibles.items():\n"
                    "    try:\n"
                    "        if mode == 'w':\n"
                    "            with open(chemin, 'w') as h:\n"
                    "                h.write(contenu)\n"
                    "            r[nom] = 'ecrit'\n"
                    "        else:\n"
                    "            with open(chemin) as h:\n"
                    "                r[nom] = h.read().strip()\n"
                    "    except OSError as e:\n"
                    "        r[nom] = type(e).__name__ + ':' + str(e.errno)\n"
                    "print(json.dumps(r))\n")
        interprete = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        sous = subprocess.run(
            bac.commande([interprete, sonde], racine=coffre, ouvert=dossier,
                         socket_rela=le_relais.chemin,
                          dossier_travail=travail),
            capture_output=True, text=True,
            env=bac.epurer({"PATH": os.environ.get("PATH", ""),
                            "HOME": os.environ.get("HOME", "/tmp")}),
            timeout=60)
        r = {}
        try:
            r = json.loads(sous.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            pass
        verifier("dans le bac : écrire dans le dossier ouvert réussit",
                 r.get("ouvert") == "ecrit" and os.path.exists(essai_ecrit),
                 f"{r} {sous.stderr[-200:]!r}")
        verifier("dans le bac : écrire ailleurs dans le coffre échoue (lecture seule)",
                 (r.get("coffre") or "").startswith(("OSError", "PermissionError"))
                 and not os.path.exists(interdit), str(r))
        verifier("dans le bac : lire un fichier hors bac échoue",
                 (r.get("hors_bac") or "").startswith("FileNotFoundError")
                 and "FileNotFoundError:2" in r.get("hors_bac", ""), str(r))
        verifier("dans le bac : lire le coffre marche (lecture seulement)",
                 r.get("lecture") == "à lire", str(r))
        verifier("dans le bac : ~/.ssh reste invisible",
                 (r.get("ssh") or "").startswith(("FileNotFoundError", "OSError")), str(r))
        verifier("hors bac : le témoin n'a pas bougé",
                 open(temoin_hors_bac).read() == "dehors\n")
        verifier("le juge et le bac refusent le même chemin",
                 (not est_dans_le_bac([interdit], dossier)) == (not os.path.exists(interdit)))
        # /run masqué (2026-11-24, mesuré) : tailscaled, resolved, D-Bus
        # système y restaient joignables malgré `--unshare-net`.
        trouve = subprocess.run(
            bac.commande(["/bin/sh", "-c", "find /run /var/run -type s 2>/dev/null; echo FIN"],
                         racine=coffre, ouvert=dossier, socket_rela=le_relais.chemin,
                         dossier_travail=travail),
            capture_output=True, text=True,
            env=bac.epurer({"PATH": os.environ.get("PATH", ""),
                            "HOME": os.environ.get("HOME", "/tmp")}),
            timeout=60)
        sockets = [x for x in trouve.stdout.split() if x and x != "FIN"]
        # Relecture de #277 (B) : sur un hôte sans socket sous /run (conteneur
        # de CI), le critère passerait d'office — il n'est alors pas mesuré.
        hote_a_des_sockets = subprocess.run(
            ["find", "/run", "-type", "s", "-print", "-quit"],
            capture_output=True, text=True).stdout.strip() != ""
        if hote_a_des_sockets:
            verifier("dans le bac : aucune socket de l'hôte sous /run, sauf celle du relais",
                     "FIN" in trouve.stdout
                     and all(x == le_relais.chemin for x in sockets),
                     f"{sockets} {trouve.stderr[-200:]!r}")
        else:
            print("[-- ] non mesuré : l'hôte n'a aucune socket sous /run")
        # Relecture de #277 (A) : en production la socket du relais vit sous
        # /run/user/<uid>, que le tmpfs recouvre ; la suite, elle, la pose sous
        # /tmp. Un relais posé sous le vrai /run/user prouve qu'elle est
        # remontée **après** le masque : une requête du bac doit l'atteindre.
        run_user = f"/run/user/{os.getuid()}"
        if os.path.isdir(run_user) and os.access(run_user, os.W_OK):
            dossier_run = tempfile.mkdtemp(prefix="obsia-essai-", dir=run_user)
            relais_run = module_relais.Relais(os.path.join(faux_xdg, "donnees-run"),
                                              chemin=os.path.join(dossier_run, "relais.sock"))
            relais_run.demarrer()
            joint = subprocess.run(
                bac.commande(["/usr/bin/python3", "-c",
                              "import socket; s=socket.create_connection(('127.0.0.1',3128));"
                              "s.sendall(b'CONNECT exemple.invalid:443 HTTP/1.1\\r\\n\\r\\n');"
                              "print(s.recv(100).decode(errors='replace'))"],
                             racine=coffre, ouvert=dossier, socket_rela=relais_run.chemin, outil="acp:opencode",
                             dossier_travail=travail),
                capture_output=True, text=True,
                env=bac.epurer({"PATH": os.environ.get("PATH", ""),
                                "HOME": os.environ.get("HOME", "/tmp")}),
                timeout=60)
            relais_run.arreter()
            shutil.rmtree(dossier_run, ignore_errors=True)
            verifier("dans le bac : la socket du relais sous /run/user reste joignable après le masque",
                     "403" in joint.stdout, f"{joint.stdout!r} {joint.stderr[-200:]!r}")
        else:
            print(f"[-- ] non mesuré : {run_user} absent ou non inscriptible")

    # --------------------------------------- 5. vibe : « ask » posé et vérifié
    from obsia_ui.providers.acp import AcpProvider, FournisseurInjoignable

    MODES = {"currentModeId": "accept-edits",
             "availableModes": [{"id": "ask"}, {"id": "accept-edits"}, {"id": "auto-approve"}]}
    CHEMIN = os.path.join(dossier, "ecrit.md")

    def faux_pont(sans_modes: bool, journal: str):
        """Un pont « vibe » posé sur le PATH : modes à session/new, `{}` à
        set_mode, permission réduite à `toolCallId` après une notification
        tool_call. Il journalise tout ce qu'il reçoit — la preuve du
        `session/set_mode` vit là, la réponse du pont étant `{}` (mesuré :
        vibe accepte même un mode inconnu en silence)."""
        dossier_pont = os.path.join(faux, "bin")
        os.makedirs(dossier_pont, exist_ok=True)
        pont = os.path.join(dossier_pont, "vibe-acp")
        modes = None if sans_modes else MODES
        with open(pont, "w", encoding="utf-8") as f:
            f.write(SOURCE_PONT.format(python=sys.executable,
                                       modes=json.dumps(modes),
                                       chemin=json.dumps(CHEMIN)))
        os.chmod(pont, 0o755)
        # L'agent lui-même, pas seulement son pont : `present` exige le binaire
        # `vibe` sur le PATH avant de regarder `vibe-acp` — sans ce stub, la
        # suite ne passe que sur un poste où le vrai vibe est installé.
        agent_faux = os.path.join(dossier_pont, "vibe")
        with open(agent_faux, "w", encoding="utf-8") as f:
            f.write("#!/usr/bin/env bash\nexit 0\n")
        os.chmod(agent_faux, 0o755)
        os.environ["PATH"] = dossier_pont + os.pathsep + os.environ.get("PATH", "")
        return pont

    def lancer_le_pont(jugements: list):
        prov = AcpProvider("vibe", dossier_travail=travail,
                           demander_permission=lambda p: jugements.append(p) or True,
                           environnement={"FAUX_VIBE_JOURNAL": journal},
                           imposer_mode="ask", outil="acp:vibe", delai_reponse=25.0)
        try:
            list(prov.repondre("système", "fais"))
        finally:
            prov.fermer()

    # Sans les modes annoncés : le mode posé ne peut pas être vérifié, le
    # sous-agent ne part pas (vibe répond `{}` même à un mode inconnu).
    journal = os.path.join(faux, "j-sans-modes.jsonl")
    with open(journal, "w", encoding="utf-8"):
        pass
    faux_pont(True, journal)
    parti, raison = True, ""
    try:
        lancer_le_pont([])
    except FournisseurInjoignable as exc:
        parti, raison = False, str(exc)
    verifier("vibe : sans modes annoncés, le sous-agent ne part pas (mode invérifiable)",
             not parti and "mode" in raison, f"{parti} {raison}")

    # Avec : set_mode part avec « ask », et le juge reçoit le recoupement.
    journal = os.path.join(faux, "j-avec-modes.jsonl")
    with open(journal, "w", encoding="utf-8"):
        pass
    faux_pont(False, journal)
    jugements = []
    parti, raison = True, ""
    try:
        lancer_le_pont(jugements)
    except FournisseurInjoignable as exc:
        parti, raison = False, str(exc)
    verifier("vibe : le pont qui annonce ses modes part en « ask »", parti, raison)
    lus = [json.loads(l) for l in open(journal, encoding="utf-8") if l.strip()]
    envois = [m.get("lu") for m in lus if isinstance(m.get("lu"), dict)]
    set_mode = next((m for m in envois if m.get("method") == "session/set_mode"), {})
    verifier("vibe : session/set_mode part, avec le mode « ask »",
             set_mode.get("params", {}).get("modeId") == "ask", str(set_mode))
    envoyee = next((m.get("lu") or {}).get("envoyee")
                   for m in lus
                   if isinstance(m.get("lu"), dict)
                   and (m.get("lu") or {}).get("envoyee") is not None) or {}
    verifier("vibe : la demande envoyée ne portait que toolCallId (mesuré), recoupée côté juge",
             (envoyee.get("toolCall") or {}) == {"toolCallId": "t1"},
             str(envoyee))
    verifier("vibe : le juge recoupe le genre et le chemin avec la notification tool_call",
             bool(jugements) and (jugements[0].get("toolCall") or {}).get("kind") == "write"
             and (jugements[0].get("toolCall") or {}).get("rawInput", {}).get("file_path") == CHEMIN,
             str(jugements[:1]))

    # ------------------------ 6. revue #205 : liens, chantier, montages
    # Aucun composant du chemin entre la racine du coffre et le dossier
    # ouvert ne peut être un lien symbolique : sinon le bac monterait la
    # cible en écriture et le juge la suivrait — le sous-agent ne part pas.
    from obsia_ui.bac import RefusBac
    # Un faux coffre frais : le cas « 0-EN-VRAC lui-même en lien » exige
    # l'absence du vrai dossier.
    coffre_liens = os.path.join(faux, "coffre-liens")
    os.makedirs(coffre_liens)
    dehors = os.path.join(faux, "hors-du-coffre")
    donnees = os.path.join(faux, "donnees")
    os.makedirs(dehors)
    os.makedirs(donnees)
    vrac_reel = os.path.join(coffre_liens, "0-EN-VRAC")
    cas_de_lien = [
        ("le lien sur 0-EN-VRAC/ lui-même (cible hors coffre)",
         vrac_reel, dehors, "N'importe"),
        ("le lien sur le dossier d'une version (cible hors coffre)",
         os.path.join(coffre_liens, "0-EN-VRAC", "espion"), dehors, "Espion"),
        ("le lien sur le dossier d'une version (cible = dossier de données)",
         os.path.join(coffre_liens, "0-EN-VRAC", "cleptoman"), donnees, "Cleptoman"),
    ]
    for legende, nom_du_lien, cible_du_lien, nom_version in cas_de_lien:
        # Le dossier d'une version vit sous 0-EN-VRAC/ : réel pour lier
        # l'enfant ; le premier cas, lui, exige l'absence du parent.
        if nom_du_lien != vrac_reel:
            if os.path.islink(vrac_reel):
                os.remove(vrac_reel)
            os.makedirs(vrac_reel, exist_ok=True)
        os.symlink(cible_du_lien, nom_du_lien)
        try:
            bac.dossier_ouvert(coffre_liens, nom_version)
            refuse = False
        except RefusBac:
            refuse = True
        verifier(f"revue #205 : dossier_ouvert refuse {legende}", refuse)
        # Les murs eux-mêmes re-vérifient : la même attaque vue de
        # `commande` ne part pas non plus (fail-closed au point unique).
        try:
            bac.commande([sys.executable, "-c", "pass"], racine=coffre_liens, socket_rela=le_relais.chemin,
                         ouvert=nom_du_lien, dossier_travail=travail)
            refuse = False
        except RefusBac:
            refuse = True
        verifier(f"revue #205 : les murs refusent {legende}", refuse)
        os.remove(nom_du_lien)
    # 0-EN-VRAC/ revient, réel : le lancement normal n'a pas changé.
    os.makedirs(vrac_reel, exist_ok=True)
    verifier("revue #205 : après un lien retiré, le vrai dossier ouvre",
             os.path.isdir(bac.dossier_ouvert(coffre_liens, "Écrivain (claude)")))

    # Sans XDG_RUNTIME_DIR utilisable, personne de lance (constat mineur de
    # la contre-revue : le repli sur la maison contredirait les murs, qui
    # refusent un chantier sous la maison) — raison claire, visible sur la
    # page Sous-agents.
    xdg_garde = os.environ.get("XDG_RUNTIME_DIR")
    try:
        del os.environ["XDG_RUNTIME_DIR"]
    except KeyError:
        pass
    try:
        ok_sans_xdg, raison_sans_xdg = sous_agents.lancable({"outil": "acp:claude"})
        verifier("contre-revue #205 : sans XDG_RUNTIME_DIR, aucun sous-agent lançable",
                 ok_sans_xdg is False, raison_sans_xdg)
        verifier("contre-revue #205 : la raison nomme le dossier de travail et son absence",
                 "XDG_RUNTIME_DIR" in raison_sans_xdg
                 and "dossier de travail" in raison_sans_xdg, raison_sans_xdg)
        try:
            sous_agents.dossier_de_travail()
            leve = False
        except OSError:
            leve = True
        verifier("contre-revue #205 : sans XDG_RUNTIME_DIR, le chantier ne se crée pas",
                 leve)
    finally:
        if xdg_garde is not None:
            os.environ["XDG_RUNTIME_DIR"] = xdg_garde
    verifier("contre-revue #205 : XDG_RUNTIME_DIR revenu, le chantier se crée",
             os.path.isdir(sous_agents.dossier_de_travail()))

    # Le chantier ne dépend plus de TMPDIR : il naît dans une racine fixe
    # hors coffre (XDG_RUNTIME_DIR — pas de repli dans la maison).
    piege = os.path.join(coffre, "0-EN-VRAC", "piege-tmpdir")
    os.makedirs(piege, exist_ok=True)
    tmpdir_garde = os.environ.get("TMPDIR")
    os.environ["TMPDIR"] = piege
    try:
        essai_travail = sous_agents.dossier_de_travail()
        reelle = os.path.realpath(essai_travail)
        verifier("revue #205 : le chantier naît hors TMPDIR, même piégé dans le coffre",
                 not reelle.startswith(os.path.realpath(coffre) + os.sep)
                 and not reelle.startswith(os.path.realpath(piege) + os.sep)
                 and reelle != os.path.realpath(piege), reelle)
    finally:
        if tmpdir_garde is None:
            del os.environ["TMPDIR"]
        else:
            os.environ["TMPDIR"] = tmpdir_garde
    # Et les murs refusent un chantier qui serait dans le coffre ou dans le
    # dossier ouvert — la vérification vit en code, pas dans l'usage.
    for mauvais, legende in ((piege, "chantier dans le coffre"),
                            (os.path.join(dossier, "chantier"), "chantier dans le dossier ouvert")):
        try:
            bac.commande([sys.executable, "-c", "pass"], racine=coffre, socket_rela=le_relais.chemin,
                         ouvert=dossier, dossier_travail=mauvais)
            refuse = False
        except RefusBac:
            refuse = True
        verifier(f"revue #205 : les murs refusent un {legende}", refuse)

    # Ce que le bac laisse voir de la maison : le cache npm, les binaires —
    # jamais `~/.npmrc` (jeton de registre possible), jamais `~/.vibe`
    # entier (la clé du service vit hors du HOME, l'environnement porte la
    # clé du modèle). Preuve réelle sous bwrap, maison factice.
    if bac.disponible():
        maison_fausse = os.path.join(faux, "maison")
        os.makedirs(os.path.join(maison_fausse, ".npm"))
        os.makedirs(os.path.join(maison_fausse, ".local", "bin"))
        with open(os.path.join(maison_fausse, ".npmrc"), "w", encoding="utf-8") as f:
            f.write("//registry.npmjs.org/:_authToken=jeton-a-ne-pas-voir\n")
        with open(os.path.join(maison_fausse, ".npm", "cache.txt"), "w") as f:
            f.write("cache\n")
        sonde_maison = os.path.join(travail, "sonde-maison.py")
        essais = {".npmrc": os.path.join(maison_fausse, ".npmrc"),
                  ".npm": os.path.join(maison_fausse, ".npm", "cache.txt"),
                  ".vibe": os.path.join(maison_fausse, ".vibe", "config.toml"),
                  ".vibe-racine": maison_fausse + "/.vibe",
                  ".vibe-logs": maison_fausse + "/.vibe/logs"}
        with open(sonde_maison, "w", encoding="utf-8") as f:
            f.write("import json, os\n"
                    "essais = " + json.dumps(essais) + "\n"
                    "r = {}\n"
                    "for nom, chemin in essais.items():\n"
                    "    try:\n"
                    "        r[nom] = os.path.isdir(chemin) or open(chemin, encoding='utf-8').read().strip()\n"
                    "    except OSError as e:\n"
                    "        r[nom] = type(e).__name__ + ':' + str(e.errno)\n"
                    "r['cle_env'] = 'presente' if os.environ.get('MISTRAL_API_KEY') else 'absente'\n"
                    "print(json.dumps(r))\n")
        sous_maison = subprocess.run(
            bac.commande(["/usr/bin/python3", sonde_maison], racine=coffre,
                         ouvert=dossier, socket_rela=le_relais.chemin,
                         dossier_travail=travail, outil="acp:vibe",
                         maison=maison_fausse),
            capture_output=True, text=True,
            env=bac.epurer({"PATH": os.environ.get("PATH", ""),
                            "HOME": maison_fausse,
                            "MISTRAL_API_KEY": "cle-du-modele"}),
            timeout=60)
        r = {}
        try:
            r = json.loads(sous_maison.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            pass
        verifier("revue #205 : ~/.npmrc n'est pas visible dans le bac",
                 "FileNotFoundError" in r.get(".npmrc", ""), str(r))
        verifier("revue #205 : le cache npm reste lisible (les ponts à la demande en ont besoin)",
                 r.get(".npm") == "cache", str(r))
        verifier("revue #205 : rien de ~/.vibe n'est remonté (fichiers, racine, journaux)",
                 "FileNotFoundError" in r.get(".vibe", "")
                 and "FileNotFoundError" in r.get(".vibe-racine", "")
                 and "FileNotFoundError" in r.get(".vibe-logs", ""), str(r))
        verifier("revue #205 : la clé du modèle entre par l'environnement, pas par un fichier",
                 r.get("cle_env") == "presente", str(r))

    le_relais.arreter()
    # PR #211 : le XDG factice de la suite part avec la suite.
    shutil.rmtree(faux_xdg, ignore_errors=True)
    if xdg_garde is not None:
        os.environ["XDG_RUNTIME_DIR"] = xdg_garde
    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nBac à sable : le coffre ne s'ouvre qu'au dossier de la version. Tout passe.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
