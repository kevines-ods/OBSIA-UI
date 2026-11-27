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

#: Au-delà, un contrôle est trop vieux pour dire « à jour ».
FRAICHEUR_CONTROLE = 3600
#: Combien de fusions la section montre.
N_FUSIONS = 5
#: Un appel à Git ne bloque jamais la route plus longtemps.
DELAI_GIT = 10

_NUMERO_PR = re.compile(r"^Merge pull request #(\d+)\b")

#: Le clone par défaut : celui qui porte ce paquet — le dossier du lanceur
#: (`lancer-obsia-ui.sh` y fait son `cd`), donc le code réellement servi.
RACINE_PAR_DEFAUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
        racine = self._git(dossier, "rev-parse", "--show-toplevel")
        if racine is None:
            self.refus = REFUS_PAS_DE_DEPOT
            return
        self.racine = racine
        self.en_service = self._git(racine, "rev-parse", "--verify", "-q", "HEAD")

    def _git(self, dossier: str, *args: str, brut: bool = False) -> str | None:
        """Une commande Git en lecture ; `None` si elle échoue. Jamais de
        verrou optionnel (un `status` n'écrit pas l'index), jamais d'invite.
        `brut` rend la sortie sans `strip()`, qui mangerait aussi les
        séparateurs \\x1e et \\x1f : Python les tient pour des blancs."""
        env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
        try:
            r = subprocess.run([self.git, "-C", dossier, *args], capture_output=True,
                               text=True, timeout=DELAI_GIT, env=env)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode != 0:
            return None
        return r.stdout if brut else r.stdout.strip()

    def etat(self) -> dict:
        """Tout ce que la section affiche, relu à chaque appel."""
        if self.refus:
            return {"refus": self.refus}
        racine = self.racine
        disque = self._git(racine, "rev-parse", "--verify", "-q", "HEAD")
        statut = self._git(racine, "status", "--porcelain")
        return {
            "refus": None,
            "clone": {"chemin": racine, "nom": os.path.basename(racine)},
            "en_service": self.en_service,
            "disque": disque,
            "redemarrage_necessaire": disque != self.en_service,
            # Un statut illisible ne vaut pas « propre » : la section le dit modifiée.
            "modifiee": statut is None or statut != "",
            "fusions": self._fusions(),
            "disponibilite": self._disponibilite(),
        }

    def _fusions(self) -> list[dict]:
        brut = self._git(self.racine, "log", "--merges", "--first-parent", f"-{N_FUSIONS}",
                         "--format=%H%x1f%cI%x1f%s%x1f%b%x1e", brut=True)
        fusions = []
        for bloc in (brut or "").split("\x1e"):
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

    def _disponibilite(self) -> dict:
        racine = self.racine
        suivie = self._git(racine, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        if not suivie:
            return {"etat": "refus", "refus": REFUS_BRANCHE_SUIVIE}
        controle = None
        chemin_fetch = self._git(racine, "rev-parse", "--git-path", "FETCH_HEAD")
        if chemin_fetch:
            try:
                controle = os.path.getmtime(os.path.join(racine, chemin_fetch))
            except OSError:
                controle = None
        compte = self._git(racine, "rev-list", "--count", "HEAD..@{u}")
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
