"""Faire tourner un shell dans un pseudo-terminal (phase 15, US-16).

Ce module ne connaît ni HTTP ni HTML : il ouvre un shell, lui écrit des octets,
rend ceux qu'il a produits, et le ferme quand on le lui demande. Le transport
retenu ne fait que l'appeler : la sortie descend le flux déjà là (SSE), les
frappes montent par POST.

Quatre invariants, et ils sont le sujet :

  1. **La sortie ne se perd pas en silence.** Le tampon garde les derniers
     octets produits ; un lecteur qui arrive trop tard l'apprend (`perdu`) au
     lieu de reprendre le fil au milieu d'un mot en croyant n'avoir rien raté.
  2. **Le tampon est borné.** Une commande bavarde (`yes`, `journalctl -f`) ne
     fait pas grossir la mémoire du serveur sans limite : à la borne, le plus
     ancien cède la place, et le dire est justement ce que fait `perdu`.
  3. **La fermeture est certaine.** `fermer()` tue le shell *et* ses enfants, et
     l'est deux fois : rappeler `fermer()` ne lève rien, ne laisse aucun
     orphelin, et ne rend pas un shell vivant par erreur.
  4. **Le shell naît avec les signaux qu'il doit recevoir.** Il n'hérite pas du
     silence de son père : si l'interface tourne avec `SIGINT` ignoré, le `^C`
     de l'utilisateur doit malgré tout interrompre ce qu'il lance.

Ce que ce module ne fait pas : il ne décide pas qui a le droit d'ouvrir un
terminal (c'est le jeton de l'interface), il n'élève aucun droit (jamais de
`sudo`), et il ne garde aucun shell sans propriétaire — il n'y a pas de ramasse
miettes ici, c'est la route qui ferme.
"""

import errno
import os
import select
import signal
import struct
import threading
import time

try:
    # POSIX seulement : un pty, ses réglages de ligne, le verrou de descripteur.
    import fcntl
    import pty
    import termios
except ImportError:  # Windows : pas de pty — le terminal se refuse nommé (Terminal.__init__)
    fcntl = None
    pty = None
    termios = None

#: Ce que le tampon garde de la sortie, en octets. Au-delà, le plus ancien cède.
TAILLE_TAMPON = 64 * 1024

#: Ce qu'on lit du pseudo-terminal à chaque tour.
TAILLE_LECTURE = 4096

#: Ce qu'on attend avant de renoncer à tuer un shell récalcitrant, en secondes.
DELAI_ARRET = 2.0

LIGNES_PAR_DEFAUT = 24
COLONNES_PAR_DEFAUT = 80

#: Ce qu'un pty encode d'une taille : `struct` `"HHHH"`, quatre entiers non
#: signés de 16 bits. Au-delà, le pack lève — donc la borne n'est pas un confort,
#: c'est la limite du transport. La route la nomme ; ce module ne la dépasse pas.
TAILLE_MAX = 65535


class TerminalFerme(Exception):
    """On a demandé à un terminal déjà fermé d'écrire : c'est un refus, pas un silence."""


class TerminalIndisponible(Exception):
    """Le terminal demande un pty : il n'y en a pas sous Windows — un refus
    nommé, pas une commande introuvable."""


class Sortie:
    """Ce qui est sorti du terminal depuis un curseur, et ce qu'on a manqué."""

    __slots__ = ("octets", "curseur", "perdu")

    def __init__(self, octets: bytes, curseur: int, perdu: bool) -> None:
        self.octets = octets
        self.curseur = curseur
        self.perdu = perdu


