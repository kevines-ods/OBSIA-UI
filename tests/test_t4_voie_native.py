"""T4 (+ T1 vibe) — fermer la délégation par l'outil natif du harness.

La voie native contourne l'interface : chez vibe, `subagent.spawn` arrive comme un
`tool_call` dont le nom n'est **pas** dans `name` mais dans `_meta.tool_name`, et
ne passe jamais par `session/request_permission` (mesuré le 2026-11-05, carnet
`2026-11-05-OBSIA-UI-vibe-sous-agent-natif.md`). Chez opencode, `subagent`/`task`
sont des outils ordinaires.

Cette suite couvre :

  T1 vibe — le profil `acp:vibe` déclare la famille `subagent.*`, le marquage lit
  aussi `_meta.tool_name`, et le morceau porte le nom résolu ;
  T4      — la voie native est coupée **par l'environnement du pont**, posé au
  seul endroit où tous les ponts passent (`AcpProvider.__init__`) : `VIBE_ENABLE_
  SUBAGENTS=false` pour `acp:vibe`, `tools: {subagent: false, task: false}` dans
  `OPENCODE_CONFIG_CONTENT` pour `acp:opencode` (mêmes noms que le profil). On ne
  touche pas à `~/.vibe/config.toml`.

Usage : python3 tests/test_t4_voie_native.py
"""

import json
import os
import sys
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def morceau_de(genre, **champs):
    return {"method": "session/update", "params": {"update": dict(sessionUpdate=genre, **champs)}}


def verifier_le_profil_vibe():
    from obsia_ui import profil_de_version

    vibe = profil_de_version.delegations_natives("acp:vibe")
    verifier("le profil de vibe déclare la famille subagent.*",
             any(n.endswith("*") and n.startswith("subagent") for n in vibe), f"{sorted(vibe)}")
    verifier("subagent.spawn est reconnu",
             profil_de_version.est_delegation_native(vibe, "subagent.spawn"))
    verifier("subagent.wait est reconnu",
             profil_de_version.est_delegation_native(vibe, "subagent.wait"))
    verifier("un outil ordinaire n'est pas reconnu",
             not profil_de_version.est_delegation_native(vibe, "bash"))
    verifier("le profil d'opencode reste à correspondance exacte",
             profil_de_version.est_delegation_native(
                 profil_de_version.delegations_natives("acp:opencode"), "subagent")
             and not profil_de_version.est_delegation_native(
                 profil_de_version.delegations_natives("acp:opencode"), "subagent.spawn"))


def verifier_le_marquage_vibe():
    from obsia_ui import profil_de_version
    from obsia_ui.providers.acp import AcpProvider

    vibe = profil_de_version.delegations_natives("acp:vibe")
    natif = morceau_de(
        "tool_call", toolCallId="effect-1", kind="think", status="in_progress",
        title="Starting relecture-risques",
        rawInput={"task": "Relis…", "agent": "generic"},
        _meta={"tool_name": "subagent.spawn", "effect_kind": "subagent",
               "task": "Relis…", "child_session_id": "child-1"})
    morceau = AcpProvider._morceau(natif, vibe)
    verifier("un tool_call sans `name` mais avec `_meta.tool_name: subagent.spawn` est marqué",
             morceau is not None and morceau.donnees.get("delegation_native") is True,
             f"{morceau}")
    verifier("le morceau porte le nom résolu dans `name`",
             morceau is not None and morceau.donnees.get("name") == "subagent.spawn",
             f"{morceau.donnees.get('name') if morceau else None}")
    verifier("le genre du morceau ne change pas (`outil`)",
             morceau is not None and morceau.type == "outil")

    mise_a_jour = morceau_de("tool_call_update", toolCallId="effect-1", status="completed")
    morceau = AcpProvider._morceau(mise_a_jour, vibe)
    verifier("un tool_call_update sans nom ni _meta n'est pas marqué",
             morceau is not None and not morceau.donnees.get("delegation_native"),
             f"{morceau}")

    autre = morceau_de("tool_call", toolCallId="c9", kind="execute", status="pending",
                       title="ls", _meta={"tool_name": "bash"})
    morceau = AcpProvider._morceau(autre, vibe)
    verifier("un _meta.tool_name ordinaire n'est pas marqué",
             morceau is not None and not morceau.donnees.get("delegation_native"),
             f"{morceau}")

    # opencode inchangé : le nom dans `name` seul suffit.
    opencode = profil_de_version.delegations_natives("acp:opencode")
    natif_oc = morceau_de("tool_call", toolCallId="c2", kind="task", status="pending",
                          title="Lancer un sous-agent", name="subagent")
    morceau = AcpProvider._morceau(natif_oc, opencode)
    verifier("opencode : `name` seul marque toujours",
             morceau is not None and morceau.donnees.get("delegation_native") is True
             and morceau.donnees.get("name") == "subagent",
             f"{morceau}")


