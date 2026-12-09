"""Les modèles favoris (cadrage des versions d'agent, 2026-12-09, décision 2) :
la liste courte que le menu « + » propose pour changer de modèle à la volée.

Un favori est un couple `{outil, modele}` : `outil` comme une version le porte
(`acp:<harnais>`, `openai_compat`, `enregistre:<id>`), `modele` le nom que
l'outil reçoit (vide : le défaut de l'outil). Rangés dans `favoris.json`, au
dossier de données de l'interface — jamais dans le coffre ni dans le dépôt.
Aucune clé ni adresse n'y entre : seulement des noms.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

FICHIER = "favoris.json"
#: Au-delà, la liste ne tient plus dans le « + » d'un téléphone.
MAXIMUM = 20
MODELE_MAX = 200

_VERROU = threading.Lock()


class FavorisIllisibles(Exception):
    """`favoris.json` existe mais ne se lit pas : on le dit au lieu d'écrire
    par-dessus (la prochaine écriture effacerait la liste sans un mot)."""


class FavoriInvalide(ValueError):
    """Un favori refusé, avec la raison à montrer."""


def valider_modele(modele: object) -> str:
    """Le nom d'un modèle : du texte d'une ligne, borné. Partagé avec la route
    qui change le modèle d'une conversation."""
    # Imprimable seulement : ni saut de ligne, ni NUL, ni tabulation (relecture M1, n° 8).
    if not isinstance(modele, str) or len(modele) > MODELE_MAX or not modele.isprintable():
        raise FavoriInvalide("« modele » est un nom de modèle (texte d'une ligne).")
    return modele.strip()


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)

    def _lire(self) -> list[dict]:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            raise FavorisIllisibles(f"{FICHIER} ne se lit pas ({exc}) : corrigez-le ou retirez-le.") from exc
        liste = donnees.get("favoris") if isinstance(donnees, dict) else None
        if not isinstance(liste, list):
            raise FavorisIllisibles(f"{FICHIER} n'a pas de liste « favoris » : corrigez-le ou retirez-le.")
        return [{"outil": f["outil"], "modele": f.get("modele", "")} for f in liste
                if isinstance(f, dict) and isinstance(f.get("outil"), str) and isinstance(f.get("modele", ""), str)]

    def _ecrire(self, favoris: list[dict]) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        fd, temporaire = tempfile.mkstemp(dir=dossier, prefix=".favoris-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"favoris": favoris}, f, ensure_ascii=False, indent=2)
                # Sur le disque avant le remplacement : une coupure ne laisse
                # pas un fichier vide (relecture M2, n° 10).
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, self.chemin)
            try:
                fd_dossier = os.open(dossier, os.O_RDONLY)
            except OSError:
                return
            try:
                os.fsync(fd_dossier)
            except OSError:
                pass
            finally:
                os.close(fd_dossier)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise

    def lister(self) -> list[dict]:
        with _VERROU:
            return self._lire()

    def ajouter(self, outil: str, modele: object) -> list[dict]:
        """Ajoute un favori (l'outil est validé par l'appelant). Un doublon
        ne s'ajoute pas deux fois ; la liste est bornée."""
        modele = valider_modele(modele)
        with _VERROU:
            favoris = self._lire()
            if any(f == {"outil": outil, "modele": modele} for f in favoris):
                return favoris
            if len(favoris) >= MAXIMUM:
                raise FavoriInvalide(f"Déjà {MAXIMUM} favoris : retirez-en un avant d'en ajouter.")
            favoris.append({"outil": outil, "modele": modele})
            self._ecrire(favoris)
            return favoris

    def retirer(self, outil: object, modele: object) -> list[dict]:
        with _VERROU:
            favoris = self._lire()
            restants = [f for f in favoris if f != {"outil": outil, "modele": modele}]
            if len(restants) != len(favoris):
                self._ecrire(restants)
            return restants
