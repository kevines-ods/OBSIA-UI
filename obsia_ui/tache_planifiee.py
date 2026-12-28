"""Une tâche planifiée : ce qui, d'ordinaire, demande une carte y est refusé et noté.

Personne n'est devant l'écran (P6, US-130, US-131). Le planificateur lance ce module
au lieu de lancer l'agent :

    python3 -m obsia_ui.tache_planifiee …/obsia-<tâche>.instruction.txt

Il fait partir `claude` dans le mode `dontAsk`, où rien ne passe sans accord explicite,
avec un crochet (`PreToolUse`) qui rappelle ce module avant chaque action. Le crochet
suit les règles d'Autonome : ce qui s'y accorde passe, ce qui s'y demande est refusé, et
la tâche continue. Un crochet qui échoue bloque l'action (code 2) ; s'il ne répond pas du
tout, c'est `dontAsk` qui la refuse, sauf les lectures que ce mode permet seul.
Les refus sont écrits à la suite du rapport de l'agent, par ce module et non par le modèle.

Une exception s'autorise d'avance dans `exceptions-taches.json`, au dossier de données de
l'interface, jamais dans le coffre : un agent qui y écrit ne s'autorise rien lui-même.

    {"exceptions": {"<tâche>": [{"types": ["hors_zone"], "commande": "mv EN-VRAC/* DOCUMENTS/*"}]}}

`commande` se compare mot à mot ; `*` couvre une partie d'un mot, jamais plusieurs mots.
`types` nomme tout ce que la commande fait d'important (`EXCEPTIONNELS`) : une action d'un
autre type la fait refuser. Une seule exception mal écrite, et aucune de la tâche ne vaut.

Limites, comme en conversation : une action importante cachée dans un script ne se voit pas,
ni des données glissées dans l'adresse d'une lecture (`curl 'https://…?x=1'`).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import asdict, dataclass

from . import actions_importantes, masquage, niveaux, permissions, vault

FICHIER = "exceptions-taches.json"
#: Où une tâche se déclare (contrat, §12) : le registre du produit, puis le privé.
REGISTRES = ("OBSIA/IA/tâches", "PROJETS/tâches-planifiées")
#: Ce qu'une exception peut autoriser. Jamais un secret, ni ce qui ne se lit pas.
EXCEPTIONNELS = (actions_importantes.SUPPRESSION, actions_importantes.PUSH_FORCE, actions_importantes.PUBLICATION,
                 actions_importantes.AUTRE_MACHINE, actions_importantes.HORS_ZONE, actions_importantes.ENVOI)

_COMMANDES = ("Bash", "Monitor")
_LECTURES = ("Read", "Glob", "Grep", "LS", "NotebookRead", "WebFetch", "WebSearch")
_ECRITURES = ("Write", "Edit", "MultiEdit", "NotebookEdit")
#: Ce qui n'agit que dans la session de l'agent. Tout autre outil est refusé.
_INTERNES = ("TodoWrite", "TaskCreate", "TaskGet", "TaskList", "TaskUpdate", "TaskOutput", "TaskStop",
             "BashOutput", "KillShell", "Skill", "ToolSearch", "CronList")
#: Ce qui enchaîne, redirige ou développe : une commande qui en porte n'a pas d'exception.
_COMPOSEE = re.compile(r"[;&|<>`$(){}\\\n\r]")
_DEVELOPPE = re.compile(r"[*?\[]")
#: En caractères, ce que le compte rendu cite d'une action.
_CITE = 300

_REGLE = """

---
Tu es dans une tâche planifiée : personne ne peut répondre. Une action importante (supprimer
hors de ton dossier de travail, forcer un push, fusionner ou publier, agir sur une autre machine
ou un service, écrire hors de tes zones, envoyer des données, lire un secret) y est refusée. N'essaie pas de la
contourner : passe à la suite, et dis dans ton rapport ce qui n'a pas pu être fait.
"""


class DepartImpossible(Exception):
    """La tâche ne part pas ; le message dit pourquoi."""


class ExceptionMalEcrite(Exception):
    """Une exception de la tâche ne se lit pas : aucune ne vaut."""


@dataclass
class Contexte:
    """Figé au départ et passé au crochet sur sa ligne : l'agent ne le change pas en route."""
    tache: str
    agent: str
    coffre: str
    worktrees: str
    donnees: str
    journal: str = ""
    exceptions: tuple = ()