class Terminal:
    """Un shell dans un pseudo-terminal, et la sortie qu'il a produite.

    Un objet = un shell = un lecteur. Le curseur rendu par `lire` se repasse à
    l'appel suivant : c'est ce qui évite de renvoyer deux fois les mêmes octets
    quand la page redemande, et ce qui permet de reprendre après une coupure du
    flux sans rediffuser tout l'écran.
    """

    def __init__(
        self,
        shell: str | None = None,
        lignes: int = LIGNES_PAR_DEFAUT,
        colonnes: int = COLONNES_PAR_DEFAUT,
        tampon: int = TAILLE_TAMPON,
    ) -> None:
        if pty is None:
            raise TerminalIndisponible(
                "le terminal demande un pseudo-terminal (pty) : absent sous Windows — "
                "the terminal needs a pseudo-terminal (pty): absent on Windows")
        self._shell = shell or os.environ.get("SHELL") or "/bin/sh"
        self._tampon_max = max(int(tampon), 1)
        self._verrou = threading.Lock()
        self._tampon = bytearray()
        self._premier = 0        # rang du plus ancien octet encore gardé
        self._curseur = 0        # nombre d'octets produits depuis l'ouverture
        self._vivant = True
        self._code: int | None = None
        self._ferme = False

        pid, maitre = pty.fork()
        if pid == 0:  # dans l'enfant : ses entrées et sorties sont le pseudo-terminal
            try:
                # Un shell hérite des dispositions de signaux de son père. Une
                # interface lancée avec `SIGINT` ignoré — ce que fait un
                # `nohup … &` dans un shell non interactif — donnerait un shell,
                # puis des commandes, qui ignorent `^C` : le terminal semblerait
                # cassé sans le moindre message. On rend donc au shell les
                # signaux qu'un terminal doit lui laisser.
                for numero in (signal.SIGHUP, signal.SIGINT, signal.SIGQUIT):
                    signal.signal(numero, signal.SIG_DFL)
                # `-i` a été essayé puis retiré : bash comme dash se savent déjà
                # interactifs quand leur entrée est un terminal (`$-` vaut
                # `himBHs` dans les deux cas), et le contrôle des tâches suit.
                # Sans les réglages de l'interface (`OBSIA_UI_*`, dont des clés) :
                # un shell reste ouvert longtemps, et son environnement se lit
                # dans `/proc` par tout processus du même utilisateur.
                env = {k: v for k, v in os.environ.items() if not k.startswith("OBSIA_UI_")}
                os.execvpe(self._shell, [os.path.basename(self._shell)], env)
            finally:  # exec a échoué : on sort sans dérouler les gestes du parent
                os._exit(127)

        self._pid = pid
        self._fd = maitre
        self.redimensionner(lignes, colonnes)
        self._fil = threading.Thread(target=self._pomper, name=f"terminal-{pid}", daemon=True)
        self._fil.start()

    # -- ce que la route appelle -------------------------------------------

    @property
    def pid(self) -> int:
        return self._pid

    @property
    def vivant(self) -> bool:
        """Le shell tourne-t-il encore ? Faux dès que son dernier enfant est mort."""
        with self._verrou:
            return self._vivant

    @property
    def code_sortie(self) -> int | None:
        """Le code rendu par le shell, ou None tant qu'il tourne (ou s'il a été tué)."""
        with self._verrou:
            return self._code

    @property
    def curseur(self) -> int:
        """Rang du prochain octet à produire : repassez-le à `lire`."""
        with self._verrou:
            return self._curseur

    def lire(self, depuis: int | None = None) -> Sortie:
        """Les octets produits depuis `depuis` (par défaut, depuis la dernière lecture).

        `perdu` est vrai quand le curseur demandé est antérieur à ce que le
        tampon garde encore : la page doit alors le dire, pas faire comme si le
        début de la sortie avait existé.
        """
        with self._verrou:
            if depuis is None:
                depuis = self._curseur
            depuis = max(int(depuis), 0)
            perdu = depuis < self._premier
            debut = max(depuis, self._premier)
            octets = bytes(self._tampon[debut - self._premier:])
            return Sortie(octets, self._curseur, perdu)

    def ecrire(self, donnees: bytes) -> None:
        """Envoie des octets au shell — des frappes, telles quelles."""
        if isinstance(donnees, str):
            raise TypeError("on écrit des octets, pas du texte : l'encodage est l'affaire de la page")
        if not self.vivant:
            raise TerminalFerme("le shell est terminé : plus rien ne lui sera écrit")
        with self._verrou:
            if self._ferme:
                raise TerminalFerme("le terminal est fermé")
            descripteur = self._fd
        try:
            os.write(descripteur, donnees)
        except OSError as exc:
            raise TerminalFerme(f"le terminal n'accepte plus d'écriture ({exc.strerror})") from exc

    def redimensionner(self, lignes: int, colonnes: int) -> None:
        """Annonce une nouvelle taille au shell (SIGWINCH), comme un vrai terminal.

        Les valeurs sont ramenées dans ce qu'un pty encode : sous 1 une taille
        n'a pas de sens, au-dessus de `TAILLE_MAX` le `struct.pack` lèverait, et
        une exception d'ici remonterait en 500. Refuser avec un nom est le rôle
        de la route, qui voit le client ; ce module, lui, ne lève pas.
        """
        lignes = min(max(int(lignes), 1), TAILLE_MAX)
        colonnes = min(max(int(colonnes), 1), TAILLE_MAX)
        taille = struct.pack("HHHH", lignes, colonnes, 0, 0)
        try:
            fcntl.ioctl(self._fd, termios.TIOCSWINSZ, taille)
        except OSError:
            return  # un terminal mort n'a plus de taille : ce n'est pas une erreur à lever

    def fermer(self) -> None:
        """Tue le shell et ses enfants, ferme le pseudo-terminal, attend le fil.

        Idempotent : le second appel ne fait rien et ne lève rien.
        """
        with self._verrou:
            if self._ferme:
                return
            self._ferme = True
            descripteur, pid = self._fd, self._pid

        try:
            os.killpg(pid, signal.SIGHUP)
        except (ProcessLookupError, PermissionError):
            pass

        # Fermer le maître décroche le fil de lecture, qui sort de `select`.
        try:
            os.close(descripteur)
        except OSError:
            pass

        # Le shell a pu ignorer SIGHUP (nohup, un fils qui traîne) : on insiste.
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

        self._fil.join(timeout=DELAI_ARRET)
        # Le code, s'il vient d'être ramassé (un `exit` juste avant « Fermer »),
        # est gardé : même règle que la sortie naturelle — jamais mort en jetant
        # un code qu'on tient (relecture de la PR #66).
        code = self._recolter(DELAI_ARRET)
        with self._verrou:
            if code is not None and self._code is None:
                self._code = code
            # Le terminal est fermé de notre côté : qu'on ait réussi à tuer le
            # shell ou non, il n'est plus utilisable, et le dire vivant serait
            # mentir à la route qui s'apprête à rendre la main.
            self._vivant = False

    # -- ce qui se passe derrière ------------------------------------------

    def _pomper(self) -> None:
        """Lit le pseudo-terminal jusqu'à ce qu'il se taise, et note le code du shell."""
        while True:
            try:
                pret, _, _ = select.select([self._fd], [], [], 0.1)
            except (OSError, ValueError):
                break  # le descripteur a été fermé sous nos pieds
            if not pret:
                if not self.vivant:
                    # Le shell est sorti et plus rien n'est prêt : ce silence est
                    # définitif. Un petit-fils qui garderait le pty ne dirait
                    # plus rien à personne — le tiroir a déjà annoncé la fin.
                    break
                # Linux ne rend EIO que quand *le dernier* enfant du pty est
                # mort. Un `sleep 30 &` laissé derrière soi garde la trace
                # ouverte, donc le silence peut durer : c'est le shell lui-même
                # qu'il faut sonder, pas la trace.
                self._noter_sortie_du_shell()
                continue
            try:
                morceau = os.read(self._fd, TAILLE_LECTURE)
            except OSError as exc:
                # Linux rend EIO quand le dernier enfant du terminal est mort.
                if exc.errno == errno.EIO:
                    break
                if not self.vivant:
                    break
                continue
            if not morceau:
                break
            self._ajouter(morceau)

        # Le code d'abord, puis « mort », sous le même verrou : dans l'autre
        # ordre, un lecteur pouvait voir le shell mort sans son code (constaté
        # sous charge : `code_sortie` à None juste après `vivant` faux).
        code = self._recolter(DELAI_ARRET)
        with self._verrou:
            if code is not None:
                self._code = code
            self._vivant = False

    def _recolter(self, delai: float) -> int | None:
        """Attend la fin du shell, bornée, et rend son code — ou None s'il traîne.

        Jamais d'attente infinie : un `waitpid` bloquant ferait pendre la requête
        HTTP qui a demandé la fermeture, et un fil de lecture bloqué ne
        s'arrêterait plus. Un shell tué depuis longtemps rend ChildProcessError,
        qui n'est pas une erreur ici : il est simplement déjà ramassé.
        """
        fin = time.monotonic() + delai
        while True:
            try:
                pid, statut = os.waitpid(self._pid, os.WNOHANG)
            except ChildProcessError:
                return None
            if pid:
                return os.waitstatus_to_exitcode(statut)
            if time.monotonic() >= fin:
                return None
            time.sleep(0.02)

    def _noter_sortie_du_shell(self) -> None:
        """Note la sortie du shell dès qu'elle est là, sans attendre l'EIO.

        Rien à faire dans le cas courant : le pty se tait et `lire` rend EIO.
        Mais un enfant laissé derrière soi (`sleep 30 &`) garde la trace
        ouverte, et l'EIO ne viendrait qu'à sa mort — un shell sorti resterait
        alors un zombie sous un terminal qui se dit vivant. `delai=0` : on ne
        fait que regarder, jamais attendre, puisque la boucle appelle ceci à
        chaque tour où rien n'est prêt.
        """
        code = self._recolter(0)
        if code is None:
            return
        with self._verrou:
            self._code = code
            self._vivant = False

    def _ajouter(self, morceau: bytes) -> None:
        with self._verrou:
            self._tampon.extend(morceau)
            self._curseur += len(morceau)
            surplus = len(self._tampon) - self._tampon_max
            if surplus > 0:
                del self._tampon[:surplus]
                self._premier += surplus


