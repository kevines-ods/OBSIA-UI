"""Bornes de taille des sorties d'outils — résultats MCP et comptes rendus de
sous-agent.

Deux limites, avec trois sources par ordre de priorité :

- le **réglage depuis l'écran** (tranche 2b) : ``<dossier_donnees>/bornes.json``,
  relu une fois au début de chaque tour (``activer``) — il vaut pour tout le
  service et prend effet au tour suivant, jamais au milieu d'un tour ;
- sans fichier (ou fichier illisible) : les variables ``OBSIA_UI_LIMITE_MCP`` —
  taille maximale d'un **résultat MCP** (défaut 16 000 caractères) — et
  ``OBSIA_UI_LIMITE_SOUS_AGENT`` — taille maximale d'un **compte rendu de
  sous-agent** rendu au parent (défaut 8 000 caractères) —, lues à l'usage
  (pas au démarrage) ;
- sinon leur défaut.

Les deux bornes partagent une seule coupe, pour que l'agent et l'écran voient
toujours la même version tronquée :

- **tête 3/4 + queue 1/4** de la borne, et entre les deux une mention du nombre
  de caractères tronqués et de l'indice d'action (``note``).
- **sous la borne : inchangé.** Une coupe, c'est une perte ; on ne coupe pas
  pour couper.

La coupe est faite au **point unique** qui alimente les deux destinataires
(``OutilsMcp.executer`` pour le résultat MCP, la carte ``compte_rendu`` pour le
compte rendu) — jamais d'un seul côté, jamais en silence.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import threading

#: Taille maximale par défaut d'un résultat MCP (caractères).
LIMITE_MCP_DEFAUT = 16_000
#: Taille maximale par défaut d'un compte rendu de sous-agent (caractères).
LIMITE_SOUS_AGENT_DEFAUT = 8_000

_VAR_MCP = "OBSIA_UI_LIMITE_MCP"
_VAR_SOUS_AGENT = "OBSIA_UI_LIMITE_SOUS_AGENT"

# --- le réglage depuis l'écran (tranche 2b du carnet bornes) ----------

#: Le réglage vit dans le dossier de données (même dossier que
#: ``bilans.json``), et vaut pour tout le service. L'environnement reste la
#: valeur par défaut ; un fichier illisible retombe dessus, sans planter.
FICHIER = "bornes.json"

#: Les niveaux proposés à l'écran : chacun fixe les deux bornes —
#: ``(MCP, sous-agent)``, en caractères. Pas de niveau « aucune coupe ».
NIVEAUX = {
    "serre": (8_000, 4_000),
    "normal": (16_000, 8_000),
    "large": (32_000, 16_000),
}
NIVEAU_PERSONNALISE = "personnalise"

#: Plage d'un réglage personnalisé. En deçà, une coupe ne servirait à rien
#: (un résultat utile tient dedans) ; au-delà, elle ne protégerait plus la
#: fenêtre de la conversation.
BORNE_MIN = 1_000
BORNE_MAX = 64_000


class ReglageRefuse(ValueError):
    """Un réglage qu'on n'enregistre pas ; le message est prêt à afficher."""


def valeurs(reglage: dict) -> tuple[int, int] | None:
    """Les deux bornes d'un réglage **lu**, ou ``None`` s'il n'en porte pas un.

    Une lecture (jamais un plantage) : un fichier absent, illisible ou qui
    porte un réglage hors plage retombe sur l'environnement — une borne mal
    réglée ne doit pas couper tout net ni laisser passer tout. L'écriture,
    elle, refuse (``Registre.enregistrer``) : un réglage incomplet ne se
    range pas sous prétexte de le lire mal.
    """
    if not isinstance(reglage, dict):
        return None
    niveau = reglage.get("niveau")
    if niveau in NIVEAUX:
        return NIVEAUX[niveau]
    if niveau == NIVEAU_PERSONNALISE:
        mcp, sous_agent = reglage.get("mcp"), reglage.get("sous_agent")
        for borne in (mcp, sous_agent):
            if isinstance(borne, bool) or not isinstance(borne, int) \
                    or not BORNE_MIN <= borne <= BORNE_MAX:
                return None
        return (mcp, sous_agent)
    return None


class Registre:
    """Le réglage des bornes, rangé dans ``<dossier_donnees>/bornes.json``."""

    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    def lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(donnees, dict):
            return {}
        return donnees

    def enregistrer(self, changements: dict) -> dict:
        """Valide puis écrit le réglage, atomiquement et en 600.

        Un niveau fixe se suffit ; Personnalisé exige les deux bornes, chacune
        dans la plage. Hors plage, niveau ou champ inconnu : ``ReglageRefuse``,
        et rien n'est écrit.
        """
        if not isinstance(changements, dict):
            raise ReglageRefuse("un objet {niveau, mcp?, sous_agent?} est attendu.")
        inconnus = sorted(set(changements) - {"niveau", "mcp", "sous_agent"})
        if inconnus:
            raise ReglageRefuse(f"réglage inconnu : {', '.join(inconnus)}.")
        niveau = changements.get("niveau")
        if niveau not in NIVEAUX and niveau != NIVEAU_PERSONNALISE:
            raise ReglageRefuse(
                "niveau attendu : serré, normal, large ou personnalisé.")
        propres: dict = {"niveau": niveau}
        if niveau == NIVEAU_PERSONNALISE:
            for champ in ("mcp", "sous_agent"):
                borne = changements.get(champ)
                if isinstance(borne, bool) or not isinstance(borne, int) \
                        or not BORNE_MIN <= borne <= BORNE_MAX:
                    raise ReglageRefuse(
                        f"{champ} : un nombre entre {BORNE_MIN} et {BORNE_MAX} est attendu.")
                propres[champ] = borne
        with self._verrou:
            dossier = os.path.dirname(self.chemin)
            os.makedirs(dossier, exist_ok=True)
            descripteur, temporaire = tempfile.mkstemp(
                dir=dossier, prefix=".bornes.", suffix=".tmp")
            try:
                with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                    json.dump(propres, f, ensure_ascii=False, indent=2)
                os.replace(temporaire, self.chemin)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.unlink(temporaire)
                raise
        return propres


#: Les bornes en service, figées par ``activer`` au début du tour — ou ``None``
#: avant le premier tour : l'environnement se relit alors à l'usage.
_reglage: tuple[int, int] | None = None
# Le réglage du tour, propre à son fil : un tour concurrent qui s'active
# ne change pas les bornes d'un tour déjà commencé. `_reglage` (le dernier
# activé) ne sert qu'à un fil sans tour à lui.
_du_tour = threading.local()


def activer(dossier_donnees: str) -> None:
    """Lit le réglage **une fois**, au début du tour.

    Une coupe au milieu d'un tour laisserait la conversation moitié bornée,
    moitié non : les bornes en service ne bougent plus jusqu'au tour suivant,
    même si le fichier change dessous.
    """
    global _reglage
    regle = valeurs(Registre(dossier_donnees).lire())
    if regle is None:
        regle = (_limite(_VAR_MCP, LIMITE_MCP_DEFAUT),
                 _limite(_VAR_SOUS_AGENT, LIMITE_SOUS_AGENT_DEFAUT))
    _du_tour.reglage = regle
    _reglage = regle


def desactiver() -> None:
    """Rend la lecture à l'environnement (pour les tests, entre deux tours)."""
    global _reglage
    _reglage = None
    _du_tour.reglage = None