# --- Les exceptions -------------------------------------------------------------------


def _mots(texte: str) -> list[str] | None:
    """Les mots d'une commande simple ; `None` si elle est composée ou mal fermée."""
    if _COMPOSEE.search(texte):
        return None
    try:
        return shlex.split(texte)
    except ValueError:
        return None


def lire_exceptions(donnees: str, tache: str) -> list[dict]:
    """Les exceptions de cette tâche ; aucune si le fichier n'existe pas."""
    try:
        with open(os.path.join(donnees, FICHIER), encoding="utf-8") as f:
            contenu = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise ExceptionMalEcrite(f"{FICHIER} ne se lit pas ({type(exc).__name__})") from exc
    toutes = contenu.get("exceptions") if isinstance(contenu, dict) else None
    if not isinstance(toutes, dict):
        raise ExceptionMalEcrite(f"{FICHIER} n'a pas la forme attendue")
    siennes = toutes.get(tache, [])
    if not isinstance(siennes, list):
        raise ExceptionMalEcrite("une liste est attendue")
    for rang, une in enumerate(siennes, 1):
        if not isinstance(une, dict) or set(une) != {"types", "commande"}:
            raise ExceptionMalEcrite(f"la n° {rang} doit porter « types » et « commande », rien d'autre")
        types, commande = une["types"], une["commande"]
        if not isinstance(types, list) or not types or any(t not in EXCEPTIONNELS for t in types):
            raise ExceptionMalEcrite(f"la n° {rang} doit nommer ses types parmi {', '.join(EXCEPTIONNELS)}")
        mots = _mots(commande) if isinstance(commande, str) else None
        if not mots or "*" in mots[0]:
            raise ExceptionMalEcrite(f"la commande de la n° {rang} doit être une commande simple, son premier mot sans étoile")
    return siennes


def _mot_couvert(modele: str, mot: str, coffre: str) -> bool:
    if "*" not in modele:
        return mot == modele
    if ".." in mot.split("/") or (mot.startswith("-") and not modele.startswith("-")):
        return False
    # L'exception vise un nom : un lien posé là enverrait l'action ailleurs.
    vise = os.path.normpath(os.path.join(coffre, mot))
    if os.path.realpath(vise) != vise:
        return False
    return re.fullmatch(".+".join(re.escape(p) for p in modele.split("*")), mot) is not None


def exception_valable(commande: str, types, exceptions, coffre: str) -> bool:
    """Une exception de la tâche couvre-t-elle cette commande, et tout ce qu'elle fait ?"""
    mots = None if _DEVELOPPE.search(commande) else _mots(commande)
    if not mots or not types:
        return False
    for une in exceptions:
        modele = _mots(une["commande"]) or []
        if (len(modele) == len(mots) and set(types) <= set(une["types"])
                and all(_mot_couvert(m, mot, coffre) for m, mot in zip(modele, mots))):
            return True
    return False


# --- Le jugement ----------------------------------------------------------------------


def _agents(coffre: str) -> tuple[list[str] | None, dict[str, bool]]:
    try:
        agents = vault.lister_agents(coffre)
    except Exception:  # noqa: BLE001 — aucun nom : aucun worktree ne s'ouvre
        return None, {}
    return [a.nom for a in agents], {a.nom: a.read_only for a in agents}


