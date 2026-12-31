"""Le jeton se renouvelle en une commande — et l'unité sert vraiment ensuite.

Ce que ces tests prouvent, de bout en bout, sur un vrai serveur lancé dans un
dossier temporaire avec un .env de test :

- `nouveau-jeton` tire un jeton fort, l'écrit dans le **fichier commun
  chiffré** (la valeur par l'entrée standard, jamais en argument), le retire du
  `.env`, l'affiche avec l'adresse prête à copier, et redémarre ;
- le serveur redémarré accepte le nouveau jeton et refuse l'ancien — la preuve
  que le fichier a été relu, pas seulement réécrit ;
- le jeton ne finit jamais dans data/serveur.log ;
- un jeton court est signalé au lancement, sans être affiché ni remplacé — sa
  longueur est lue **dans l'environnement injecté**, pas dans .env ;
- les refus (pas de .env, fins de ligne Windows) tombent avant toute écriture.

Et, depuis l'unité systemd : le lanceur ne fait plus tourner un `nohup` —
il pilote une unité **utilisateur**, une par test, jetable :

- `installer-unite` écrit l'unité **sans aucun secret** (ni jeton, ni ligne
  du jeton, ni clé) : le mode `service` les lit dans .env à chaque démarrage ;
- `OBSIA_UI_VENV` réglé au moment de l'installation est **reporté dans
  l'unité** (`Environment=`), pour qu'une réinstallation ne renvoie pas le
  service sur `/tmp`, vidé au reboot — non réglé, l'unité n'en porte rien ;
- l'interface vit dans **son propre cgroup** — celui de son unité, pas
  celui d'un autre service — et un crash la relance : un `kill -9` du
  serveur ne laisse pas l'interface morte ;
- `lancer` démarre, `stop` arrête, `statut` dit la vérité — et sans l'unité
  installée, `lancer` dit quoi faire au lieu d'échouer en silence ;
- le serveur **horodate ses bannières** dans data/serveur.log : une fenêtre
  de mort se date au prochain constat.

Ce qu'ils ne prouvent pas : que le hasard est bon (on ne le tord pas), ni le
pare-feu de la machine, qui se vérifie depuis l'extérieur.

Deux classes, deux territoires. Les **refus du lanceur** (`.env` absent, fins
de ligne Windows, usage) refusent avant de toucher à quelque unité que ce
soit : ils tournent **partout**, y compris sans systemd — un refus qui se
saute n'est plus un refus. Les **épreuves de l'unité** (et du serveur qu'elle
sert) ont besoin d'un gestionnaire utilisateur systemd : sans lui — un
conteneur de CI, une session sans D-Bus utilisateur, une image sans
`systemctl` — elles se sautent en le **disant**. Un test qui ne peut pas
tourner n'est pas un vert, c'est un mensonge. Exception tenue à part :
l'unité **générée** (ses lignes `Environment=`) se prouve sans système, sur
un `systemctl` factice et un `XDG_CONFIG_HOME` jetable — c'est un fichier
qu'on éprouve, pas un service.

Les réglages du script sont réécrits dans la copie de test : le script fait foi
sur ses réglages, c'est voulu — un réglage renommé fait donc échouer ce test
bruyamment plutôt que de le laisser passer à côté.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SCRIPT = RACINE / "lancer-obsia-ui.sh"

# Le lanceur exige les deux fichiers de secrets chiffrés pour démarrer le
# service (contrat §4) : ces tests lui donnent un faux sops et deux fichiers
# factices dans leur dossier jetable — jamais la vraie clé, jamais ~/.config.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import fake_sops  # noqa: E402

# 4 caractères, comme le jeton qu'on trouvait en place : valeur de test, jamais
# le vrai jeton de la machine.
FAIBLE = "ab12"


def port_libre() -> int:
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def code_http(adresse: str) -> int:
    """Le code rendu, sans lever : 200 avec le bon jeton, 401 sans."""
    try:
        with urllib.request.urlopen(adresse, timeout=5) as reponse:
            return reponse.status
    except urllib.error.HTTPError as exc:
        with exc:
            return exc.code


def exiger_gestionnaire_utilisateur() -> None:
    """Sans gestionnaire utilisateur systemd, l'unité ne peut pas être éprouvée.

    Trois absences se disent ici, et toutes se sautent en le disant : pas de
    `systemctl` sur la machine (une image python:* minimale, par exemple —
    l'exécutable manque, ce n'est pas un échec du test) ; un conteneur sans
    systemd ; une session sans D-Bus utilisateur. Un test qui ne peut pas
    tourner n'est pas un vert, c'est un mensonge.

    `OBSIA_EXIGER_SYSTEMD=1` (le job `systemd` de la CI) : l'absence devient un
    échec — là où l'unité doit être éprouvée, un saut serait un vert faux.
    """
    if os.environ.get("OBSIA_EXIGER_SYSTEMD") == "1":
        absence = AssertionError
    else:
        absence = unittest.SkipTest
    try:
        essai = subprocess.run(
            ["systemctl", "--user", "is-system-running"],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except FileNotFoundError:
        raise absence(
            "systemctl est introuvable sur cette machine — "
            "l'unité ne peut pas être éprouvée"
        ) from None
    sortie = essai.stdout + essai.stderr
    if "running" not in sortie and "degraded" not in sortie:
        premiere_ligne = sortie.strip().splitlines()[0] if sortie.strip() else "silence"
        raise absence(
            f"aucun gestionnaire utilisateur systemd ici ({premiere_ligne}) — "
            "l'unité ne peut pas être éprouvée"
        )


def avant_les_outils(epreuve):
    """Marque une épreuve (ou une classe) dont l'arrêt attendu tombe avant que
    le lanceur ne cherche `ss` : elle tourne partout. Y lire « ss est
    introuvable » veut dire que le refus n'a pas eu lieu — c'est un échec,
    jamais un saut."""
    epreuve.ss_requis = False
    return epreuve


def dire_ss_absent(epreuve: unittest.TestCase,
                   resultat: subprocess.CompletedProcess) -> subprocess.CompletedProcess:
    """Le lanceur s'est arrêté parce que `ss` manque à cette machine : l'épreuve
    n'a pas eu lieu, elle se saute en le disant au lieu d'accuser le code. En CI
    (`CI` posé par GitHub), où `ss` doit être là, c'est un échec."""
    methode = getattr(epreuve, epreuve._testMethodName)
    requis = getattr(methode, "ss_requis", epreuve.ss_requis)
    if requis and shutil.which("ss") is None and "ss est introuvable" in resultat.stderr:
        absence = AssertionError if os.environ.get("CI") else unittest.SkipTest
        raise absence("ss est introuvable sur cette machine (paquet iproute2) — "
                      "le lanceur ne peut pas être éprouvé")
    return resultat


