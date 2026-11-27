"""La section « Mise à jour », en lecture seule (cadrage du menu, M1, tranche U1).

Ce que l'interface lit du clone qui la sert, et d'où — **rien ne s'écrit, rien
ne se télécharge** : aucun `fetch` n'est lancé d'ici. La date du dernier
contrôle est celle du `fetch` d'un autre (le déployeur, la personne), lue au
mtime de `FETCH_HEAD`.

Deux notions, deux noms :

- le **commit en service** : le `HEAD` lu **au démarrage du processus** —
  le code qui tourne ;
- `VERSION_SERVIE` (`gestionnaire/commun.py`) : l'empreinte des fichiers
  statiques, en-tête `X-Obsia-Version` — elle garde son rôle, ce module ne la
  touche pas.

Toute supposition qui échoue se dit par un refus nommé (`REFUS_*`), jamais par
un commit présenté comme le code servi. Les tranches U2 (redémarrer) et U3
(mode, mettre à jour) s'ajoutent à côté : elles liront `Lecteur.git` et
`Lecteur.racine`, résolus ici une fois.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone

#: Les refus nommés : un code stable que la page traduit, jamais un message
#: de Git recopié tel quel.
REFUS_GIT_INTROUVABLE = "git-introuvable"
REFUS_PAS_DE_DEPOT = "pas-de-depot"
REFUS_BRANCHE_SUIVIE = "branche-suivie-introuvable"
#: `git log` a échoué : ce n'est pas « aucune fusion », et la page le dit.
REFUS_FUSIONS_ILLISIBLES = "fusions-illisibles"

#: Au-delà, un contrôle est trop vieux pour dire « à jour ».
FRAICHEUR_CONTROLE = 3600
#: Combien de fusions la section montre.
N_FUSIONS = 5
#: Le temps que tous les appels à Git d'une lecture se partagent : chaque
#: appel n'a que le reste. Épuisé, la lecture s'arrête et rend `interrompue`.
BUDGET_GIT = 10.0

#: Ce que Git reçoit de l'environnement, et rien d'autre : jamais une clé
#: `OBSIA_UI_*` (le jeton de l'interface), qu'un `core.fsmonitor` ou un
#: `credential.helper` verrait sinon — sur le modèle de `bac.epurer`.
ENV_GIT_GARDEES = frozenset({
    "PATH", "HOME", "XDG_CONFIG_HOME",
    "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_CEILING_DIRECTORIES",
})
_NUMERO_PR = re.compile(r"^Merge pull request #(\d+)\b")

#: Le clone par défaut : celui qui porte ce paquet — le dossier du lanceur
#: (`lancer-obsia-ui.sh` y fait son `cd`), donc le code réellement servi.
RACINE_PAR_DEFAUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _Budget:
    """Le temps qui reste à une lecture. Un par appel d'`etat()` : deux
    requêtes simultanées ne partagent ni leur échéance ni leur drapeau."""

    def __init__(self, secondes: float) -> None:
        self.echeance = time.monotonic() + secondes
        self.interrompu = False

    def reste(self) -> float:
        return self.echeance - time.monotonic()


def environnement_git(environ: dict) -> dict:
    """L'environnement d'un appel à Git : la liste gardée, et nos réglages de
    lecture. Aucun secret : rien d'`OBSIA_UI_*`, aucun jeton."""
    env = {c: v for c, v in environ.items() if c in ENV_GIT_GARDEES}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    return env


