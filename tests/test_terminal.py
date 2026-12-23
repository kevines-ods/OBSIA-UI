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
  5. **Un Ctrl+C interrompt vraiment** la commande qui tourne, et ne se contente
     pas de rendre l'invite en laissant la commande derrière — y compris quand
     l'interface elle-même a été lancée avec `SIGINT` ignoré.
  6. **La taille annoncée arrive au shell** : `stty size` la relit. Et une valeur
     qu'un pty n'encode pas sur 16 bits ne fait pas lever le module — c'est un
     refus à nommer côté route, pas une exception qui remonte.

Ce que cette suite ne prouve pas, et qui n'appartient pas à ce module : qui a
le droit d'ouvrir un terminal (le jeton de l'interface — c'est
`tests/test_terminal_routes.py`), et ce que la page en fait (c'est
`tests/ecran_terminal.mjs` pour l'écran, et Chromium pour le reste).

Usage : python3 tests/test_terminal.py
"""

import os
import signal
import sys
import threading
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


def attendre_reponse(term, depuis, attendu, delai=10.0):
    """Comme `attendre_texte`, mais jusqu'à l'invite qui suit la réponse.

    Le pseudo-terminal écho la frappe, et l'invite arrive après la réponse :
    s'arrêter plus tôt laisse des octets en route, que la lecture suivante
    ramasse (CI du 2026-12-22)."""
    fin = time.time() + delai
    morceaux, curseur = b"", depuis
    while time.time() < fin:
        tranche = term.lire(curseur)
        morceaux += tranche.octets
        curseur = tranche.curseur
        _, vu, apres = morceaux.partition(attendu + b"\r\n")
        if vu and (b"$ " in apres or b"# " in apres):
            break
        time.sleep(0.02)
    return morceaux, curseur


def attendre_perdu(term, depuis, delai=10.0):
    """Attend qu'un lecteur resté à `depuis` soit dit **en retard**.

    On n'attend pas une chaîne, on attend la condition que le test affirme :
    le pty écho la commande, donc toute chaîne qu'on taperait apparaîtrait
    avant la sortie qu'elle est censée annoncer. L'attente est bornée, et la
    dernière lecture est rendue telle quelle — c'est à l'appelant de dire
    l'échec, avec les octets reçus.
    """
    fin = time.time() + delai
    lecture = term.lire(depuis)
    while time.time() < fin and not lecture.perdu:
        time.sleep(0.02)
        lecture = term.lire(depuis)
    return lecture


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


def fil_de_lecture_vivant(pid):
    """Le fil de lecture porte le pid du shell dans son nom : on le voit de loin."""
    return any(t.name == f"terminal-{pid}" and t.is_alive() for t in threading.enumerate())


def attendre_fil_eteint(pid, delai=2.0):
    fin = time.time() + delai
    while time.time() < fin:
        if not fil_de_lecture_vivant(pid):
            return True
        time.sleep(0.05)
    return not fil_de_lecture_vivant(pid)


def main():
    ouverts = []

    def ouvrir(**options):
        term = terminal.Terminal(shell="/bin/sh", **options)
        ouverts.append(term)
        return term

    try:
        # -- 1. le shell répond -------------------------------------------
        term = ouvrir()
        # La frappe ne contient pas « marque-bleue » : seule la réponse le dit.
        term.ecrire(b"printf 'marque-%s\\n' bleue\n")
        sortie, curseur = attendre_reponse(term, 0, b"marque-bleue")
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
        # On n'attend **pas** la chaîne « fin » : le pseudo-terminal écho la
        # commande tapée, donc « fin » apparaît avant que `seq` ait rendu quoi
        # que ce soit, et la suite passait ou tombait selon l'ordre d'arrivée —
        # rouge par intermittence sur `main`, jamais sur une machine rapide. On
        # attend donc ce que le test veut observer : que le tampon ait dépassé
        # le curseur du lecteur resté au début.
        tard = attendre_perdu(borne, 0)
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

        # -- 4bis. une taille hors bornes ne fait pas lever le module ------
        # La route refuse avec un nom (c'est son rôle de porte) ; le module, lui,
        # ne doit jamais laisser remonter un `struct.error` : `HHHH` n'encode que
        # 16 bits, et une exception qui remonte d'ici est une 500, pas un refus.
        hors = ouvrir(lignes=5, colonnes=5)
        try:
            hors.redimensionner(70000, 70000)
            pack = True
            detail = ""
        except Exception as exc:  # noqa: BLE001 - c'est exactement ce qu'on interdit
            pack = False
            detail = repr(exc)
        verifier(
            "une taille plus grande que 16 bits ne fait pas lever le module",
            pack,
            preciser(pack, detail),
        )

        # -- 5. un Ctrl+C interrompt vraiment ce qui tourne ----------------
        # Ce contrôle naît d'une fausse piste, et c'est sa raison d'être : dans
        # Chromium, un `^C` envoyé juste après le lancement rendait bien l'invite
        # au shell **sans** interrompre la commande, qui survivait orpheline. Le
        # coupable n'était pas le module mais la course d'un `^C` arrivé avant
        # que la commande n'ait pris le premier plan — un vrai terminal connaît
        # la même. D'où ce contrôle : on laisse la commande démarrer pour de bon,
        # et on exige le code de sortie `130` (128 + SIGINT), qui ne peut
        # apparaître que si l'interruption a réellement atteint la commande.
        interrompu = ouvrir()
        interrompu.ecrire(b"sleep 20\n")
        time.sleep(0.5)
        interrompu.ecrire(b"\x03")
        time.sleep(0.3)
        interrompu.ecrire(b"echo code=$?\n")
        retour, _ = attendre_texte(interrompu, 0, b"code=130")
        verifier(
            "un Ctrl+C interrompt la commande qui tourne",
            b"code=130" in retour,
            preciser(b"code=130" in retour, f"le shell a rendu la main sans interrompre : {retour[-160:]!r}"),
        )

        # -- 6. un shell ne naît pas avec les signaux ignorés -------------
        # Trouvé dans Chromium, et invisible partout ailleurs : l'interface
        # tournait lancée par un `nohup … &`, qui met `SIGINT` à ignorer. Le
        # shell héritait de ce silence, ses commandes aussi, et le `^C` de
        # l'utilisateur ne faisait rien *sans le dire* — un terminal qui n'a l'air
        # cassé que pour celui qui s'en sert, c'est-à-dire toujours trop tard.
        # On reproduit exactement la condition : le test s'ignore lui-même
        # `SIGINT` le temps d'ouvrir un shell.
        ancien_sigint = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            herite = ouvrir()
            herite.ecrire(b"sleep 20\n")
            time.sleep(0.5)
            herite.ecrire(b"\x03")
            time.sleep(0.3)
            herite.ecrire(b"echo herite=$?\n")
            retour, _ = attendre_texte(herite, 0, b"herite=130")
            verifier(
                "un SIGINT hérité n'est pas transmis au shell",
                b"herite=130" in retour,
                preciser(b"herite=130" in retour, f"le shell a hérité du silence : {retour[-160:]!r}"),
            )
        finally:
            signal.signal(signal.SIGINT, ancien_sigint)

        # -- 7. fermer tue le shell et son enfant qui traîne --------------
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

        # -- 8. le code de sortie du shell est conservé -------------------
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

        # -- 8ter. jamais « mort » sans son code, même sous charge ----------
        # La récolte du code est ralentie exprès : avant le correctif, le
        # terminal se disait mort AVANT d'avoir rangé le code, et un lecteur
        # tombant entre les deux lisait None (vu sous charge, 2 fois sur 3).
        class RecolteLente(terminal.Terminal):
            def _recolter(self, delai):
                time.sleep(0.3)
                return super()._recolter(delai)

        lent = RecolteLente(shell="/bin/sh")
        ouverts.append(lent)
        lent.ecrire(b"exit 4\n")
        vus_sans_code = 0
        fin = time.time() + 10
        while time.time() < fin and lent.vivant:
            time.sleep(0.005)
        if not lent.vivant and lent.code_sortie is None:
            vus_sans_code += 1
        verifier(
            "le shell n'est jamais vu mort sans son code de sortie, même quand la récolte traîne",
            not lent.vivant and vus_sans_code == 0 and lent.code_sortie == 4,
            f"vivant={lent.vivant}, code={lent.code_sortie!r}",
        )

        # -- 8bis. un shell qui sort en laissant un petit-fils derrière -----
        # `sleep 30 &` hérite du pseudo-terminal : Linux ne rend donc jamais
        # EIO, puisque le dernier enfant du terminal, lui, est vivant. Sans
        # sonde du shell lui-même, il resterait un zombie et le terminal se
        # dirait vivant devant un shell qui n'existe plus.
        hante = ouvrir()
        hante.ecrire(b"sleep 30 &\n")
        time.sleep(0.3)
        pid_shell = hante.pid
        hante.ecrire(b"exit\n")
        termine = attendre_mort(hante, delai=5.0)
        verifier(
            "un shell sorti laisse son petit-fils mais se sait mort",
            termine,
            preciser(termine, "le shell est sorti, le terminal se dit encore vivant"),
        )
        verifier(
            "le code du shell est connu même si un petit-fils tient le pty",
            hante.code_sortie == 0,
            preciser(hante.code_sortie == 0, f"code rendu : {hante.code_sortie!r}"),
        )
        verifier(
            "un shell sorti n'est pas resté en zombie",
            processus_vivant(pid_shell) is False,
            preciser(processus_vivant(pid_shell) is False, f"le pid {pid_shell} traîne encore"),
        )
        eteint = attendre_fil_eteint(pid_shell)
        verifier(
            "le fil de lecture s'arrête quand le shell est mort",
            eteint,
            preciser(eteint, "le fil tourne encore à vide sur un terminal fini"),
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

        # -- 9. on n'écrit pas du texte -----------------------------------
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

        # -- 10. le registre ne laisse jamais deux shells -----------------
        registre = terminal.Registre()
        if registre.courant is not None:
            verifier("le registre neuf ne porte aucun terminal", False, "il en portait un")
        else:
            verifier("le registre neuf ne porte aucun terminal", True)

        premier, nouveau = registre.ouvrir()
        second, nouveau2 = registre.ouvrir()
        verifier(
            "deux ouvertures rendent le même terminal",
            premier is second,
            preciser(premier is second, "deux shells ont été ouverts pour une seule demande"),
        )
        verifier(
            "la seconde ouverture dit qu'elle n'a rien créé",
            nouveau is True and nouveau2 is False,
            preciser(nouveau2 is False, "la seconde ouverture s'est dite nouvelle"),
        )
        premier.ecrire(b"exit 0\n")
        if not attendre_mort(premier):
            verifier("le shell du registre s'arrête sur exit", False, "il n'est pas mort")
        troisieme, nouveau3 = registre.ouvrir()
        verifier(
            "un terminal mort est remplacé, pas rendu",
            troisieme is not premier and nouveau3 is True,
            preciser(troisieme is not premier, "le registre a rendu un shell mort"),
        )
        ferme = registre.fermer()
        vide = registre.courant is None
        verifier(
            "fermer dit ce qu'il a fermé",
            ferme is True and vide,
            preciser(ferme is True and vide, "le registre n'a pas dit qu'il fermait quelque chose"),
        )
        encore = registre.fermer()
        verifier(
            "fermer un registre vide ne prétend rien avoir fermé",
            encore is False,
            preciser(encore is False, "fermer a prétendu avoir fermé un terminal qui n'existait pas"),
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
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