class OutilsDuLanceur(unittest.TestCase):
    """Un dossier, un port, un script réécrit : l'outillage commun.

    Rien ici n'exige systemd ni n'installe d'unité — chaque classe fille
    décide de son territoire : refus partout, épreuves d'unité là où un
    gestionnaire utilisateur vit.
    """

    ss_requis = True  # voir avant_les_outils

    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="obsia-ui-jeton-"))
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.port = port_libre()
        # Le nom d'une éventuelle unité jetable : celui du dossier, pour
        # qu'aucune classe ne touche à l'unité réelle de la machine.
        self.nom_unite = self.dossier.name
        self.script = self.dossier / "lancer-obsia-ui.sh"
        self.script.write_text(self._script_de_test(), encoding="utf-8")
        self.script.chmod(0o755)
        self.env = self.dossier / ".env"
        self.sops = fake_sops.installer(str(self.dossier / "sops"))
        self.commun = os.path.join(self.sops.config, "secrets.enc.yaml")
        self.service = self.sops.fichier
        fake_sops.ecrire_fichier(
            self.commun,
            {"OBSIA_TEST_COMMUN": "valeur-commune-de-test", "OBSIA_UI_TOKEN": FAIBLE},
        )
        fake_sops.ecrire_fichier(self.service, {"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM})
        self.env.write_text(self._env_de_test(), encoding="utf-8")
        self.env.chmod(0o600)
        # Le garde-fou du lanceur refuse un dossier qui n'est pas un dépôt
        # git sur `main`, propre : le dossier du test devient le sien. Seul
        # le script est suivi — .env, venv et faux sops restent non suivis,
        # comme au vrai déploiement où .env n'est pas versionné.
        subprocess.run(
            ["git", "init", "-q", "-b", "main", str(self.dossier)], check=True, timeout=30
        )
        subprocess.run(
            ["git", "-C", str(self.dossier), "add", "lancer-obsia-ui.sh"],
            check=True, timeout=30,
        )
        subprocess.run(
            ["git", "-C", str(self.dossier),
             "-c", "user.name=tests", "-c", "user.email=tests@example.org",
             "commit", "-qm", "copie du lanceur pour l'épreuve"],
            check=True, timeout=30,
        )
        # LIFO : l'arrêt du serveur passe avant l'effacement du dossier.
        self.addCleanup(self._arreter)

    # ------------------------------------------------------------ outillage

    def _lignes_de_secrets(self) -> str:
        """Ce que le lanceur exige pour les secrets : faux sops, deux fichiers.

        Un `.env` réécrit par un test doit les reprendre, sinon le lancement
        s'arrêterait sur le fichier de service absent — à juste titre.
        """
        return (
            f'PATH="{self.sops.bacs}:$PATH"\n'
            f"OBSIA_UI_FICHIER_SECRETS_COMMUN={self.commun}\n"
            f"OBSIA_UI_FICHIER_SECRETS={self.service}\n"
            f"OBSIA_FAUX_SOPS_JOURNAL={self.sops.journal}\n"
        )

    def _env_de_test(self) -> str:
        return (
            "# .env du test — jamais celui du vrai projet\n"
            "# Aucun secret ici : le jeton vit dans le fichier commun chiffré.\n"
            "OBSIA_UI_MODELES_CLE=cle-factice\n" + self._lignes_de_secrets()
        )

    def _script_de_test(self) -> str:
        """La vraie copie du script, réglée sur un dossier et un port de test.

        Le venv est un simple lien vers l'interpréteur qui fait tourner pytest :
        le projet n'a que la bibliothèque standard, et `uv` n'a rien à créer.
        """
        coffre = self.dossier / "coffre"
        coffre.mkdir()
        venv = self.dossier / "venv"
        (venv / "bin").mkdir(parents=True)
        # Un lanceur, pas un lien : un interpréteur appelé par un autre chemin
        # ne retrouve plus les paquets de son venv (segno, entre autres).
        python = venv / "bin" / "python"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        python.chmod(0o755)
        (self.dossier / "obsia_ui").symlink_to(RACINE / "obsia_ui")

        texte = SCRIPT.read_text(encoding="utf-8")
        reglages = {
            "VENV": str(venv),
            "PORT": str(self.port),
            "HOTE": "127.0.0.1",
            "HOTE_PUBLIC": "127.0.0.1",
            # L'adresse publique affichée et éprouvée : une URL complète, pas
            # une composition scheme+hôte+port (l'écoute vient de .env).
            "URL_PUBLIQUE": f"http://127.0.0.1:{self.port}",
            "CHEMIN_COFFRE": str(coffre),
            "URL_MODELES": f"http://127.0.0.1:{port_libre()}/v1",
            "HOTE_TEST": "",
            "NOM_UNITE": self.nom_unite,
        }
        for nom, valeur in reglages.items():
            texte, combien = re.subn(
                rf'^({nom}=")[^"\n]*(")',
                lambda trouve, v=valeur: trouve.group(1) + v + trouve.group(2),
                texte,
                count=1,
                flags=re.MULTILINE,
            )
            self.assertEqual(
                combien, 1, f"réglage {nom} introuvable dans le script — le test a dérivé"
            )
        return texte

    def lancer(self, *commandes: str) -> subprocess.CompletedProcess:
        # Le .env du test, toujours : sans `OBSIA_UI_ENV`, un .env absent
        # ferait lire — et `nouveau-jeton` réécrire — celui de la machine.
        return dire_ss_absent(self, subprocess.run(
            [str(self.script), *commandes],
            cwd=self.dossier,
            env={**os.environ, "OBSIA_UI_ENV": str(self.env)},
            capture_output=True,
            text=True,
            timeout=90,
        ))

    def _arreter(self) -> None:
        subprocess.run(
            [str(self.script), "stop"],
            cwd=self.dossier,
            env={**os.environ, "OBSIA_UI_ENV": str(self.env)},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def jeton_secrets(self) -> str | None:
        """Le jeton, lu dans le fichier commun chiffré — jamais dans .env.

        Le faux sops déchiffre comme le vrai : si la valeur était en clair, ce
        test la verrait ; c'est bien la seule source admise.
        """
        return fake_sops.lire(self.commun).get("OBSIA_UI_TOKEN")

    def lignes_du_jeton_env(self) -> list[str]:
        """Les lignes du .env qui portent encore le jeton — il ne doit plus y en
        avoir, sous aucune forme (`export`, indentation, espaces)."""
        return [
            ligne
            for ligne in self.env.read_text(encoding="utf-8").splitlines()
            if ligne.removeprefix("export").strip().startswith("OBSIA_UI_TOKEN")
        ]

    def jeton_env(self) -> str | None:
        for ligne in self.env.read_text(encoding="utf-8").splitlines():
            valeur = ligne.removeprefix("export ").strip()
            if valeur.startswith("OBSIA_UI_TOKEN="):
                return valeur.split("=", 1)[1]
        return None

    def journal(self) -> str:
        return (self.dossier / "data" / "serveur.log").read_text(encoding="utf-8")


@avant_les_outils
class RefusDuLanceur(OutilsDuLanceur):
    """Les refus du lanceur : ils tombent avant toute unité, ils tournent partout.

    Chacun refuse AVANT de toucher à une unité : aucun gestionnaire utilisateur
    n'est requis, aucun n'est installé, et même `systemctl` peut manquer à la
    machine. Sauter ces refus sur une machine sans systemd laisserait croire
    qu'ils passent alors qu'ils n'ont pas tourné — un refus qui se saute
    n'est plus un refus.
    """

    def test_env_absent_refuse_sans_le_creer(self):
        self.env.unlink()

        resultat = self.lancer("nouveau-jeton")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn(".env est absent", resultat.stderr)
        self.assertFalse(self.env.exists())

    def test_fins_de_ligne_windows_refusees_avant_toute_ecriture(self):
        self.env.write_bytes(b"OBSIA_UI_TOKEN=ab12\r\nOBSIA_UI_MODELES_CLE=x\r\n")
        avant = self.env.read_bytes()

        resultat = self.lancer("nouveau-jeton")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("CRLF", resultat.stderr)
        self.assertEqual(self.env.read_bytes(), avant)

    def _entete_sans_adresse(self) -> None:
        """L'en-tête n'impose plus d'adresse : elle doit venir de .env."""
        texte = self.script.read_text(encoding="utf-8")
        texte, combien = re.subn(r'^HOTE_PUBLIC="[^"\n]*"', 'HOTE_PUBLIC=""', texte, count=1, flags=re.MULTILINE)
        self.assertEqual(combien, 1, "réglage HOTE_PUBLIC introuvable — le test a dérivé")
        self.script.write_text(texte, encoding="utf-8")

    def test_adresse_absente_refusee_avant_de_tourner_le_jeton(self):
        # Sans adresse, le redémarrage refuserait : le jeton ne doit pas
        # tourner, sinon l'ancien resterait servi.
        self._entete_sans_adresse()
        avant = self.env.read_bytes()

        resultat = self.lancer("nouveau-jeton")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("OBSIA_UI_PUBLIC_HOST est absente ou vide", resultat.stderr)
        self.assertEqual(self.env.read_bytes(), avant)

    def test_adresse_exemple_non_remplacee_refusee(self):
        self._entete_sans_adresse()
        with self.env.open("a", encoding="utf-8") as f:
            f.write("\nOBSIA_UI_PUBLIC_HOST='<adresse-de-la-machine>'\n")
        avant = self.env.read_bytes()

        resultat = self.lancer("nouveau-jeton")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("n'est pas un nom d'hôte", resultat.stderr)
        self.assertEqual(self.env.read_bytes(), avant)

    def test_env_hors_du_dossier_du_script(self):
        # Le .env vit ailleurs (~/.config/obsia-ui/ en vrai) : il est lu et
        # réécrit là, et rien n'est créé à côté du script.
        ailleurs = self.dossier / "config" / ".env"
        ailleurs.parent.mkdir()
        self.env.rename(ailleurs)
        self.env = ailleurs
        self._entete_sans_adresse()
        ailleurs.write_text(ailleurs.read_text(encoding="utf-8") + "\nOBSIA_UI_PUBLIC_HOST='<x>'\n", encoding="utf-8")
        resultat = self.lancer("nouveau-jeton")
        self.assertIn("n'est pas un nom d'hôte", resultat.stderr)
        self.assertFalse((self.dossier / ".env").exists())

    def test_deux_fichiers_de_reglages_refuses(self):
        # Le .env du test à côté du script, plus un autre à l'emplacement
        # nouveau : on ne choisit pas en silence.
        config = self.dossier / "xdg"
        (config / "obsia-ui").mkdir(parents=True)
        (config / "obsia-ui" / ".env").write_text("OBSIA_UI_TOKEN=autre\n", encoding="utf-8")
        avant = self.env.read_bytes()
        env = {k: v for k, v in os.environ.items() if k != "OBSIA_UI_ENV"}
        resultat = subprocess.run([str(self.script), "nouveau-jeton"], cwd=self.dossier, capture_output=True,
                                  text=True, timeout=30, env={**env, "XDG_CONFIG_HOME": str(config)})
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("Deux fichiers de réglages", resultat.stderr)
        self.assertEqual(self.env.read_bytes(), avant)

    def test_usage_nomme_la_commande(self):
        resultat = self.lancer("inconnue")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("nouveau-jeton", resultat.stderr)


class UniteSystemd(OutilsDuLanceur):
    """Le jeton servi par l'unité, et l'unité elle-même.

    Ces épreuves pilotent une unité **utilisateur** jetable (une par test,
    portant le nom du dossier temporaire — ni l'unité réelle de la machine,
    ni son nom, ne sont touchés). Sans gestionnaire utilisateur systemd, elles
    se sautent en le disant (exiger_gestionnaire_utilisateur, en setUp).
    """

    def setUp(self):
        super().setUp()
        exiger_gestionnaire_utilisateur()
        # LIFO : la désinstallation de l'unité passe avant l'arrêt du serveur,
        # qui passe avant l'effacement du dossier.
        self.addCleanup(self._desinstaller_unite)
        self.installer_unite()

    # --------------------------------------------- systemd : l'unité jetable

    def _systemctl(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def chemin_unite(self) -> Path:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return base / "systemd" / "user" / f"{self.nom_unite}.service"

    def installer_unite(self) -> None:
        resultat = self.lancer("installer-unite")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        self.assertTrue(self.chemin_unite().exists(), "l'unité doit exister après installer-unite")

    def _desinstaller_unite(self) -> None:
        unite = f"{self.nom_unite}.service"
        self._systemctl("stop", unite)
        self._systemctl("disable", unite)
        if self.chemin_unite().exists():
            self.chemin_unite().unlink()
        self._systemctl("daemon-reload")

    def pid_du_service(self) -> int:
        for _ in range(40):
            pid = int(
                self._systemctl(
                    "show", f"{self.nom_unite}.service", "-p", "MainPID", "--value"
                ).stdout.strip()
                or 0
            )
            if pid:
                return pid
            time.sleep(0.25)
        self.fail("l'unité n'a jamais pris de pid principal")

    def attendre_reprise(self, ancien: int, jeton: str) -> int:
        """Attend que l'unité relancée serve à nouveau, sur un pid neuf."""
        for _ in range(80):
            pid = int(
                self._systemctl(
                    "show", f"{self.nom_unite}.service", "-p", "MainPID", "--value"
                ).stdout.strip()
                or 0
            )
            if pid and pid != ancien:
                # Pendant la reprise, la connexion peut être refusée le temps
                # du redémarrage : ce n'est pas un échec, c'est l'attente.
                try:
                    if code_http(f"http://127.0.0.1:{self.port}/sessions?token={jeton}") == 200:
                        return pid
                except OSError:
                    pass
            time.sleep(0.25)
        self.fail("le serveur n'a pas été relancé après le crash")

    def test_unite_sans_secret_propre_cgroup_et_relance_automatique(self):
        """Ce que l'unité doit être — prouvé sur l'unité jetable, pas lue.

        Aucun secret n'y est écrit (le mode `service` les lit dans .env), le
        serveur vit dans **son** cgroup, et un crash ne le laisse pas mort :
        systemd le relance, et l'interface répond à nouveau.
        """
        unite = self.chemin_unite().read_text(encoding="utf-8")
        # Aucun secret : ni le jeton de test, ni la ligne du jeton, ni la clé.
        self.assertNotIn(FAIBLE, unite)
        self.assertNotIn("OBSIA_UI_TOKEN", unite)
        self.assertNotIn("OBSIA_UI_OPENAI_API_KEY", unite)
        # Ce qu'elle doit déclarer : relance, et le lanceur en mode service.
        self.assertIn("Restart=on-failure", unite)
        self.assertIn("lancer-obsia-ui.sh service", unite)
        self.assertIn(f"WorkingDirectory={self.dossier}", unite)

        # Le serveur démarre et répond.
        self.assertEqual(self.lancer().returncode, 0)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 200)

        # Son propre cgroup : le nom de l'unité, pas celui d'un autre service.
        pid = self.pid_du_service()
        cgroup = Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8")
        self.assertIn(f"{self.nom_unite}.service", cgroup)

        # Un crash ne laisse pas l'interface morte : l'unité relance le serveur.
        os.kill(pid, 9)
        pid_neuf = self.attendre_reprise(pid, FAIBLE)
        self.assertNotEqual(pid_neuf, pid)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 200)

    def test_stop_arrete_lunite_et_statut_le_dit(self):
        self.assertEqual(self.lancer().returncode, 0)
        self.assertEqual(self.lancer("stop").returncode, 0)
        self.assertEqual(
            self._systemctl("is-active", f"{self.nom_unite}.service").stdout.strip(),
            "inactive",
        )
        # Arrêté, ça se ferme : plus rien n'écoute le port.
        with socket.socket() as prise:
            prise.settimeout(2)
            with self.assertRaises(OSError):
                prise.connect(("127.0.0.1", self.port))
        statut = self.lancer("statut")
        self.assertIn("Arrêté", statut.stdout + statut.stderr)

    def test_lancer_sans_unite_dit_quoi_faire(self):
        self._desinstaller_unite()
        resultat = self.lancer()
        self.assertNotEqual(resultat.returncode, 0)
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("installer-unite", sortie)
        # Le message seul : rien n'a été installé en coulisses.
        self.assertFalse(self.chemin_unite().exists())

    def test_l_intermediaire_n_empêche_pas_de_reconnaitre_le_serveur(self):
        """MainPID = l'intermédiaire, le petit-fils écoute : ça doit répondre.

        Constat du 2026-11-16, au déploiement : le vrai `sops exec-env` ne se
        remplace pas — il lance le serveur et l'attend. MainPID est donc
        l'intermédiaire, jamais le pid qui écoute, et le contrôle d'identité
        disait « Le serveur ne répond pas » même service en marche, HTTP 200.
        Le faux sops, lui, `exec` : c'est pourquoi aucune épreuve ne le voyait.
        Celle-ci retire l'`exec` du faux sops — l'intermédiaire reste MainPID
        et son enfant écoute — et éprouve que le lanceur reconnaît quand même
        le serveur, par son cgroup.
        """
        # Le faux sops lance et attend, au lieu de se remplacer : c'est le
        # comportement du vrai, celui qui a fait mentir le lanceur.
        sops = Path(self.sops.bacs) / "sops"
        programme = sops.read_text(encoding="utf-8")
        programme, combien = re.subn(
            r"os\.execvpe\(\"/bin/sh\", \[\"sh\", \"-c\", sys\.argv\[3\]\], env\)",
            "pid = os.spawnve(os.P_NOWAIT, \"/bin/sh\", [\"sh\", \"-c\", sys.argv[3]], env); "
            "code = os.waitpid(pid, 0)[1]; sys.exit(0 if code == 0 else 1)",
            programme,
            count=1,
        )
        self.assertEqual(combien, 1, "le faux sops a dérivé — le test est à refaire")
        sops.write_text(programme, encoding="utf-8")

        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("Le serveur répond", sortie)

        # Ce que l'épreuve éprouvait vraiment : MainPID est l'intermédiaire,
        # pas l'écouteur — sinon rien ne distingue ce test des autres.
        pid_unite = self.pid_du_service()
        # `ss -p` ne nomme plus l'écouteur : le service ferme son `/proc`
        # (`obsia_ui/blindage.py`). Son argv et son cgroup, eux, se lisent.
        ecouteurs = []
        for argv in Path("/proc").glob("[0-9]*/cmdline"):
            try:
                if argv.read_bytes().split(b"\0")[1:3] == [b"-m", b"obsia_ui"] and \
                        f"{self.nom_unite}.service" in (argv.parent / "cgroup").read_text(encoding="utf-8"):
                    ecouteurs.append(int(argv.parent.name))
            except OSError:
                continue  # fini entre-temps
        self.assertEqual(len(ecouteurs), 1, "le serveur du test n'est pas dans le cgroup de l'unité")
        self.assertNotEqual(ecouteurs[0], pid_unite,
                            "l'intermédiaire du test ne joue pas son rôle : MainPID "
                            "est l'écouteur, rien n'éprouve la descendance")
        # Le cgroup de la socket est celui de l'unité : c'est lui, et lui
        # seul, qui autorise « c'est notre serveur qui répond ».
        prise = subprocess.run(
            ["ss", "-tlnH", "--cgroup", f"sport = :{self.port}"],
            capture_output=True, text=True, timeout=15,
        )
        self.assertIn(f"/{self.nom_unite}.service", prise.stdout)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 200)

    def test_le_serveur_horodate_ses_bannieres(self):
        """Une fenêtre de mort doit se dater au journal (bannière horodatée)."""
        self.assertEqual(self.lancer().returncode, 0)
        bannieres = [ligne for ligne in self.journal().splitlines() if "à l'écoute" in ligne]
        self.assertTrue(bannieres, "aucune bannière dans le journal du serveur")
        self.assertRegex(
            bannieres[-1],
            r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} — .*OBSIA-UI.*à l'écoute",
        )

    # --------------------------------------------------------------- tests

    def test_jeton_court_signale_sans_etre_affiche_ni_remplace(self):
        resultat = self.lancer()
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        sortie = resultat.stdout + resultat.stderr

        self.assertIn("ATTENTION", sortie)
        self.assertIn("ne fait que 4 caractères", sortie)
        self.assertIn("nouveau-jeton", sortie)
        # Le signaler ne doit pas le crier : la longueur suffit.
        self.assertNotIn(FAIBLE, sortie)
        # Ni l'écraser dans le dos de qui lance : le fichier chiffré est intact,
        # et .env n'en porte aucune trace.
        self.assertEqual(self.jeton_secrets(), FAIBLE)
        self.assertEqual(self.lignes_du_jeton_env(), [])
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 200)

    def test_nouveau_jeton_ecrit_dans_le_fichier_commun_affiche_et_redemarre(self):
        self.assertEqual(self.lancer().returncode, 0)
        avant = self.env.read_text(encoding="utf-8")

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        jeton = self.jeton_secrets()
        self.assertIsNotNone(jeton)
        self.assertNotEqual(jeton, FAIBLE)
        self.assertGreaterEqual(len(jeton), 32)
        self.assertRegex(jeton, r"^[A-Za-z0-9_-]+$")

        # Affiché, avec l'adresse complète, prête à coller dans le téléphone.
        adresse = f"http://127.0.0.1:{self.port}/?token={jeton}"
        self.assertIn(jeton, resultat.stdout)
        self.assertIn(adresse, resultat.stdout)

        # Le .env n'a pas bougé : le jeton n'y entre plus, et rien n'y traîne.
        self.assertEqual(self.env.read_text(encoding="utf-8"), avant)
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.lignes_du_jeton_env(), [])
        # Ni fichier temporaire laissé en route.
        self.assertEqual(list((self.dossier / "data").glob(".env.neuf*")), [])

        # Aucun argument de commande ne porte la valeur : `ps` l'aurait lue.
        appels = Path(self.sops.journal).read_text(encoding="utf-8")
        self.assertNotIn(jeton, appels)
        self.assertNotIn(FAIBLE, appels)
        # Le fichier chiffré ne la porte pas en clair non plus.
        self.assertNotIn(jeton, Path(self.commun).read_text(encoding="utf-8"))

        # Le serveur a été relu : nouveau jeton accepté, ancien refusé.
        self.assertEqual(code_http(adresse), 200)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 401)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions"), 401)

        # Le journal a bien reçu la vie du serveur — et jamais le jeton.
        journal = self.journal()
        self.assertIn("OBSIA-UI", journal)
        self.assertNotIn(jeton, journal)
        self.assertNotIn(FAIBLE, journal)

    def test_toutes_les_formes_du_jeton_sont_retirees_du_env(self):
        """La migration, sous toutes ses formes d'écriture.

        Ne reconnaître que « OBSIA_UI_TOKEN=… » laisserait « export
        OBSIA_UI_TOKEN=… » ou une ligne indentée intacte : l'ancien jeton
        dormirait dans le fichier en clair, en contradiction avec le neuf.
        """
        self.env.write_text(
            "# .env du test\n"
            "OBSIA_UI_MODELES_CLE=cle-factice\n"
            f"export  OBSIA_UI_TOKEN={FAIBLE}\n"
            f"    OBSIA_UI_TOKEN={FAIBLE}\n"
            f"# OBSIA_UI_TOKEN={FAIBLE}\n" + self._lignes_de_secrets(),
            encoding="utf-8",
        )

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        jeton = self.jeton_secrets()
        self.assertIsNotNone(jeton)
        self.assertGreaterEqual(len(jeton), 32)
        contenu = self.env.read_text(encoding="utf-8")
        # Plus une seule ligne, sous aucune forme — et rien d'autre de touché.
        self.assertEqual(self.lignes_du_jeton_env(), [])
        self.assertNotIn(FAIBLE, contenu)
        self.assertIn("OBSIA_UI_MODELES_CLE=cle-factice", contenu)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={jeton}"), 200)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={FAIBLE}"), 401)

    def test_un_fichier_commun_absent_est_cree_chiffre(self):
        """Sans fichier commun, le jeton ne peut aller nulle part : le lanceur le
        crée, chiffré et en 0600, par l'entrée standard."""
        Path(self.commun).unlink()
        avant = self.env.read_text(encoding="utf-8")

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        self.assertTrue(Path(self.commun).exists(), "le fichier commun doit être créé")
        self.assertEqual(os.stat(self.commun).st_mode & 0o777, 0o600)
        jeton = self.jeton_secrets()
        self.assertIsNotNone(jeton)
        self.assertGreaterEqual(len(jeton), 32)
        self.assertNotIn(jeton, Path(self.commun).read_text(encoding="utf-8"))
        self.assertEqual(self.env.read_text(encoding="utf-8"), avant)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/sessions?token={jeton}"), 200)


