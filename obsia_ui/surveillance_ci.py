"""« Surveille la CI » (réveil général, RG6 ; US-91 à US-94) : lire les contrôles d'un commit
chez GitHub, et en tirer un verdict.

Par GitHub Actions, le seul chemin ouvert à un jeton en lecture seule : une CI extérieure ne se
voit pas, et le réveil le dit. Le jeton ne part que vers `API_GITHUB`, sans redirection ; aucune
erreur d'ici ne le cite. La vie d'une surveillance est dans `gestionnaire/commandes.py`.
"""

from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.request

from . import ntfy, relectures_pr

NOM_FONCTION = "surveiller_ci"
#: En heures (US-93).
ECHEANCE = 3.0
#: En secondes : d'une lecture à la suivante ; avant de croire une CI finie, un contrôle pouvant
#: n'apparaître qu'après les autres ; sans aucun contrôle, avant de le dire.
PAS, CONFIRMATION, SANS_CONTROLE = 60.0, 20.0, 600.0
PAUSE_MAX = 900.0
PAGE, PAGES_MAX = 50, 20
REPONSE_MAX = 10_000_000
#: Lectures de suite sans voir le dépôt avant d'y renoncer : un 404 isolé arrive.
DISPARU_MAX = 5
#: Ce que le réveil et la carte portent, en caractères.
TEXTE_MAX, LIEN_MAX = 8_000, 300
#: Confirmations laissées à une CI vue finie, une fois l'échéance passée.
SURSIS = 3

DESCRIPTION = (
    "Suivre la CI (GitHub Actions) d'un commit d'une PR et être réveillé quand elle finit, avec un verdict par "
    "contrôle et le lien de son journal. L'appel rend tout de suite : finis ton tour, sans attendre ni vérifier en "
    "boucle. Une surveillance tient à ce commit : après un nouveau push, redemande. Au bout de 3 h, tu es réveillé "
    "sans verdict. Elle survit à un redémarrage. Trois réveils au plus à la fois par conversation."
)
SCHEMA = {
    "type": "object",
    "properties": {
        "depot": {"type": "string", "description": "le dépôt GitHub : propriétaire/dépôt"},
        "pr": {"type": "integer", "description": "le numéro de la PR"},
        "commit": {"type": "string", "description": "le commit de cette PR à suivre (7 caractères au moins)"},
    },
    "required": ["depot", "pr", "commit"],
}
ARMEE = ("La surveillance est armée. Finis ton tour maintenant : tu seras réveillé quand la CI de ce commit finira, ou au "
         "bout de 3 h. Ne tiens pas son résultat pour acquis d'ici là.")
SANS_JETON = ("Refusé : l'interface n'a pas de jeton GitHub (OBSIA_UI_GITHUB_JETON). Dis-le à la personne ; rien n'est armé.")
DEJA = "Cette CI est déjà suivie pour cette conversation : attends son réveil."
JETON_REFUSE = "GitHub refuse le jeton de l'interface (expiré ou révoqué)"
PAS_DE_VERDICT = "pas de verdict au bout du délai : la CI n'avait pas été vue finie, ou changeait encore"
VERTE = "CI verte"
LIMITE = ("Cette CI n'est réussie que si l'issue la dit verte. Je ne vois que GitHub Actions, sur ce commit-là : une CI extérieure à "
          "GitHub n'y paraît pas. Reprends ton travail d'après cette issue.")

_DEPOT = re.compile(rf"{relectures_pr._NOM}/{relectures_pr._NOM}")
_COMMIT = re.compile(r"[0-9a-f]{7,40}")
#: Ce que GitHub conclut, et ce qu'on en dit. Une conclusion absente d'ici est rouge, jamais verte.
_ETATS = {
    "success": ("vert", ""), "neutral": ("vert", "neutre"),
    "skipped": ("n'a pas tourné", "sauté par son workflow"),
    "startup_failure": ("n'a pas tourné", "le workflow n'a pas pu démarrer"),
    "action_required": ("n'a pas tourné", "attend une approbation sur GitHub"),
    "cancelled": ("annulé", ""), "timed_out": ("expiré", ""), "stale": ("expiré", ""),
}


class Refus(Exception):
    """La surveillance ne s'arme pas, ou ne peut plus aboutir ; sa raison, sans secret."""


class Indisponible(Exception):
    """GitHub ne répond pas maintenant. `pause` : ce qu'il demande d'attendre, en secondes ;
    `disparu` : il répond, mais ne montre pas cette CI."""

    def __init__(self, raison: str, pause: float = 0.0, disparu: bool = False) -> None:
        super().__init__(raison)
        self.pause, self.disparu = pause, disparu


class Introuvable(Exception):
    """GitHub dit ne pas connaître ce qu'on lui demande, ou le refuse à ce jeton (`interdit`)."""

    def __init__(self, interdit: bool) -> None:
        super().__init__()
        self.interdit = interdit


