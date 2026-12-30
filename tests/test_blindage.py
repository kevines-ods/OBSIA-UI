"""Le jeton ne se lit pas depuis un processus du même utilisateur.

Un agent ACP tourne sous le compte du service. Son environnement était propre,
mais celui du service se relisait dans `/proc/<pid>/environ` : l'agent pouvait
prendre le jeton et accepter ses propres demandes. Un vrai service est lancé
ici, et un enfant du test — même utilisateur — tente la lecture.

Root lit tout, quoi qu'on règle : lancée en root, la suite fait tourner le
service et le lecteur sous `nobody`.

    python3 tests/test_blindage.py
"""

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
sys.path.insert(0, str(RACINE / "tests"))

import fake_sops  # noqa: E402
import test_lanceur_secrets as socle  # noqa: E402
import test_nouveau_jeton as base  # noqa: E402

JETON = "FAUX-JETON-DU-TEST-DE-BLINDAGE"
LINUX = sys.platform.startswith("linux")
#: Sous root, un compte ordinaire pour le service comme pour le lecteur.
COMPTE = {"user": 65534, "group": 65534, "extra_groups": []} if LINUX and os.geteuid() == 0 else {}


def lire_environ(pid: int) -> str:
    """Ce qu'un autre processus du même utilisateur lit, ou « refusé »."""
    code = ("import sys\ntry:\n print(open(f'/proc/{sys.argv[1]}/environ').read())\n"
            "except PermissionError:\n print('refusé')")
    return subprocess.run([sys.executable, "-c", code, str(pid)], capture_output=True, text=True,
                          timeout=30, cwd="/", **COMPTE).stdout


@unittest.skipUnless(LINUX, "/proc : Linux seulement")
class LeServiceEnMarche(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory(prefix="obsia-blindage-", dir="/tmp")
        self.addCleanup(dossier.cleanup)
        self.racine = Path(dossier.name)
        # Une copie : le compte ordinaire ne lit pas forcément le dépôt.
        subprocess.run(["cp", "-r", str(RACINE / "obsia_ui"), str(self.racine)], check=True)
        (self.racine / "coffre" / "OBSIA" / "IA" / "agents").mkdir(parents=True)
        subprocess.run(["chmod", "-R", "a+rwX", str(self.racine)], check=True)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.racine), "PYTHONUNBUFFERED": "1",
                    "OBSIA_UI_TOKEN": JETON, "OBSIA_VAULT_PATH": str(self.racine / "coffre"),
                    "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": str(base.port_libre()),
                    "OBSIA_UI_DATA": str(self.racine / "data")}

    def lancer(self, *argv):
        proc = subprocess.Popen([sys.executable, *argv], cwd=self.racine, env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **COMPTE)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_le_jeton_du_service_ne_se_lit_pas(self):
        # Le témoin : sans blindage, la même lecture rend le jeton.
        temoin = self.lancer("-c", "print('prêt'); import time; time.sleep(60)")
        self.assertEqual(temoin.stdout.readline().strip(), "prêt")
        self.assertIn(JETON, lire_environ(temoin.pid), "le témoin ne prouve rien")

        service = self.lancer("-m", "obsia_ui")
        self.assertIn("à l'écoute", service.stdout.readline())
        self.assertEqual(lire_environ(service.pid).strip(), "refusé")
        # Et le service marche toujours, jeton compris.
        adresse = f"http://127.0.0.1:{self.env['OBSIA_UI_PORT']}/sessions"
        demande = urllib.request.Request(adresse, headers={"Authorization": f"Bearer {JETON}"})
        with urllib.request.urlopen(demande, timeout=10) as reponse:
            self.assertEqual(reponse.status, 200)

    def test_un_enfant_n_herite_ni_du_jeton_ni_du_blindage(self):
        """Le blindage tombe à l'exec : un agent, un bac restent ordinaires."""
        code = ("import subprocess, sys\nfrom obsia_ui import blindage\n"
                "assert blindage.fermer_le_processus()\nblindage.oublier_le_jeton()\n"
                "p = subprocess.Popen([sys.executable, '-c', 'import os, time; "
                "print(os.getpid(), \"OBSIA_UI_TOKEN\" in os.environ, flush=True); time.sleep(60)'])\n"
                "p.wait()")
        parent = self.lancer("-c", code)
        pid, porte = parent.stdout.readline().split()
        self.addCleanup(os.kill, int(pid), 9)
        self.assertEqual(porte, "False")
        self.assertIn("PATH=", lire_environ(int(pid)))


@unittest.skipUnless(LINUX, "pty : Linux seulement")
class LeTerminal(unittest.TestCase):
    def test_le_shell_ne_recoit_aucun_reglage_de_l_interface(self):
        """… mais garde le chemin du coffre, dont ses scripts ont besoin."""
        from unittest import mock

        from obsia_ui import terminal
        with mock.patch.dict(os.environ, {"OBSIA_UI_CLE_ESSAI": "valeur", "OBSIA_VAULT_PATH": "vu"}):
            shell = terminal.Terminal(shell="/bin/sh")
        self.addCleanup(shell.fermer)
        shell.ecrire(b"echo \"[$OBSIA_VAULT_PATH|$OBSIA_UI_CLE_ESSAI]\"\n")
        lu, fin = "", time.monotonic() + 10
        while "[vu|]" not in lu and "[vu|valeur]" not in lu and time.monotonic() < fin:
            lu = shell.lire(0).octets.decode("utf-8", "replace")
            time.sleep(0.05)
        self.assertIn("[vu|]", lu)


class LeLanceur(socle.PreparationSecrets, base.OutilsDuLanceur):
    """Le mode `service` ne laisse ni shell ni sops entre systemd et le serveur."""

    def setUp(self):
        super().setUp()
        self.preparer(commun={"OBSIA_TEST_COMMUN": "x"}, 
                      service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM})

    def test_chaque_etage_se_remplace(self):
        resultat = self.lancer("service")
        self.assertIn("FAUX-SERVEUR-A-LANCE", resultat.stdout, resultat.stderr)
        appels = self.execs_du_serveur()
        self.assertEqual(len(appels), 2, appels)
        self.assertTrue(all(a["meme_processus"] for a in appels), appels)
        self.assertTrue(all(re.match(r"exec ", a["arguments"][-1]) for a in appels), appels)

    def test_un_vieux_sops_sert_encore_et_le_dit(self):
        programme = Path(self.sops.bacs) / "sops"
        texte = programme.read_text(encoding="utf-8")
        self.assertIn("   --same-process   run", texte)
        programme.write_text(texte.replace("   --same-process   run", "   run"), encoding="utf-8")
        resultat = self.lancer("service")
        self.assertIn("ne connaît pas --same-process", resultat.stderr)
        self.assertIn("FAUX-SERVEUR-A-LANCE", resultat.stdout, resultat.stderr)
        appels = self.execs_du_serveur()
        self.assertFalse(any(a["meme_processus"] for a in appels))


if __name__ == "__main__":
    unittest.main()
