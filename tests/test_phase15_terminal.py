"""Phase 15 — le terminal (US-16).

Ce que cette suite doit prouver, et pas seulement affirmer :

  1. **Le shell dit ce qu'on lui demande de dire.** Un vrai `/bin/sh` dans un
     vrai pseudo-terminal, pas un faux : c'est le seul moyen de savoir que le
     pty est branché.
  2. **Le curseur ne rejoue rien.** Deux lectures au même curseur ne rendent
     pas les mêmes octets deux fois — sinon la page rediffuserait l'écran à
     chaque reprise du flux.
  3. **Le tampon est borné, et il le dit.** Une commande bavarde ne fait pas
     grossir la mémoire du serveur sans limite, et le lecteur qui arrive trop
     tard reçoit `perdu` au lieu d'un fil repris au milieu d'un mot.
  4. **La fermeture est certaine.** `fermer()` tue le shell *et* son enfant qui
     traîne, ne lève rien la seconde fois, et refuse toute écriture ensuite.
  5. **La taille annoncée arrive au shell** : `stty size` la relit.

Ce que cette suite ne prouve pas, et qui n'appartient pas à ce module : qui a
le droit d'ouvrir un terminal (le jeton de l'interface), et ce que la page en
fait (aucun terminal n'est encore branché au transport — il n'est pas tranché).

Usage : python3 tests/test_phase15_terminal.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from obsia_ui import terminal  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def preciser(condition, detail):
    """Le détail ne s'affiche que si ça cloche : au vert, il n'apprend rien."""
    return "" if condition else detail


def attendre_texte(term, depuis, attendu, delai=10.0):
    """Lit jusqu'à voir `attendu` dans ce qui sort, et rend (tout lu, curseur).

    Le shell est un vrai processus : il faut lui laisser le temps de répondre.
    L'attente est bornée, et le détail de l'échec dira ce qui est sorti.
    """
    fin = time.time() + delai
    morceaux = b""
    curseur = depuis
    while time.time() < fin:
        tranche = term.lire(curseur)
        morceaux += tranche.octets
        curseur = tranche.curseur
        if attendu in morceaux:
            return morceaux, curseur
        time.sleep(0.02)
    return morceaux, curseur


def attendre_mort(term, delai=10.0):
    fin = time.time() + delai
    while time.time() < fin:
        if not term.vivant:
            return True
        time.sleep(0.02)
    return False


def processus_vivant(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:  # pragma: no cover - il existe, on n'a pas le droit de le sonder
        return True
    return True


def main():
    ouverts = []

    def ouvrir(**options):
        term = terminal.Terminal(shell="/bin/sh", **options)
        ouverts.append(term)
        return term

    try:
        # -- 1. le shell répond -------------------------------------------
        term = ouvrir()
        term.ecrire(b"echo marque-bleue\n")
        sortie, curseur = attendre_texte(term, 0, b"marque-bleue")
        verifier(
            "un vrai shell rend ce qu'on lui demande de dire",
            b"marque-bleue" in sortie,
            preciser(b"marque-bleue" in sortie, f"vu : {sortie[-120:]!r}"),
        )

        # -- 2. le curseur ne rejoue rien ---------------------------------
        seconde = term.lire(curseur)
        verifier(
            "deux lectures au même curseur ne rendent pas deux fois les mêmes octets",
            seconde.octets == b"" and seconde.curseur == curseur,
            preciser(seconde.octets == b"", f"relu : {seconde.octets!r}"),
        )

        term.ecrire(b"echo apres\n")
        suite, curseur = attendre_texte(term, curseur, b"apres")
        verifier(
            "la lecture suivante ne rend que ce qui est arrivé depuis",
            b"apres" in suite and b"marque-bleue" not in suite,
            preciser(b"marque-bleue" not in suite, f"vu : {suite!r}"),
        )

        # -- 3. le tampon est borné, et le dit ----------------------------
        borne = ouvrir(tampon=256)
        borne.ecrire(b"seq 1 400\n")
        borne.ecrire(b"echo fin\n")
        attendre_texte(borne, 0, b"fin")
        tard = borne.lire(0)
        verifier(
            "le tampon ne garde pas plus que sa borne",
            len(tard.octets) <= 256,
            preciser(len(tard.octets) <= 256, f"{len(tard.octets)} octets gardés pour une borne à 256"),
        )
        verifier(
            "un lecteur en retard l'apprend au lieu de reprendre au milieu",
            tard.perdu is True,
            preciser(tard.perdu is True, "le tampon a été dépassé, le lecteur n'a pas été prévenu"),
        )
        frais = borne.lire(tard.curseur)
        verifier(
            "un lecteur à jour n'est pas dit en retard",
            frais.perdu is False,
            preciser(frais.perdu is False, "un curseur à la fin du flux a été signalé comme perdu"),
        )

        # -- 4. la taille annoncée arrive au shell ------------------------
        mesure = ouvrir(lignes=31, colonnes=97)
        mesure.ecrire(b"stty size\n")
        taille, _ = attendre_texte(mesure, 0, b"31 97")
        verifier(
            "le shell voit la taille annoncée",
            b"31 97" in taille,
            preciser(b"31 97" in taille, f"stty size a répondu {taille[-60:]!r}"),
        )

        # -- 5. fermer tue le shell et son enfant qui traîne --------------
        a_tuer = ouvrir()
        # Le shell ignore SIGHUP et ne relit plus jamais son entrée : SIGHUP
        # seul le laisserait tourner indéfiniment. C'est cette impasse-là que
        # le second signal doit dénouer — et sans elle, ce contrôle passerait
        # même si `fermer` ne faisait que la moitié du travail.
        a_tuer.ecrire(b"trap '' HUP; while :; do sleep 0.2; done\n")
        time.sleep(0.2)
        pid = a_tuer.pid
        a_tuer.fermer()
        verifier(
            "fermer arrête le terminal",
            a_tuer.vivant is False,
            preciser(a_tuer.vivant is False, "le terminal se dit encore vivant après fermeture"),
        )
        verifier(
            "fermer ne laisse pas le processus derrière",
            processus_vivant(pid) is False,
            preciser(processus_vivant(pid) is False, f"le processus {pid} existe encore"),
        )
        # Nettoyage de sécurité : si ce contrôle est rouge, le shell a survécu
        # exprès pour le prouver — il ne doit pas rester à tourner après la suite.
        try:
            os.killpg(pid, 9)
        except (ProcessLookupError, PermissionError):
            pass

        detail = ""
        try:
            a_tuer.fermer()
            double = True
        except Exception as exc:  # noqa: BLE001 - c'est exactement ce qu'on veut interdire
            double = False
            detail = repr(exc)
        verifier(
            "fermer deux fois ne lève rien",
            double,
            preciser(double, detail),
        )

        try:
            a_tuer.ecrire(b"ls\n")
            refuse = False
        except terminal.TerminalFerme:
            refuse = True
        verifier(
            "écrire dans un terminal fermé est refusé, pas ignoré",
            refuse,
            preciser(refuse, "l'écriture dans un terminal fermé n'a pas été refusée"),
        )

        # -- 6. le code de sortie du shell est conservé -------------------
        fini = ouvrir()
        fini.ecrire(b"exit 3\n")
        termine = attendre_mort(fini)
        verifier(
            "un shell qui sort est vu comme terminé",
            termine,
            preciser(termine, "le shell n'a pas été vu mort après `exit`"),
        )
        verifier(
            "le code de sortie du shell est conservé",
            fini.code_sortie == 3,
            preciser(fini.code_sortie == 3, f"code rendu : {fini.code_sortie!r}"),
        )

        try:
            fini.ecrire(b"ls\n")
            refuse = False
        except terminal.TerminalFerme:
            refuse = True
        verifier(
            "écrire dans un shell terminé est refusé, pas ignoré",
            refuse,
            preciser(refuse, "l'écriture dans un shell mort n'a pas été refusée"),
        )

        # -- 7. on n'écrit pas du texte -----------------------------------
        term.ecrire(b"true\n")
        try:
            term.ecrire("des frappes en texte")
            leve = False
        except TypeError:
            leve = True
        verifier(
            "écrire une chaîne de texte est refusé : l'encodage est celui de la page",
            leve,
            preciser(leve, "une chaîne a été acceptée là où on attend des octets"),
        )
    finally:
        for term in ouverts:
            try:
                term.fermer()
            except Exception as exc:  # noqa: BLE001 - un nettoyage qui lève masquerait l'échec réel
                print(f"[note] fermeture de secours : {exc!r}")

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nToutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