def _en_service() -> tuple[int, int] | None:
    return getattr(_du_tour, "reglage", None) or _reglage


def limite_mcp() -> int:
    """La borne d'un résultat MCP, en service."""
    reglage = _en_service()
    if reglage is not None:
        return reglage[0]
    return _limite(_VAR_MCP, LIMITE_MCP_DEFAUT)


def limite_sous_agent() -> int:
    """La borne d'un compte rendu de sous-agent, en service."""
    reglage = _en_service()
    if reglage is not None:
        return reglage[1]
    return _limite(_VAR_SOUS_AGENT, LIMITE_SOUS_AGENT_DEFAUT)


def decrire(registre: Registre) -> dict:
    """Ce que l'écran doit dire : le niveau, les bornes en service, la source."""
    regle = registre.lire()
    actif = valeurs(regle)
    return {
        "niveau": regle.get("niveau") if isinstance(regle, dict) else None,
        "mcp": actif[0] if actif is not None else _limite(_VAR_MCP, LIMITE_MCP_DEFAUT),
        "sous_agent": actif[1] if actif is not None else _limite(_VAR_SOUS_AGENT, LIMITE_SOUS_AGENT_DEFAUT),
        "source": "fichier" if actif is not None else "environnement",
        "niveaux": {nom: list(bornes) for nom, bornes in NIVEAUX.items()},
        "borne_min": BORNE_MIN,
        "borne_max": BORNE_MAX,
    }


def _limite(var: str, defaut: int) -> int:
    """Litre une borne : la valeur de l'environnement, sinon le défaut.

    Une valeur vide, nulle, négative ou illisible retombe sur le défaut — une
    borne mal réglée ne doit pas couper tout net ni, à l'inverse, laisser passer
    tout.
    """
    brut = os.environ.get(var, "").strip()
    if not brut:
        return defaut
    try:
        valeur = int(brut)
    except ValueError:
        return defaut
    return valeur if valeur > 0 else defaut


def tronquer(texte: str, limite: int, note: str) -> str:
    """Borne la taille de ``texte`` à ``limite`` caractères.

    Sous la borne, le texte est renvoyé **inchangé** (une coupe, c'est une
    perte). Au-delà : **tête 3/4 + queue 1/4** de la borne, avec entre les
    deux une mention du nombre de caractères tronqués et de l'indice d'action
    ``note`` (ex. « relancer l'outil avec un filtre ou relire la source »).

    La tête garde le début (le plus informatif d'un résultat), la queue garde
    la fin (conclusion, chiffres) ; la mention dit combien a disparu et quoi
    faire pour le récupérer.
    """
    if len(texte) <= limite:
        return texte
    tete = limite * 3 // 4
    queue = limite - tete
    tronques = len(texte) - tete - queue
    return f"{texte[:tete]}\n… {tronques} car. tronqués — {note} …\n{texte[-queue:]}"