class EmplacementDuVenv(unittest.TestCase):
    """Où le lanceur cherche son venv : les données de l'utilisateur, ailleurs
    sur demande.

    Les premiers critères lisent le **bloc Réglages du vrai script**, sourcé par
    bash : c'est le script qui fait foi, pas une idée qu'on se fait de lui. Un
    dernier éprouve la recréation à un chemin imbriqué, avec un `uv` factice qui
    refuse quand le dossier parent manque — c'est au lanceur de préparer
    l'emplacement, et le test mesure **qui** le crée.
    """

    def executer_reglages(
        self, retirer: tuple[str, ...] = (), **env: str
    ) -> subprocess.CompletedProcess:
        """Le bloc `--- Réglages` du script, exécuté par bash.

        `retirer` écarte en plus des variables de la machine : c'est ainsi
        qu'on éprouve un `HOME` manquant sans le perdre pour de vrai.
        """
        lignes = SCRIPT.read_text(encoding="utf-8").splitlines()
        debut = next(
            i for i, ligne in enumerate(lignes) if ligne.startswith("# --- Réglages")
        )
        fin = next(
            i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("# ---")
        )
        dossier = Path(tempfile.mkdtemp(prefix="obsia-ui-venv-"))
        self.addCleanup(shutil.rmtree, dossier, True)
        fichier = dossier / "reglages.sh"
        fichier.write_text(
            "\n".join(lignes[debut : fin + 1]) + '\nprintf "%s\\n" "$VENV"\n',
            encoding="utf-8",
        )
        # Les variables de la machine ne doivent pas décider du résultat : on
        # part d'un environnement où elles sont absentes, puis on les pose si
        # demandé.
        exclus = ("OBSIA_UI_VENV", "XDG_DATA_HOME", *retirer)
        depart = {k: v for k, v in os.environ.items() if k not in exclus}
        return subprocess.run(
            ["bash", str(fichier)],
            capture_output=True,
            text=True,
            env={**depart, **env},
            timeout=30,
        )

    def bloc_de_reglages(self, **env: str) -> str:
        """Le `VENV` que le script calcule, quand il aboutit."""
        resultat = self.executer_reglages(**env)
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        return resultat.stdout.strip()

    def test_sans_variable_le_venv_va_dans_les_donnees(self):
        """Le défaut ne vit plus dans `/tmp` : il survit au redémarrage."""
        self.assertEqual(
            self.bloc_de_reglages(XDG_DATA_HOME="/donnees", HOME="/maison"),
            "/donnees/obsia-ui/venv",
        )

    def test_sans_xdg_data_home_le_venv_suit_home(self):
        """`XDG_DATA_HOME` absent : on retombe sur `~/.local/share`."""
        self.assertEqual(
            self.bloc_de_reglages(HOME="/maison"),
            "/maison/.local/share/obsia-ui/venv",
        )

    def test_la_variable_deplace_le_venv(self):
        self.assertEqual(
            self.bloc_de_reglages(
                OBSIA_UI_VENV="/srv/venvs/obsia-ui", XDG_DATA_HOME="/donnees"
            ),
            "/srv/venvs/obsia-ui",
        )

    def test_un_xdg_data_home_relatif_est_ignore(self):
        """La spec XDG ignore un `XDG_DATA_HOME` relatif : il ne décide de rien."""
        self.assertEqual(
            self.bloc_de_reglages(XDG_DATA_HOME="donnees", HOME="/maison"),
            "/maison/.local/share/obsia-ui/venv",
        )

    def test_sans_home_ni_xdg_absolu_le_lanceur_refuse(self):
        """Sans `HOME` ni `XDG_DATA_HOME` absolu : refus net, jamais `/.local`."""
        resultat = self.executer_reglages(retirer=("HOME",), XDG_DATA_HOME="relatif")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertEqual(resultat.stdout.strip(), "", sortie)
        self.assertIn("OBSIA_UI_VENV", sortie, "le refus doit dire comment s'en sortir")
        self.assertIn("XDG_DATA_HOME", sortie, sortie)
        self.assertNotIn("/.local/share", sortie, "aucun chemin à la racine du système")


