"""Le jeton se renouvelle en une commande — et il sert vraiment ensuite.

Ce que ces tests prouvent, de bout en bout, sur un vrai serveur lancé dans un
dossier temporaire avec un .env de test :

- `nouveau-jeton` tire un jeton fort, ne réécrit QUE sa ligne dans .env,
  l'affiche avec l'adresse prête à copier, et redémarre ;
- le serveur redémarré accepte le nouveau jeton et refuse l'ancien — la preuve
  que le fichier a été relu, pas seulement réécrit ;
- le jeton ne finit jamais dans data/serveur.log ;
- un jeton court est signalé au lancement, sans être affiché ni remplacé ;
- les refus (pas de .env, fins de ligne Windows) tombent avant toute écriture.

Ce qu'ils ne prouvent pas : que le hasard est bon (on ne le tord pas), ni le
pare-feu de la machine, qui se vérifie depuis l'extérieur.

Les réglages du script sont réécrits dans la copie de test : le script fait foi
sur ses réglages, c'est voulu — un réglage renommé fait donc échouer ce test
bruyamment plutôt que de le laisser passer à côté.
"""

import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SCRIPT = RACINE / "lancer-obsia-ui.sh"

# 4 caractères, comme le jeton qu'on trouvait en place : valeur de test, jamais
# le vrai jeton de la machine.
FAIBLE = "ab12"

ENV_TEST = """\
# .env du test — jamais celui du vrai projet
OBSIA_UI_TOKEN=ab12
OBSIA_UI_MODELES_CLE=cle-factice
"""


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