class Registre:
    """Le terminal **de l'interface** — un seul, rouvert quand il est mort.

    Un seul, volontairement. Deux terminaux ouverts, ce serait deux shells
    qu'on oublie de fermer : une page qu'on recharge trois fois laisserait
    trois shells à tourner sur la machine d'hébergement, et personne pour les compter. Ici, une
    seconde ouverture rend **le même** terminal, et le nombre de shells est
    borné par construction : zéro ou un.

    Conséquence assumée : deux appareils qui ouvrent le terminal en même temps
    partagent le même shell. C'est « mon terminal », pas « un terminal par
    onglet » — et c'est écrit dans le README.
    """

    def __init__(self, fabrique=Terminal) -> None:
        self._verrou = threading.Lock()
        self._fabrique = fabrique
        self._terminal: Terminal | None = None

    @property
    def courant(self) -> "Terminal | None":
        """Le terminal de l'interface, mort ou vivant, ou None s'il n'y en a jamais eu."""
        with self._verrou:
            return self._terminal

    def ouvrir(self) -> "tuple[Terminal, bool]":
        """Ouvre le terminal, ou rend celui qui tourne déjà. Dit s'il est nouveau."""
        with self._verrou:
            if self._terminal is not None and self._terminal.vivant:
                return self._terminal, False
            if self._terminal is not None:
                self._terminal.fermer()
                self._terminal = None
            self._terminal = self._fabrique()
            return self._terminal, True

    def fermer(self) -> bool:
        """Ferme le terminal s'il y en a un. Dit si quelque chose a été fermé."""
        with self._verrou:
            terminal, self._terminal = self._terminal, None
        if terminal is None:
            return False
        terminal.fermer()
        return True