def _pause(entetes) -> float:
    """Le débit est limité : insister ferait bloquer le jeton."""
    try:
        if entetes.get("Retry-After"):
            return float(entetes["Retry-After"])
        if entetes.get("X-RateLimit-Remaining") == "0":
            return float(entetes["X-RateLimit-Reset"]) - time.time()
    except (TypeError, ValueError):
        pass
    return 0.0


def _lire(chemin: str, jeton: str):
    requete = urllib.request.Request(relectures_pr.API_GITHUB + chemin, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "obsia-ui", "Authorization": f"Bearer {jeton}"})
    try:
        # Sans redirection : `urllib` y recopierait `Authorization`.
        with ntfy._ouvreur().open(requete, timeout=relectures_pr.DELAI_GITHUB) as reponse:
            return json.loads(reponse.read(REPONSE_MAX))
    except urllib.error.HTTPError as exc:
        code, pause = exc.code, _pause(exc.headers)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise Indisponible(f"GitHub ne répond pas ({type(exc).__name__})") from None
    if code == 401:
        raise Refus(JETON_REFUSE)
    if 300 <= code < 400:
        raise Refus("ce dépôt a été déplacé ou renommé sur GitHub : donne son nom actuel")
    if code == 404 or code == 403 and not pause:
        raise Introuvable(code == 403)
    raise Indisponible(f"GitHub répond {code}", pause)


def _pages(chemin: str, jeton: str, cle: str = "") -> list:
    """Toutes les pages d'une liste ; `cle` : son nom dans la réponse."""
    lus: list = []
    for page in range(1, PAGES_MAX + 1):
        reponse = _lire(f"{chemin}{'&' if '?' in chemin else '?'}per_page={PAGE}&page={page}", jeton)
        morceau = reponse[cle] if cle else reponse
        lus += morceau
        if len(morceau) < PAGE:
            return lus
    raise Refus("GitHub rend une liste trop longue pour la lire en entier")


def verifier_demande(arguments: dict, jeton: str) -> tuple[str, int, str]:
    """`(dépôt, PR, commit entier)`, ou `Refus` avec sa raison : rien ne s'arme sur un doute."""
    depot, numero, commit = (arguments.get(c) for c in ("depot", "pr", "commit"))
    if not isinstance(depot, str) or not _DEPOT.fullmatch(depot):
        raise Refus("« depot » s'écrit « propriétaire/dépôt »")
    if type(numero) is not int or not 0 < numero < 10 ** 9:
        raise Refus("« pr » attend le numéro de la PR, un nombre entier")
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise Refus("« commit » attend un commit de la PR, de 7 à 40 caractères hexadécimaux")
    try:
        pr = _lire(f"/repos/{depot}/pulls/{numero}", jeton)
        tete, total = pr["head"]["sha"], int(pr["commits"])
        commits = [tete] if tete.startswith(commit) else [
            c["sha"] for c in _pages(f"/repos/{depot}/pulls/{numero}/commits", jeton)]
        trouves = {c for c in commits if c.startswith(commit)}
    except Introuvable:
        raise Refus(f"la PR {depot}#{numero} est introuvable, ou le jeton de l'interface ne peut pas la lire") from None
    except (Indisponible, LookupError, TypeError, AttributeError, ValueError) as exc:
        raise Refus(str(exc) if isinstance(exc, Indisponible) else "GitHub a rendu une réponse illisible") from None
    if not trouves and total > len(commits):
        raise Refus(f"GitHub ne montre que {len(commits)} commits de cette PR, et {commit} n'en est pas : suis son dernier commit")
    if len(trouves) != 1:
        raise Refus(f"{commit} n'est pas un commit de la PR {depot}#{numero}" if not trouves
                    else f"{commit} désigne plusieurs commits de la PR : donne-le en entier")
    return depot, numero, trouves.pop()


def _controle(nom: str, objet: dict) -> dict:
    """`{nom, etat, note, lien}` d'un contrôle, ou d'une exécution qui n'en a aucun."""
    if objet["status"] != "completed":
        etat, note = "en cours", ""
    elif objet["conclusion"] == "failure" and "steps" in objet and not objet["steps"] and not objet.get("runner_id"):
        # Relevé sur 61 vrais refus (2027-01-02) : « failure », ni étape ni machine.
        etat, note = "n'a pas tourné", "refusé avant de démarrer : facturation, quota ou droits"
    else:
        etat, note = _ETATS.get(objet["conclusion"], ("rouge", ""))
    lien = str(objet.get("html_url") or "")
    return {"nom": " ".join(nom.split())[:200], "etat": etat, "note": note,
            "lien": lien if len(lien) <= LIEN_MAX and re.fullmatch(r"https://github\.com/[\w./-]+", lien) else ""}


