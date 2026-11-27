"""Le relevé du relais réseau (tranche S5) — lire le journal, sans rien d'autre.

Mode journal du relais (2026-11-15) : une ligne par connexion du bac —
horodatage, version, hôte, port, octets, durée, refus. **Jamais de contenu,
jamais d'en-tête, jamais d'URL** : le journal n'en porte pas, et cette route
ne rend de toute façon que les champs du journal — une ligne empoisonnée
d'un champ de plus ne la traverse pas.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

import json
import math
import os
from urllib.parse import parse_qs, urlparse

#: Combien de lignes la route rend par défaut, et le plus qu'elle accepte.
#: Un `n` délirant se borne, jamais d'erreur : le relevé se feuillette.
N_DEFAUT = 100
N_MAX = 1000

#: Les seuls champs qui traversent — ceux que le journal écrit. Une clé de
#: plus dans une ligne (un champ ajouté, une ligne forgée d'en dessous) reste
#: de ce côté-ci : la liste est le juge, pas la ligne.
CHAMPS = ("horodatage", "sous_agent", "hote", "port",
          "octets_montants", "octets_descendants", "duree_ms", "refus", "verdict")

#: Où vit le journal : le dossier de données du service, pas le coffre.
FICHIER_JOURNAL = "relais-journal.jsonl"


class RelaisMixin:
    """Le relevé du relais : les N dernières lignes de son journal."""

    def _get_relais_journal(self, chemin: str, morceaux: list[str]) -> None:
        """GET /relais-journal?n=…&version=… — le journal du relais, en
        lectures ; un journal absent ou vide se dit (« absent », « vide »)."""
        question = parse_qs(urlparse(self.path).query)
        version = question.get("version", [""])[0].strip()
        try:
            n = min(max(int(question.get("n", [str(N_DEFAUT)])[0]), 1), N_MAX)
        except ValueError:
            n = N_DEFAUT

        journal = os.path.join(self.deps.config.dossier_donnees, FICHIER_JOURNAL)
        try:
            toutes = lire_relais_journal(journal)
            etat = "present" if toutes else "vide"
        except FileNotFoundError:
            etat, toutes = "absent", []

        # Le filtre par version réduit les lignes, pas l'état du journal : une
        # version sans connexion n'est pas un journal vide ni absent.
        lignes = [e for e in toutes
                  if not version or e.get("sous_agent", "") == version]

        # Les N **dernières**, dans l'ordre du journal : la connexion la plus
        # récente arrive en dernier, comme elle s'y trouve écrite.
        self._json(200, {"journal": etat, "lignes": lignes[-n:]})
        return


def lire_relais_journal(journal: str) -> list[dict]:
    """Toutes les lignes lisibles du journal — les yeux bandés : seuls les
    champs du journal traversent, une ligne illisible est ignorée, le vide
    de la sonde de vie n'est pas une connexion. Et une **valeur que le
    journal n'écrit jamais** — un flottant non fini, forgé par un dessous —
    ne traverse pas non plus : le champ part, la ligne reste (revue de la PR
    n°233 — `json.dumps` écrirait « NaN », que le strict JSON du navigateur
    refuse, et la vue entière en disparaîtrait)."""
    with open(journal, encoding="utf-8") as f:
        retenues = []
        for brut in f:
            try:
                entree = json.loads(brut)
            except ValueError:
                continue
            if not isinstance(entree, dict):
                continue
            if not entree.get("hote", "") and not entree.get("refus", ""):
                continue
            retenues.append({c: entree[c] for c in CHAMPS if c in entree
                             and not (isinstance(entree[c], float)
                                      and not math.isfinite(entree[c]))})
        return retenues