def _juger_commande(commande: str, dossier: str, c: Contexte, noms, lecture_seule: bool) -> tuple[bool, str]:
    if not commande.strip():
        return False, "la commande est vide"
    if lecture_seule:
        return False, f"l'agent « {c.agent} » est en lecture seule : ses commandes demandent un accord"
    # Une tâche entretient le coffre et le dépôt du produit : ses worktrees sont ceux de ce dépôt.
    jugement = actions_importantes.examiner(
        commande, dossier=dossier,
        zones=permissions.zones_autorisees(c.coffre, c.agent, c.worktrees, noms, "obsia"),
        worktrees=permissions.worktrees_de(c.coffre, c.agent, c.worktrees, noms, "obsia"))
    types = list(jugement.types)
    raison = jugement.importante[1].replace("elle ", "la commande ", 1) if jugement.importante else ""
    if jugement.machines:
        types.append(actions_importantes.AUTRE_MACHINE)
        raison = raison or "la commande consulte une autre machine : " + ", ".join(jugement.machines.values())
    if jugement.importante is None and not jugement.machines:
        return True, ""
    # Les chemins d'une exception partent de la racine du coffre : ailleurs, ils en nommeraient d'autres.
    coffre = os.path.realpath(c.coffre)
    if os.path.realpath(dossier) == coffre and exception_valable(commande, types, c.exceptions, coffre):
        return True, "autorisée d'avance pour cette tâche"
    return False, raison


def _juger_fichier(outil: str, entree: dict, dossier: str, c: Contexte, noms, lecture_seule: bool) -> tuple[bool, str]:
    lit = outil in _LECTURES
    chemin = next((entree[k] for k in ("file_path", "notebook_path", "path") if entree.get(k)), "")
    if not isinstance(chemin, str):
        return False, "le fichier visé ne se lit pas"
    if lit and not chemin:
        if outil in ("WebFetch", "WebSearch"):
            return True, ""
        chemin = dossier
    chemins = [os.path.join(dossier, os.path.expanduser(chemin))] if chemin else []
    categorie, raison = permissions.classer(
        c.coffre, c.agent, lecture_seule, c.worktrees, chemins, "read" if lit else "edit",
        ecrit=not lit, noms_agents=noms, interdits=[c.donnees], projet="obsia")
    verdict = niveaux.decider("autonome", categorie, lecture_seule=lecture_seule)
    return verdict == niveaux.ACCORDER, raison or "cette action demande un accord"


def juger(demande, contexte) -> tuple[bool, str]:
    """`(accordée, raison)`. Ce qui ne se juge pas est refusé."""
    try:
        outil, entree = demande["tool_name"], demande.get("tool_input") or {}
        dossier = str(demande.get("cwd") or contexte.coffre)
        if outil in _INTERNES:
            return True, ""
        if outil not in _COMMANDES + _LECTURES + _ECRITURES:
            return False, f"l'outil « {outil} » n'est pas permis dans une tâche planifiée"
        noms, lectures = _agents(contexte.coffre)
        if noms is None and outil not in _LECTURES:
            return False, "les fiches des agents ne se lisent pas : ses droits ne peuvent pas être établis"
        lecture_seule = lectures.get(contexte.agent, True)
        if outil in _COMMANDES:
            return _juger_commande(str(entree.get("command") or ""), dossier, contexte, noms, lecture_seule)
        return _juger_fichier(outil, entree, dossier, contexte, noms, lecture_seule)
    except Exception as exc:  # noqa: BLE001 — jamais un accord faute d'avoir su juger
        return False, f"la demande n'a pas pu être jugée ({type(exc).__name__})"


def _noter(journal: str, note: dict) -> None:
    """Une note perdue ne change pas le refus : Claude le rend aussi, sans sa raison."""
    with contextlib.suppress(Exception), open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps(note, ensure_ascii=False) + "\n")


def crochet(texte_du_contexte: str) -> int:
    """Appelé par `claude` avant chaque action : la demande sur l'entrée, le verdict en sortie."""
    contexte = None
    try:
        contexte = Contexte(**json.loads(texte_du_contexte))
        demande = json.load(sys.stdin)
        accordee, raison = juger(demande, contexte)
    except Exception as exc:  # noqa: BLE001 — le code 2 bloque l'action, un autre la laisserait à Claude
        raison = f"le jugement a échoué ({type(exc).__name__})"
        if contexte:
            _noter(contexte.journal, {"outil": "Action inconnue", "cite": "la demande ne se lit pas", "raison": raison})
        print(f"Refusé : {raison}.", file=sys.stderr)
        return 2
    if not accordee:
        # La raison cite des mots de la commande : un secret peut s'y trouver.
        raison = masquage.masquer(raison)[0]
        _noter(contexte.journal, {"id": demande.get("tool_use_id"), "outil": demande.get("tool_name"),
                                  "cite": _citer(demande.get("tool_input")), "raison": raison})
        raison = f"Refusé dans une tâche planifiée : {raison}. Continue sans, et dis-le dans ton rapport."
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow" if accordee else "deny",
        "permissionDecisionReason": raison}}))
    return 0


