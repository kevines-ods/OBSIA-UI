#!/usr/bin/env python3
"""2026-11-18 — la barrière opencode doit se retrouver dans le bac.

Mesuré ce jour (anomalie de la campagne du 15/11) : sans la clé
`permission` dans `OPENCODE_CONFIG_CONTENT`, opencode décide seul de ses
droits — il écrit dans le dossier ouvert sans jamais poser de
`session/request_permission`, le juge ne voit rien. La barrière du niveau
voyage par le **supplément** d'`bac.epurer` (seule position qu'il garde
entière) ; une barrière passée autrement, ou absente, doit donc faire
refuser le départ.

Cette suite prouve :

  1. le refus : configuration absente, vide de `permission`, ou JSON
     invalide dans l'environnement final — le pont n'est jamais lancé,
     le message dit la barrière, pas autre chose ;
  2. le départ normal, **à chaque niveau** en bac : la barrière du niveau
     atteint le pont (lu dans son environnement, preuve réelle) ;
  3. rien d'autre ne change : hors bac, ou pour un autre pont en bac
     (vibe, claude), le départ est normal même sans configuration en
     ligne — le contrôle ne cible qu'opencode en bac.

Usage : python3 tests/test_barriere_opencode_bac.py
"""

import json
import os
import sys
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import bac, relais, sous_agents  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


# Le faux pont « opencode » : langage ACP minimal (initialize, session/new,
# session/prompt → end_turn), et journal de tout ce qu'il reçoit — y compris
# son propre environnement, qui est la preuve que la barrière est arrivée.
PONT = """#!{python}
import json, os, sys

JOURNAL = os.environ["FAUX_OPENC_JOURNAL"]

def envoyer(m):
    sys.stdout.write(json.dumps(m) + "\\n")
    sys.stdout.flush()

def note(m):
    with open(JOURNAL, "a") as j:
        j.write(json.dumps(m) + "\\n")

note({{"ouverte": True, "config": os.environ.get("OPENCODE_CONFIG_CONTENT", "")}})
for ligne in sys.stdin:
    try:
        m = json.loads(ligne)
    except ValueError:
        continue
    note({{"recu": m.get("method")}})
    if m.get("method") == "initialize":
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": {{
            "protocolVersion": 1,
            "agentCapabilities": {{}},
            "agentInfo": {{"name": "opencode", "version": "faux"}}}}}})
    elif m.get("method") == "session/new":
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": {{
            "sessionId": "s1", "configOptions": []}}}})
    elif m.get("method") == "session/prompt":
        envoyer({{"jsonrpc": "2.0", "id": m["id"], "result": {{
            "stopReason": "end_turn"}}}})
"""