class VenvRecreeHorsDeTmp(OutilsDuLanceur):
    """Un venv absent à un chemin imbriqué : le dossier parent est créé avant uv."""

    def _script_de_test(self) -> str:
        texte = super()._script_de_test()
        # Plus profond que le défaut, et absent : c'est le cas d'un emplacement
        # durable choisi (`/srv/venvs/obsia-ui`) sur une machine neuve.
        self.venv_voulu = self.dossier / "venvs" / "obsia" / "venv"
        self.trace_uv = self.dossier / "uv-trace.txt"
        # Le venv du test est posé par la classe mère : on le déplace ensuite,
        # sans supposer autre chose du script que sa ligne de réglage.
        pose = str(self.dossier / "venv")
        texte, combien = re.subn(
            rf'^VENV="{re.escape(pose)}"$',
            f'VENV="{self.venv_voulu}"',
            texte,
            count=1,
            flags=re.MULTILINE,
        )
        self.assertEqual(combien, 1, "réglage VENV introuvable — le test a dérivé")
        return texte

    def uv_factice(self) -> None:
        """Un `uv` qui refuse quand le dossier parent du venv manque.

        Le vrai `uv` crée des dossiers ; ce n'est pas la question. La question
        est de savoir si le **lanceur** prépare l'emplacement — alors le faux
        refuse ce que le lanceur doit avoir préparé.
        """
        uv = self.dossier / "uv"
        uv.write_text(
            "#!/bin/sh\n"
            'if [ "$1" = "venv" ]; then\n'
            '    if [ ! -d "$(dirname "$2")" ]; then\n'
            '        echo "uv factice : le dossier parent de $2 manque" >&2\n'
            "        exit 2\n"
            "    fi\n"
            f'    echo "parent-present" >> "{self.trace_uv}"\n'
            '    mkdir -p "$2/bin"\n'
            "    printf '#!/bin/sh\\nexec \"%s\" \"$@\"\\n' "
            f'"{sys.executable}" > "$2/bin/python"\n'
            '    chmod +x "$2/bin/python"\n'
            "fi\n"
            "exit 0\n",
            encoding="utf-8",
        )
        uv.chmod(0o755)

    def lancer(self, *commandes: str) -> subprocess.CompletedProcess:
        # Le dossier du test d'abord dans PATH : c'est notre `uv` qui répond.
        return dire_ss_absent(self, subprocess.run(
            [str(self.script), *commandes],
            cwd=self.dossier,
            env={
                **os.environ,
                "OBSIA_UI_ENV": str(self.env),
                "PATH": f"{self.dossier}:{os.environ.get('PATH', '')}",
            },
            capture_output=True,
            text=True,
            timeout=90,
        ))

    def test_un_venv_absent_est_recree_avec_son_dossier_parent(self):
        self.uv_factice()
        self.assertFalse(self.venv_voulu.exists(), "le cas testé part d'un venv absent")

        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr

        self.assertTrue((self.venv_voulu / "bin" / "python").exists(), sortie)
        self.assertEqual(
            self.trace_uv.read_text(encoding="utf-8").strip(),
            "parent-present",
            f"le lanceur n'a pas créé le dossier parent du venv — {sortie}",
        )
        # La suite de la commande est le refus connu : aucune unité n'est
        # installée dans ce dossier de test, et c'est bien ainsi.
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("installer-unite", sortie)