# --- Le départ et le compte rendu -----------------------------------------------------


def _agent_de_la_tache(coffre: str, tache: str) -> str:
    for registre in REGISTRES:
        try:
            with open(os.path.join(coffre, registre, f"{tache}.md"), encoding="utf-8") as f:
                champs, _ = vault.lire_frontmatter(f.read())
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            raise DepartImpossible(f"La tâche « {tache} » ne se lit pas : {exc}") from exc
        if champs.get("agent"):
            return str(champs["agent"])
        raise DepartImpossible(f"La tâche « {tache} » ne nomme pas son agent.")
    raise DepartImpossible(f"La tâche « {tache} » n'est déclarée dans aucun registre.")


def _racine() -> str:
    return os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _reglages(contexte: Contexte) -> str:
    """Le crochet, à passer par `--settings`. `-I` : rien ne s'importe du dossier où
    travaille l'agent, qui pourrait y poser son propre juge."""
    amorce = "import sys; sys.path.insert(0, sys.argv[1]); from obsia_ui import tache_planifiee as t; sys.exit(t.crochet(sys.argv[2]))"
    commande = shlex.join([sys.executable, "-I", "-c", amorce, _racine(), json.dumps(asdict(contexte), ensure_ascii=False)])
    return json.dumps({"disableAllHooks": False, "hooks": {"PreToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": commande, "timeout": 60}]}]}}, ensure_ascii=False)


def _citer(entree) -> str:
    entree = entree if isinstance(entree, dict) else {}
    brut = next((str(entree[k]) for k in ("command", "file_path", "notebook_path", "path", "url") if entree.get(k)), "")
    texte = " ".join(masquage.masquer(brut)[0].split())
    return texte if len(texte) <= _CITE else texte[:_CITE] + "…"


def _refus_notes(journal: str) -> list[dict]:
    """Ce que le crochet a refusé ; une ligne abîmée s'ignore."""
    notes = []
    with contextlib.suppress(OSError), open(journal, encoding="utf-8", errors="replace") as f:
        for ligne in f:
            with contextlib.suppress(ValueError):
                note = json.loads(ligne)
                if isinstance(note, dict) and note.get("raison"):
                    notes.append(note)
    return notes


def compte_rendu(sortie: str, journal: str) -> str:
    """Le rapport de l'agent, puis chaque refus : ceux du crochet, et ceux que Claude a
    décidés seul. Ce qu'il n'a pas rendu en JSON (une panne, une limite) se montre tel quel."""
    notes = _refus_notes(journal)
    liste_connue = True
    lignes = [f"- {n.get('outil')} : {n.get('cite')} — {n['raison']}" for n in notes]
    try:
        rendu = json.loads(sortie)
        texte = str(rendu.get("result") or "L'agent n'a pas rendu de rapport.")
        deja = {n["id"] for n in notes if n.get("id")}
        sans_id = {(n.get("outil"), n.get("cite")) for n in notes if not n.get("id")}
        lignes += [f"- {r.get('tool_name')} : {_citer(r.get('tool_input'))} — refusée par Claude Code, sans jugement de l'interface"
                   for r in rendu["permission_denials"] if isinstance(r, dict) and r.get("tool_use_id") not in deja
                   and (r.get("tool_name"), _citer(r.get("tool_input"))) not in sans_id]
    except (ValueError, KeyError, TypeError, AttributeError):
        liste_connue = False
        texte = masquage.masquer(sortie.strip())[0] + "\n\nClaude n'a pas rendu sa liste de refus : seuls ceux de l'interface sont connus."
    if not lignes:
        return f"{texte}\n\nAucune action refusée." if liste_connue else texte
    s = "s" if len(lignes) > 1 else ""
    return f"{texte}\n\n{len(lignes)} action{s} refusée{s} pendant la tâche :\n" + "\n".join(lignes)