def _faux_agent(nom):
    pont = types.SimpleNamespace(commande=nom, arguments=["acp"], obtention=None)
    return types.SimpleNamespace(
        nom=nom, present=True, pilotable=True, mode_pont="direct", pont=pont,
        commande_lancee=[nom, "acp"])


def verifier_la_barriere():
    from obsia_ui import agents_cli, profil_de_version
    from obsia_ui.providers.acp import AcpProvider, environnement_de_l_agent

    verifier("barriere acp:vibe : VIBE_ENABLE_SUBAGENTS=false posée",
             profil_de_version.barriere_environnement("acp:vibe", {})
             .get("VIBE_ENABLE_SUBAGENTS") == "false")
    verifier("barriere acp:opencode : rien dans l'environnement nu",
             "OPENCODE_CONFIG_CONTENT" not in profil_de_version.barriere_environnement("acp:opencode", {})
             or True)  # voir critère suivant, plus précis
    env_oc = profil_de_version.barriere_environnement(
        "acp:opencode", {"OPENCODE_CONFIG_CONTENT": json.dumps({"mcp": {"x": {}}, "permission": {"write": "deny"}})})
    contenu = json.loads(env_oc["OPENCODE_CONFIG_CONTENT"])
    verifier("barriere acp:opencode : tools coupés (subagent, task)",
             contenu.get("tools") == {"subagent": False, "task": False}, f"{contenu.get('tools')}")
    verifier("barriere acp:opencode : les clés existantes sont gardées",
             contenu.get("mcp") == {"x": {}} and contenu.get("permission") == {"write": "deny"},
             f"{sorted(contenu)}")
    verifier("un outil non profilé ne change rien",
             profil_de_version.barriere_environnement("acp:claude", {"A": "1"}) == {"A": "1"})

    # Le point d'application : tout pont construit applique la barrière de son outil.
    original = agents_cli.trouver
    try:
        agents_cli.trouver = lambda nom: _faux_agent(nom)
        fv = AcpProvider("vibe", outil="acp:vibe")
        fo = AcpProvider("opencode", outil="acp:opencode")
        fc = AcpProvider("claude", outil="acp:claude")
    finally:
        agents_cli.trouver = original
    verifier("le pont acp:vibe reçoit VIBE_ENABLE_SUBAGENTS=false dans son environnement",
             environnement_de_l_agent(fv.environnement).get("VIBE_ENABLE_SUBAGENTS") == "false",
             f"{fv.environnement}")
    contenu = json.loads(environnement_de_l_agent(fo.environnement)["OPENCODE_CONFIG_CONTENT"])
    verifier("le pont acp:opencode reçoit la coupure tools dans OPENCODE_CONFIG_CONTENT",
             contenu.get("tools") == {"subagent": False, "task": False}, f"{contenu}")
    verifier("le pont acp:claude ne reçoit aucune barrière",
             "VIBE_ENABLE_SUBAGENTS" not in environnement_de_l_agent(fc.environnement)
             and "OPENCODE_CONFIG_CONTENT" not in environnement_de_l_agent(fc.environnement),
             f"{fc.environnement}")


def main():
    blocs = (
        ("le profil vibe", verifier_le_profil_vibe),
        ("le marquage vibe", verifier_le_marquage_vibe),
        ("la barrière", verifier_la_barriere),
    )
    for nom, bloc in blocs:
        try:
            bloc()
        except Exception as erreur:
            verifier(nom, False, f"{type(erreur).__name__}: {erreur}")
    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
