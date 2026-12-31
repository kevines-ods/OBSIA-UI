"""Le gestionnaire HTTP, découpé par domaine.

Une seule classe en sort : `Gestionnaire`, qui assemble les mixins d'un domaine
chacun et reste le seul gestionnaire du serveur. Les tables de `routage` nomment
ses méthodes ; ses dépendances se lisent par `self.deps`.

Étape 5 du découpage de `server.py` (P1).
"""
from http.server import BaseHTTPRequestHandler

from .socle import SocleMixin
from .statique import StatiqueMixin
from .sessions import SessionsMixin
from .bornes import BornesMixin
from .versions import VersionsMixin
from .agents import AgentsMixin
from .mcp import McpMixin
from .terminal import TerminalMixin
from .chantiers import ChantiersMixin
from .commandes import CommandesMixin
from .projets import ProjetsMixin
from .messages import MessagesMixin
from .demandes import DemandesMixin
from .relais import RelaisMixin
from .mise_a_jour import MiseAJourMixin
from .tests import TestsMixin


class Gestionnaire(
    SocleMixin,
    StatiqueMixin,
    SessionsMixin,
    BornesMixin,
    VersionsMixin,
    AgentsMixin,
    McpMixin,
    TerminalMixin,
    ChantiersMixin,
    CommandesMixin,
    ProjetsMixin,
    MessagesMixin,
    DemandesMixin,
    RelaisMixin,
    MiseAJourMixin,
    TestsMixin,
    BaseHTTPRequestHandler,
):
    """Le gestionnaire HTTP du serveur : un domaine par mixin."""