def _verrouiller(chemin: str):
    import fcntl  # absent de Windows, où aucune tâche ne part d'ici

    verrou = open(chemin, "w", encoding="utf-8")  # noqa: SIM115 — tenu jusqu'à la fin du processus
    try:
        fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        verrou.close()
        raise DepartImpossible("Cette tâche tourne déjà : le second lancement s'arrête.") from exc
    return verrou


def _exiger(nom: str) -> str:
    valeur = os.environ.get(nom, "").strip()
    if not valeur or not os.path.isdir(valeur):
        raise DepartImpossible(f"{nom} ne désigne pas un dossier : la tâche ne part pas.")
    return os.path.realpath(valeur)


def _hors_de_portee(coffre: str, worktrees: str, donnees: str, agent: str) -> None:
    """Le juge se relit à chaque action, les exceptions à chaque départ : là où un agent
    écrit, il pourrait les changer."""
    siens = permissions.worktrees_de(coffre, agent, worktrees, _agents(coffre)[0], "obsia")
    ouverts = [os.path.realpath(d) for d in (coffre, worktrees, *siens, *actions_importantes.BROUILLONS) if d]
    for nom, chemin in (("Le programme de l'interface", _racine()), ("Son dossier de données", donnees)):
        if any(os.path.commonpath([chemin, d]) == d for d in ouverts):
            raise DepartImpossible(f"{nom} ({chemin}) est à portée d'écriture d'un agent : la tâche ne part pas.")


def lancer(chemin_instruction: str) -> int:
    from .providers.acp import environnement_de_l_agent

    trouve = re.fullmatch(r"obsia-(.+)\.instruction\.txt", os.path.basename(chemin_instruction))
    if not trouve:
        raise DepartImpossible("Attendu : le fichier obsia-<tâche>.instruction.txt.")
    tache = trouve[1]
    coffre, donnees = _exiger("OBSIA_VAULT_PATH"), _exiger("OBSIA_UI_DATA")
    worktrees = os.path.expanduser(os.environ.get("OBSIA_UI_WORKTREES", "").strip())
    agent = _agent_de_la_tache(coffre, tache)
    _hors_de_portee(coffre, worktrees, donnees, agent)
    try:
        with open(chemin_instruction, encoding="utf-8") as f:
            consigne = f.read() + _REGLE
    except OSError as exc:
        raise DepartImpossible(f"L'instruction ne se lit pas : {exc}") from exc
    dossier = os.path.join(donnees, "taches")
    os.makedirs(dossier, mode=0o700, exist_ok=True)
    with _verrouiller(os.path.join(dossier, f"{tache}.verrou")):
        journal = os.path.join(dossier, f"{tache}.refus.jsonl")
        with open(journal, "w", encoding="utf-8"):
            pass
        exceptions = []
        try:
            exceptions = lire_exceptions(donnees, tache)
        except ExceptionMalEcrite as exc:
            print(f"Exceptions mal écrites : {exc}. Pour cette tâche, aucune exception ne vaut.", flush=True)
        if exceptions:
            consigne += ("\nAutorisées d'avance, depuis la racine du coffre, une par appel, sous cette forme exacte "
                         "(* : une partie d'un nom) :\n" + "".join(f"- {e['commande']}\n" for e in exceptions))
        contexte = Contexte(tache, agent, coffre, worktrees, donnees, journal, tuple(exceptions))
        try:
            fini = subprocess.run(
                ["claude", "-p", "--permission-mode", "dontAsk", "--strict-mcp-config", "--output-format", "json",
                 "--settings", _reglages(contexte)],
                input=consigne, stdout=subprocess.PIPE, text=True, cwd=coffre,
                env=environnement_de_l_agent(agent="claude"))
        except OSError as exc:
            raise DepartImpossible(f"Claude ne se lance pas : {exc}") from exc
        print(compte_rendu(fini.stdout, journal), flush=True)
        return fini.returncode


def principal(arguments: list[str]) -> int:
    if len(arguments) != 1:
        print("Usage : python3 -m obsia_ui.tache_planifiee …/obsia-<tâche>.instruction.txt", file=sys.stderr)
        return 2
    try:
        return lancer(arguments[0])
    except DepartImpossible as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(principal(sys.argv[1:]))