class NouveauJeton(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp(prefix="obsia-ui-jeton-"))
        self.addCleanup(shutil.rmtree, self.dossier, True)
        self.port = port_libre()
        self.script = self.dossier / "lancer-obsia-ui.sh"
        self.script.write_text(self._script_de_test(), encoding="utf-8")
        self.script.chmod(0o755)
        self.env = self.dossier / ".env"
        self.env.write_text(ENV_TEST, encoding="utf-8")
        self.env.chmod(0o600)
        # LIFO : l'arrêt du serveur passe avant l'effacement du dossier.
        self.addCleanup(self._arreter)

    # ------------------------------------------------------------ outillage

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
            "CHEMIN_COFFRE": str(coffre),
            "URL_MODELES": f"http://127.0.0.1:{port_libre()}/v1",
            "HOTE_TEST": "",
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
        return subprocess.run(
            [str(self.script), *commandes],
            cwd=self.dossier,
            capture_output=True,
            text=True,
            timeout=90,
        )

    def _arreter(self) -> None:
        subprocess.run(
            [str(self.script), "stop"],
            cwd=self.dossier,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def jeton_env(self) -> str | None:
        for ligne in self.env.read_text(encoding="utf-8").splitlines():
            valeur = ligne.removeprefix("export ").strip()
            if valeur.startswith("OBSIA_UI_TOKEN="):
                return valeur.split("=", 1)[1]
        return None

    def journal(self) -> str:
        return (self.dossier / "data" / "serveur.log").read_text(encoding="utf-8")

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
        # Ni l'écraser dans le dos de qui lance.
        self.assertEqual(self.jeton_env(), FAIBLE)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/?token={FAIBLE}"), 200)

    def test_nouveau_jeton_ecrit_affiche_et_redemarre(self):
        self.assertEqual(self.lancer().returncode, 0)
        avant = self.env.read_text(encoding="utf-8")

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        jeton = self.jeton_env()
        self.assertIsNotNone(jeton)
        self.assertNotEqual(jeton, FAIBLE)
        self.assertGreaterEqual(len(jeton), 32)
        self.assertRegex(jeton, r"^[A-Za-z0-9_-]+$")

        # Affiché, avec l'adresse complète, prête à coller dans le téléphone.
        adresse = f"http://127.0.0.1:{self.port}/?token={jeton}"
        self.assertIn(jeton, resultat.stdout)
        self.assertIn(adresse, resultat.stdout)

        # Rien d'autre n'a bougé dans .env, et les droits sont gardés.
        attendu = avant.replace(f"OBSIA_UI_TOKEN={FAIBLE}", f"OBSIA_UI_TOKEN={jeton}")
        self.assertEqual(self.env.read_text(encoding="utf-8"), attendu)
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list((self.dossier / "data").glob(".env.neuf*")), [])

        # Le serveur a été relu : nouveau jeton accepté, ancien refusé.
        self.assertEqual(code_http(adresse), 200)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/?token={FAIBLE}"), 401)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/"), 401)

        # Le journal a bien reçu la vie du serveur — et jamais le jeton.
        journal = self.journal()
        self.assertIn("OBSIA-UI", journal)
        self.assertNotIn(jeton, journal)
        self.assertNotIn(FAIBLE, journal)

    def test_export_et_indentation_reconnus_sans_ancien_jeton_dormant(self):
        """Les trois formes d'affectation, et pas une seule ligne laissée en arrière.

        Ne reconnaître que « OBSIA_UI_TOKEN=… » laisserait « export
        OBSIA_UI_TOKEN=… » intact : l'ancien jeton dormirait dans le fichier,
        en contradiction avec le neuf. Le préfixe de chaque ligne est gardé.
        """
        self.env.write_text(
            "# .env du test\n"
            "OBSIA_UI_MODELES_CLE=cle-factice\n"
            f"export  OBSIA_UI_TOKEN={FAIBLE}\n"
            f"    OBSIA_UI_TOKEN={FAIBLE}\n",
            encoding="utf-8",
        )

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        jeton = self.jeton_env()
        self.assertIsNotNone(jeton)
        self.assertGreaterEqual(len(jeton), 32)
        contenu = self.env.read_text(encoding="utf-8")
        self.assertEqual(contenu.count("OBSIA_UI_TOKEN="), 2)
        self.assertIn(f"export  OBSIA_UI_TOKEN={jeton}", contenu)
        self.assertIn(f"    OBSIA_UI_TOKEN={jeton}", contenu)
        # L'ancien jeton n'est plus nulle part : ni en valeur, ni en doublon.
        self.assertNotIn(FAIBLE, contenu)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/?token={jeton}"), 200)
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/?token={FAIBLE}"), 401)

    def test_ligne_ajoutee_quand_elle_manque(self):
        self.env.write_text("# aucun jeton ici\nOBSIA_UI_MODELES_CLE=cle-factice\n")

        resultat = self.lancer("nouveau-jeton")
        self.assertEqual(resultat.returncode, 0, resultat.stderr)

        jeton = self.jeton_env()
        self.assertIsNotNone(jeton)
        self.assertGreaterEqual(len(jeton), 32)
        contenu = self.env.read_text(encoding="utf-8")
        self.assertIn("# aucun jeton ici", contenu)
        self.assertIn("OBSIA_UI_MODELES_CLE=cle-factice", contenu)
        self.assertEqual(contenu.splitlines()[-1], f"OBSIA_UI_TOKEN={jeton}")
        self.assertEqual(code_http(f"http://127.0.0.1:{self.port}/?token={jeton}"), 200)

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

    def test_usage_nomme_la_commande(self):
        resultat = self.lancer("inconnue")
        self.assertNotEqual(resultat.returncode, 0)
        self.assertIn("nouveau-jeton", resultat.stderr)


if __name__ == "__main__":
    # Le traceur de couverture relance ce fichier avec ses propres arguments :
    # on ne laisse pas unittest les prendre pour des noms de tests. Le code de
    # sortie reste celui qu'attend la mesure.
    programme = unittest.main(argv=[sys.argv[0]], exit=False, verbosity=2)
    sys.exit(0 if programme.result.wasSuccessful() else 1)