class Lecteur:
    """Lit l'état du clone. Construit **au démarrage** : c'est là que `git`
    se résout en chemin absolu et que le commit en service se fige."""

    def __init__(self, dossier: str = RACINE_PAR_DEFAUT, git: str | None = None,
                 horloge=time.time) -> None:
        self.horloge = horloge
        self.git = git if git is not None else shutil.which("git")
        if self.git:
            self.git = os.path.abspath(self.git)
        self.racine: str | None = None
        self.en_service: str | None = None
        self.refus: str | None = None
        if not self.git or not os.access(self.git, os.X_OK):
            self.git, self.refus = None, REFUS_GIT_INTROUVABLE
            return
        # Un budget par appel du démarrage : un premier appel lent ne prive
        # pas le second, dont le résultat vaut pour toute la vie du processus.
        racine = self._git(_Budget(BUDGET_GIT), dossier, "rev-parse", "--show-toplevel")
        if racine is None:
            self.refus = REFUS_PAS_DE_DEPOT
            return
        self.racine = racine
        # Coupé quand même : `None`, « non lu » à l'écran, et jamais
        # « redémarrage nécessaire » (cf. `etat`).
        self.en_service = self._git(_Budget(BUDGET_GIT), racine, "rev-parse", "--verify", "-q", "HEAD")

    def _git(self, budget: _Budget, dossier: str, *args: str, brut: bool = False) -> str | None:
        """Une commande Git en lecture ; `None` si elle échoue ou si le budget
        est épuisé (`budget.interrompu`). Jamais de verrou optionnel (un
        `status` n'écrit pas l'index), jamais d'invite, aucun secret dans
        l'environnement. La sortie se décode en UTF-8, un octet invalide
        remplacé : un nom de fichier latin-1 ne fait pas tomber la route.
        `brut` rend la sortie sans `strip()`, qui mangerait aussi les
        séparateurs \\x1e et \\x1f : Python les tient pour des blancs."""
        reste = budget.reste()
        if reste <= 0:
            budget.interrompu = True
            return None
        try:
            r = subprocess.run([self.git, "-C", dossier, *args], capture_output=True,
                               text=True, encoding="utf-8", errors="replace",
                               timeout=reste, env=environnement_git(os.environ))
        except subprocess.TimeoutExpired:
            budget.interrompu = True
            return None
        except OSError:
            return None
        if r.returncode != 0:
            return None
        return r.stdout if brut else r.stdout.strip()

    def etat(self) -> dict:
        """Tout ce que la section affiche, relu à chaque appel, dans un
        budget de `BUDGET_GIT` secondes pour tous les appels à Git."""
        if self.refus:
            return {"refus": self.refus}
        budget = _Budget(BUDGET_GIT)
        racine = self.racine
        disque = self._git(budget, racine, "rev-parse", "--verify", "-q", "HEAD")
        statut = self._git(budget, racine, "status", "--porcelain")
        # Un `status` coupé par le budget n'a rien dit : « non lu » (`None`).
        # Un `status` en échec, lui, ne vaut pas « propre » : « modifiée ».
        statut_coupe = statut is None and budget.interrompu
        fusions = self._fusions(budget)
        disponibilite = self._disponibilite(budget)
        return {
            "refus": None,
            "clone": {"chemin": racine, "nom": os.path.basename(racine)},
            "en_service": self.en_service,
            "disque": disque,
            # Un HEAD illisible, au démarrage ou maintenant, ne fait pas dire
            # « redémarrage nécessaire ».
            "redemarrage_necessaire": (disque is not None and self.en_service is not None
                                       and disque != self.en_service),
            "modifiee": None if statut_coupe else (statut is None or statut != ""),
            "fusions": fusions,
            "fusions_refus": REFUS_FUSIONS_ILLISIBLES if fusions is None else None,
            "disponibilite": disponibilite,
            # Le budget épuisé : ce qui manque n'a pas été lu, la page le dit.
            "interrompue": budget.interrompu,
            "budget_secondes": BUDGET_GIT,
        }

    def _fusions(self, budget: _Budget) -> list[dict] | None:
        """Les dernières fusions ; `None` si `git log` n'a pas pu se lire —
        jamais une liste vide qui passerait pour « aucune fusion »."""
        brut = self._git(budget, self.racine, "log", "--merges", "--first-parent", f"-{N_FUSIONS}",
                         "--format=%H%x1f%cI%x1f%s%x1f%b%x1e", brut=True)
        if brut is None:
            return None
        fusions = []
        for bloc in brut.split("\x1e"):
            champs = bloc.strip("\n").split("\x1f")
            if len(champs) != 4:
                continue
            commit, date, sujet, corps = champs
            numero = _NUMERO_PR.match(sujet)
            titre = next((l.strip() for l in corps.splitlines() if l.strip()), "") if numero else ""
            fusions.append({
                "commit": commit, "date": date,
                "numero": int(numero.group(1)) if numero else None,
                # Sans numéro, ou sans corps : le sujet tel quel.
                "titre": titre or sujet,
            })
        return fusions

    def _disponibilite(self, budget: _Budget) -> dict:
        racine = self.racine
        suivie = self._git(budget, racine, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        if not suivie:
            if budget.interrompu:
                return {"etat": "inconnue", "branche_suivie": None, "commits": None, "dernier_controle": None}
            return {"etat": "refus", "refus": REFUS_BRANCHE_SUIVIE}
        controle = None
        chemin_fetch = self._git(budget, racine, "rev-parse", "--git-path", "FETCH_HEAD")
        if chemin_fetch:
            try:
                controle = os.path.getmtime(os.path.join(racine, chemin_fetch))
            except OSError:
                controle = None
        compte = self._git(budget, racine, "rev-list", "--count", "HEAD..@{u}")
        en_retard = int(compte) if compte and compte.isdigit() else None
        recent = controle is not None and self.horloge() - controle < FRAICHEUR_CONTROLE
        if en_retard:
            etat = "disponible"
        elif en_retard == 0 and recent:
            etat = "a-jour"
        else:
            etat = "inconnue"
        return {
            "etat": etat, "branche_suivie": suivie, "commits": en_retard,
            "dernier_controle": (datetime.fromtimestamp(controle, timezone.utc).isoformat()
                                 if controle is not None else None),
        }