def lire_controles(depot: str, commit: str, jeton: str) -> tuple[list[dict], bool]:
    """Les contrôles de ce commit et si tout est fini : par workflow et par déclencheur,
    la dernière exécution, et la dernière tentative de chacun de ses contrôles."""
    try:
        derniers: dict = {}
        for run in _pages(f"/repos/{depot}/actions/runs?head_sha={commit}", jeton, "workflow_runs"):
            cle = run["workflow_id"], run["event"]
            if cle not in derniers or run["run_number"] > derniers[cle]["run_number"]:
                derniers[cle] = run
        controles, fini = [], True
        for run in derniers.values():
            jobs = _pages(f"/repos/{depot}/actions/runs/{int(run['id'])}/jobs?filter=latest", jeton, "jobs")
            siens = [_controle(f"{run['name']} / {j['name']}", j) for j in jobs]
            entiere = _controle(str(run["name"]), run)
            # Rien à lui reprocher contrôle par contrôle, et pourtant elle a échoué : elle compte.
            if not siens or entiere["etat"] not in ("vert", "en cours") and verdict(siens) == VERTE:
                siens.append(entiere)
            controles += siens
            fini = fini and run["status"] == "completed" and all(j["status"] == "completed" for j in jobs)
        # Toujours dans le même ordre : GitHub ne promet pas le sien, et `suivre` compare deux lectures.
        return sorted(controles, key=lambda c: tuple(c.values())), fini
    except Introuvable as exc:
        raise Indisponible("GitHub refuse au jeton de l'interface de lire cette CI : il lui faut « Actions : read »" if exc.interdit
                           else "GitHub ne montre plus cette CI au jeton de l'interface", disparu=True) from None
    except (LookupError, TypeError, AttributeError, ValueError):
        raise Indisponible("GitHub a rendu une réponse illisible") from None


def verdict(controles: list[dict]) -> str:
    etats = {c["etat"] for c in controles if not c["note"].startswith("sauté")}
    if not controles:
        return "aucun contrôle n'a démarré pour ce commit (pas de workflow, ou PR en conflit)"
    if "rouge" in etats:
        return "CI rouge"
    if etats == {"vert"}:
        return VERTE
    return "CI sans verdict : " + (", ".join(sorted(etats)) or "tout a été sauté")


def en_clair(controles: list[dict]) -> str:
    """Une ligne par contrôle, ce qui ne va pas d'abord ; au-delà de `TEXTE_MAX`, leur nombre."""
    lignes = [f"- {c['nom']} : {c['etat']}" + (f" ({c['note']})" if c["note"] else "") + (f" — {c['lien']}" if c["lien"] else "")
              for c in sorted(controles, key=lambda c: c["etat"] == "vert")]
    gardees, taille = 0, 60  # la ligne du reste
    while gardees < len(lignes) and taille + len(lignes[gardees]) < TEXTE_MAX:
        taille += len(lignes[gardees]) + 1
        gardees += 1
    reste = len(lignes) - gardees
    return "\n".join(lignes[:gardees] + ([f"… et {reste} autres contrôles, à lire sur GitHub"] if reste else []))


def suivre(cible: dict, jeton: str, depuis: float, echeance: float, arret, montrer) -> dict:
    """Lit jusqu'à la fin, l'arrêt ou l'échéance, et rend l'issue. `arret()` : sa raison, ou
    vide ; `montrer(texte)` : l'état des contrôles a changé."""
    controles: list[dict] = []
    fini, confirme, panne, disparu = False, None, "", 0
    # Une CI qui change à chaque lecture ne se confirme jamais ; après une coupure, le sursis part du retour.
    butoir = max(echeance, time.time()) + SURSIS * CONFIRMATION

    def issue(statut: str, **plus) -> dict:
        return {"statut": statut, "fin": en_clair(controles), **plus}

    while True:
        pause = PAS
        try:
            lus, fini = lire_controles(cible["depot"], cible["commit"], jeton)
            panne, disparu = "", 0
            if lus != controles:
                controles = lus
                montrer(en_clair(controles))
            if not controles:
                fini = time.time() - depuis >= SANS_CONTROLE
            if fini and (not controles or confirme == controles):
                return issue("finie", verdict=verdict(controles))
            confirme = controles if fini else None
            pause = CONFIRMATION if fini else PAS
        except Refus as exc:
            return issue("interrompue", raison=str(exc))
        except Indisponible as exc:
            fini, confirme, panne = False, None, str(exc)
            disparu = disparu + 1 if exc.disparu else 0
            if disparu >= DISPARU_MAX:
                return issue("interrompue", raison=panne)
            pause = max(PAS, min(exc.pause, PAUSE_MAX))
        # Finie, elle se confirme même si l'échéance tombe dans l'intervalle.
        reprise = time.time() + pause if fini else min(time.time() + pause, echeance)
        while time.time() < reprise and not arret():
            time.sleep(0.05 if pause < 1 else 0.2)
        if arret():
            return issue("arretee", raison=arret())
        if time.time() >= (butoir if fini else echeance):
            return issue("echeance", raison=PAS_DE_VERDICT + (f" ; {panne}" if panne else ""))