class UniteReporteLeVenv(OutilsDuLanceur):
    """`installer-unite` reporte OBSIA_UI_VENV dans l'unité — ou n'en dit rien.

    L'unité fait vivre le serveur hors d'un terminal : elle n'a pas
    l'environnement du shell, donc un venv posé ailleurs que le défaut doit
    voyager **dans** l'unité. Sans cette ligne, réinstaller renverrait le
    service sur `${XDG_DATA_HOME:-~/.local/share}/obsia-ui/venv` — le venv qui
    porte l'application ne serait plus celui du service, sans un mot.

    Aucun système réel n'est requis, et c'est voulu : un `systemctl` factice
    trace les appels et rend 0, et `XDG_CONFIG_HOME` désigne un dossier
    jetable. L'unité de la machine n'est ni lue, ni écrite, ni activée ; ces
    deux critères tournent donc partout, y compris dans un conteneur sans
    systemd — c'est de la génération de fichier qu'ils parlent.
    """

    def setUp(self):
        super().setUp()
        self.config = self.dossier / "xdg"
        self.config.mkdir()
        self.appels = self.dossier / "systemctl-appels.txt"
        binaires = self.dossier / "bin"
        binaires.mkdir()
        faux = binaires / "systemctl"
        faux.write_text(
            "#!/bin/sh\n" f'echo "$*" >> "{self.appels}"\n' "exit 0\n",
            encoding="utf-8",
        )
        faux.chmod(0o755)
        self.bin = binaires
        # Un venv « durable » : OBSIA_UI_VENV le désigne, rien n'est à créer.
        self.venv_durable = self.dossier / "durable" / "venv"
        (self.venv_durable / "bin").mkdir(parents=True)
        python = self.venv_durable / "bin" / "python"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        python.chmod(0o755)

    def chemin_unite(self) -> Path:
        return self.config / "systemd" / "user" / f"{self.nom_unite}.service"

    def installer(self, **variables: str) -> subprocess.CompletedProcess:
        """`installer-unite` avec un système factice et un XDG jetable.

        `OBSIA_UI_VENV` de la machine est retirée de l'environnement : chaque
        critère décide seul de la poser ou non.
        """
        depart = {k: v for k, v in os.environ.items() if k != "OBSIA_UI_VENV"}
        return dire_ss_absent(self, subprocess.run(
            [str(self.script), "installer-unite"],
            cwd=self.dossier,
            env={
                **depart,
                "OBSIA_UI_ENV": str(self.env),
                "XDG_CONFIG_HOME": str(self.config),
                "PATH": f"{self.bin}:{depart.get('PATH', '')}",
                **variables,
            },
            capture_output=True,
            text=True,
            timeout=90,
        ))

    def test_sans_variable_lunite_ne_porte_aucune_ligne_de_venv(self):
        """Rien ne change pour qui ne règle rien : le défaut est celui du lanceur."""
        resultat = self.installer()
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertTrue(self.chemin_unite().exists(), sortie)

        unite = self.chemin_unite().read_text(encoding="utf-8")
        self.assertNotIn("OBSIA_UI_VENV", unite)
        # La ligne qui existait reste : c'est elle que le mode service lit.
        self.assertIn(f'Environment="OBSIA_UI_ENV={self.env}"', unite)

    def test_avec_variable_lunite_porte_le_venv(self):
        """Le venv réglé voyage avec l'unité — sinon la réinstallation l'oublie."""
        resultat = self.installer(OBSIA_UI_VENV=str(self.venv_durable))
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)

        unite = self.chemin_unite().read_text(encoding="utf-8")
        self.assertIn(f'Environment="OBSIA_UI_VENV={self.venv_durable}"', unite)
        self.assertIn(f'Environment="OBSIA_UI_ENV={self.env}"', unite)
        # L'unité a bien été installée par le faux système, pas seulement écrite.
        appels = self.appels.read_text(encoding="utf-8")
        self.assertIn("--user daemon-reload", appels)
        self.assertIn(f"--user enable {self.nom_unite}.service", appels)

    def _refus_du_chemin(self, caractere: str) -> None:
        """Un chemin de venv que systemd lirait autrement : refusé, rien d'écrit.

        Le venv existe déjà à ce chemin — sans quoi le lanceur chercherait à le
        créer, et le refus mesuré serait celui de `uv`, pas celui de la garde.
        """
        venv = self.dossier / f"v{caractere}en" / "venv"
        (venv / "bin").mkdir(parents=True)
        python = venv / "bin" / "python"
        python.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        python.chmod(0o755)

        resultat = self.installer(OBSIA_UI_VENV=str(venv))
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("systemd", sortie, sortie)
        self.assertIn(str(venv), sortie, "le refus doit nommer le chemin fautif")
        self.assertFalse(
            self.chemin_unite().exists(), "l'unité ne doit pas être écrite"
        )

    def test_un_venv_a_pour_cent_est_refuse(self):
        """`%` serait un spécificateur systemd dans `Environment=`."""
        self._refus_du_chemin("%")

    def test_un_venv_a_guillemet_est_refuse(self):
        """Un guillemet casserait la ligne `Environment="…"`."""
        self._refus_du_chemin('"')

    def test_un_venv_a_antislash_est_refuse(self):
        """Un antislash serait une échappement dans `Environment=`."""
        self._refus_du_chemin("\\")


if __name__ == "__main__":
    # Le traceur de couverture relance ce fichier avec ses propres arguments :
    # on ne laisse pas unittest les prendre pour des noms de tests. Le code de
    # sortie reste celui qu'attend la mesure.
    programme = unittest.main(argv=[sys.argv[0]], exit=False, verbosity=2)
    sys.exit(0 if programme.result.wasSuccessful() else 1)