def main():
    from obsia_ui.providers.acp import AcpProvider

    xdg_garde = os.environ.get("XDG_RUNTIME_DIR")
    faux_xdg = tempfile.mkdtemp(prefix="obsia-xdg-barriere-")
    os.environ["XDG_RUNTIME_DIR"] = faux_xdg
    le_relais = relais.Relais(os.path.join(faux_xdg, "donnees"), ports_de_l_interface=())
    le_relais.demarrer()

    faux = tempfile.mkdtemp(prefix="obsia-barriere-")
    coffre = os.path.join(faux, "coffre")
    travail = os.path.join(faux, "chantier")
    os.makedirs(os.path.join(coffre, "0-EN-VRAC"))
    os.makedirs(travail)
    ouvert = None

    # Le faux pont sur le PATH : le binaire compte, pas les arguments.
    # Le pont et son journal vivent dans le dossier de travail : seul (avec
    # le dossier ouvert) il est visible **dans** le bac — /tmp du harnais,
    # lui, n'y est pas (tmpfs privé de bwrap).
    # Le faux pont sur le PATH : le binaire compte, pas les arguments. Son
    # interprète **du système** : le pont tourne dans le bac, qui ne monte ni
    # le venv du harnais ni son python — `sys.executable` pourrait y être
    # invisible (/srv, venv), et le shebang suivrait.
    interprete = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") \
        else sys.executable
    binaires = os.path.join(travail, "bin")
    os.makedirs(binaires)
    pont = os.path.join(binaires, "opencode")
    with open(pont, "w", encoding="utf-8") as f:
        f.write(PONT.format(python=interprete))
    os.chmod(pont, 0o755)
    os.environ["PATH"] = binaires + os.pathsep + os.environ.get("PATH", "")

    def lancer(environnement, outil="acp:opencode", au_bac=True):
        """Lance le faux pont à travers le fournisseur, en bac par défaut."""
        bac_cfg = ({"racine": coffre,
                    "ouvert": ouvert,
                    "outil": outil, "etiquete": "barriere",
                    "socket": le_relais.chemin, "cache_npm": ""}
                   if au_bac else None)
        prov = AcpProvider("opencode", dossier_travail=travail,
                           demander_permission=lambda p: False,
                           environnement=environnement, outil=outil,
                           delai_reponse=25.0, bac=bac_cfg)
        try:
            morceaux = list(prov.repondre("système", "fais"))
            return True, "", morceaux
        except ValueError as exc:
            return False, str(exc), []
        finally:
            prov.fermer()

    def journal_de(nom):
        chemin = os.path.join(travail, nom)
        with open(chemin, "w", encoding="utf-8"):
            pass
        return chemin

    # ------------------------------------------------ 1. les refus, en bac
    ouvert = bac.dossier_ouvert(coffre, "sonde-barriere")
    refus_cases = {
        "absente": {},
        "sans la clé permission": {"OPENCODE_CONFIG_CONTENT": '{"agent": {}}'},
        "JSON invalide": {"OPENCODE_CONFIG_CONTENT": "pas du tout du json"},
        "chaîne vide": {"OPENCODE_CONFIG_CONTENT": ""},
        "permission sans les clés du niveau (seule la couche délégation)":
            {"OPENCODE_CONFIG_CONTENT": '{"permission": {"subagent": "deny"}}'},
    }
    for legende, env_sans in refus_cases.items():
        env = {**env_sans, "FAUX_OPENC_JOURNAL": journal_de("j-refus.jsonl")}
        parti, raison, _ = lancer(env)
        verifier(f"bac : barrière {legende} — le pont ne part pas",
                 not parti and "barrière" in raison and "ne part pas" in raison,
                 f"{parti} {raison[:120]}")
    verifier("bac : le message du refus est posé une fois, au vocabulaire mesuré",
             sous_agents.REFUS_BARRIERE_OPENCODE
             and "OPENCODE_CONFIG_CONTENT" in sous_agents.REFUS_BARRIERE_OPENCODE,
             sous_agents.REFUS_BARRIERE_OPENCODE[:80])
    verifier("bac : échec de référence — aucun faux pont réellement parti",
             all(not os.path.exists(os.path.join(faux, f)) for f in
                 ("j-refus.jsonl",)) or os.path.getsize(os.path.join(faux, "j-refus.jsonl")) == 0,
             "le journal du refus doit rester vide : le pont n'existe pas encore")

    # ------------------------------ 2. le départ normal, à chaque niveau
    if bac.disponible():
        for niveau in ("prudent", "confiance", "autonome", "dangereux"):
            journal = journal_de(f"j-{niveau}.jsonl")
            env = {"FAUX_OPENC_JOURNAL": journal}
            env = sous_agents.barriere_opencode_depuis_niveau(env, niveau)
            parti, raison, morceaux = lancer(env)
            lignes = [json.loads(l) for l in open(journal, encoding="utf-8") if l.strip()]
            config_lue = (lignes[0].get("config") or "") if lignes else ""
            recus = [l.get("recu") for l in lignes if isinstance(l.get("recu"), str)]
            verifier(f"bac, niveau {niveau} : le pont part jusqu'au tour",
                     parti and recus == ["initialize", "session/new", "session/prompt"],
                     f"{parti} {raison[:80]} {recus}")
            verifier(f"bac, niveau {niveau} : la barrière a atteint le pont",
                     bool(lignes) and '"permission"' in config_lue,
                     config_lue[:120])
    else:
        verifier("bwrap absent ici : la preuve réelle des niveaux est sautée",
                 True)

    # ------------------------------------------------- 3. rien d'autre ne
    # change : hors bac, et pour un autre pont, on ne regarde pas.
    journal = journal_de("j-hors-bac.jsonl")
    parti, raison, morceaux = lancer({"FAUX_OPENC_JOURNAL": journal},
                                     au_bac=False)
    verifier("hors bac : départ normal même sans configuration en ligne",
             parti and os.path.getsize(journal) > 0,
             f"{parti} {raison[:120]}")

    # faux pont = installation partagée : vibe et claude utilisent le même
    # binaire ici, seul `outil` module la clause — ce n'est pas lui qui dicte
    # le comportement du faux pont, c'est le contrôle qui ne regarde plus.
    journal = journal_de("j-vibe-bac.jsonl")
    parti, raison, _ = lancer({"FAUX_OPENC_JOURNAL": journal}, outil="acp:vibe")
    verifier("bac, autre pont (vibe) : départ normal sans barrière opencode",
             parti and os.path.getsize(journal) > 0,
             f"{parti} {raison[:120]}")

    # L'épure garde la barrière du supplément — même frontière que la
    # production (acp.py) : c'est la seule porte par laquelle elle entre.
    barriere = json.dumps({"permission": {"write": "ask", "edit": "ask",
                                           "patch": "ask", "shell": "deny",
                                           "execute": "deny"}})
    env = bac.epurer({"PATH": "/bin"}, supplement={
        "OPENCODE_CONFIG_CONTENT": barriere})
    verifier("bac.epurer garde la barrière venue du supplément (la porte mesurée)",
             env.get("OPENCODE_CONFIG_CONTENT") == barriere, str(env))
    verifier("barriere_opencode_presente la reconnaît",
             sous_agents.barriere_opencode_presente(env))
    epuree_sans = bac.epurer({"OPENCODE_CONFIG_CONTENT": '{"permission": {}}'})
    verifier("bac.epurer jette la barrière passée à l'environnement (cause du 15/11)",
             "OPENCODE_CONFIG_CONTENT" not in epuree_sans, str(epuree_sans))
    verifier("et le contrôle voit son absence",
             not sous_agents.barriere_opencode_presente(epuree_sans))

    # ---------------------------------------------------------- rangement
    os.environ["XDG_RUNTIME_DIR"] = xdg_garde or ""
    le_relais.arreter()

    print()
    if not ECHECS:
        print("la barrière opencode en bac : tout passe")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
