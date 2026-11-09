"""Le lanceur et les secrets de la machine — deux fichiers, aucune valeur dite.

Contrat §4, solution §5 : un secret vit dans un fichier chiffré sops+age et
s'injecte par l'environnement. Il y a deux fichiers, et c'est le lanceur qui
les fait vivre ensemble, parce que lui seul détient la clé :

- il **compare les noms** de variables du fichier commun et du fichier de
  service, sans jamais garder ni dire une valeur : un nom présent des deux côtés
  arrêterait le lancement, avec la variable et les deux fichiers nommés ;
- un fichier de service absent arrête le lancement et donne la commande qui le
  crée — le témoin seul, chiffré par flux, aucun clair sur le disque ;
- il empile ensuite les deux déchiffrements autour de `python -m obsia_ui`
  (commun puis service), et le serveur reçoit bien les deux, témoin compris.

Les chemins se déplacent par variables (`OBSIA_UI_FICHIER_SECRETS_COMMUN`,
`OBSIA_UI_FICHIER_SECRETS`) : c'est ce qui permet à ces tests de travailler sur
un faux sops et des fichiers factices dans un dossier temporaire — jamais la
vraie clé, jamais `~/.config`.

Le script éprouvé est une **copie** de `lancer-obsia-ui.sh` réglée sur le
dossier du test, comme le fait déjà `tests/test_nouveau_jeton.py` : un réglage
renommé fait échouer ce fichier bruyamment plutôt que de le laisser passer à
côté. Le venv y porte un faux serveur, qui dit ce qu'il reçoit — des marques,
jamais des valeurs — et rend la main pour que le test se termine.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import fake_sops  # noqa: E402
import test_nouveau_jeton as socle  # noqa: E402

SCRIPT = ICI.parent / "lancer-obsia-ui.sh"

# Des valeurs de test reconnaissables : si l'une ressort, le test le voit.
COMMUN = "valeur-commune-a-ne-jamais-sortir-0901"
SERVICE = "valeur-de-service-a-ne-jamais-sortir-0902"


class LanceurEtSecrets(socle.OutilsDuLanceur):
    """Le mode `service` du lanceur, avec un faux sops et deux fichiers factices."""

    def _script_de_test(self) -> str:
        texte = super()._script_de_test()
        # Le faux serveur : il dit ce qu'il reçoit, jamais ce que ça vaut.
        python = self.dossier / "venv" / "bin" / "python"
        python.write_text(
            "#!/bin/sh\n"
            'echo "FAUX-SERVEUR-A-LANCE"\n'
            'printf "%s\\n" \\\n'
            '    "${OBSIA_TEST_COMMUN:+COMMUN-VU}" \\\n'
            '    "${OBSIA_TEST_SERVICE:+SERVICE-VU}" \\\n'
            '    "${OBSIA_TEST_PARTAGE:+PARTAGE-VU}" \\\n'
            '    "${OBSIA_FICHIER_DE_SERVICE:+TEMOIN-VU}"\n',
            encoding="utf-8",
        )
        python.chmod(0o755)
        return texte

    def setUp(self):
        super().setUp()
        self.sops = fake_sops.installer(str(self.dossier / "sops"))
        self.commun = os.path.join(self.sops.config, "secrets.enc.yaml")
        self.service = self.sops.fichier

    def preparer(self, commun=None, service=None) -> None:
        """Les deux fichiers chiffrés (factices), et un .env qui les désigne."""
        for chemin, contenu in ((self.commun, commun), (self.service, service)):
            if contenu is None:
                Path(chemin).unlink(missing_ok=True)
            else:
                fake_sops.ecrire_fichier(chemin, contenu)
        self.env.write_text(
            "# .env du test — jamais celui du vrai projet\n"
            "OBSIA_UI_TOKEN=ab12\n"
            "OBSIA_UI_MODELES_CLE=cle-factice\n"
            f'PATH="{self.sops.bacs}:$PATH"\n'
            f"OBSIA_UI_FICHIER_SECRETS_COMMUN={self.commun}\n"
            f"OBSIA_UI_FICHIER_SECRETS={self.service}\n"
            f"OBSIA_FAUX_SOPS_JOURNAL={self.sops.journal}\n",
            encoding="utf-8",
        )
        self.env.chmod(0o600)

    def execs(self):
        return [appel for appel in fake_sops.appels(self.sops) if appel["appel"] == "exec-env"]

    # ------------------------------------------------------------- les refus

    def test_un_fichier_de_service_absent_arrete_et_dit_comment_le_creer(self):
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, service=None)

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertIn(self.service, resultat.stderr)
        # La commande de création est complète : le témoin, chiffré, par flux.
        self.assertIn("OBSIA_FICHIER_DE_SERVICE", resultat.stderr)
        self.assertIn("printf", resultat.stderr)
        self.assertIn("sops --encrypt", resultat.stderr)
        self.assertIn(fake_sops.CLE_PUBLIQUE_FACTICE, resultat.stderr)
        self.assertEqual(self.execs(), [])

    def test_un_nom_present_dans_les_deux_fichiers_arrete_net(self):
        self.preparer(
            commun={"OBSIA_TEST_PARTAGE": COMMUN},
            service={"OBSIA_TEST_PARTAGE": SERVICE, "OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_TEST_PARTAGE", sortie)
        self.assertIn(self.commun, sortie)
        self.assertIn(self.service, sortie)
        # Le nom, oui ; la valeur, jamais.
        self.assertNotIn(COMMUN, sortie)
        self.assertNotIn(SERVICE, sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertEqual(self.execs(), [])

    def test_un_fichier_de_service_d_un_autre_service_arrete(self):
        """L'unité injecte le fichier d'un voisin : les clés du voisin seraient
        recopiées dans ce fichier-là. Le nom du service est comparé."""
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": "autre-service-voisin"},
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn(self.service, sortie)
        self.assertIn("autre-service-voisin", sortie)
        self.assertIn("obsia-ui", sortie)
        self.assertNotIn(COMMUN, sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertEqual(self.execs(), [])

    def test_une_cle_de_fournisseur_dans_le_fichier_commun_arrete(self):
        """Le fichier commun n'est pas celui du service : une clé d'interface y
        serait recopiée lors de la réécriture, et le démarrage suivant
        échouerait pour doublon."""
        self.preparer(
            commun={"OBSIA_UI_CLE_aaaa1111bbbb": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": "obsia-ui"},
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_CLE_aaaa1111bbbb", sortie)
        self.assertIn(self.commun, sortie)
        self.assertIn("panneau Fournisseurs", sortie)
        # Le nom, oui ; la valeur, jamais.
        self.assertNotIn(COMMUN, sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertEqual(self.execs(), [])

    # ------------------------------------------------------- l'injection

    def test_les_deux_fichiers_sont_injectes_lun_dans_lautre(self):
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_TEST_SERVICE": SERVICE, "OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
        )

        resultat = self.lancer("service")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)

        for marque in ("FAUX-SERVEUR-A-LANCE", "COMMUN-VU", "SERVICE-VU", "TEMOIN-VU"):
            self.assertIn(marque, resultat.stdout)

        # Deux étages, dans l'ordre : le commun d'abord, le service dedans.
        execs = self.execs()
        self.assertEqual(len(execs), 2, execs)
        self.assertEqual(execs[0]["arguments"][1], self.commun)
        self.assertEqual(execs[1]["arguments"][1], self.service)
        self.assertIn(self.service, execs[0]["arguments"][2])
        self.assertIn("obsia_ui", execs[1]["arguments"][2])

        # Ni sur la sortie, ni dans le journal des appels : aucune valeur.
        sortie = resultat.stdout + resultat.stderr
        journal = Path(self.sops.journal).read_text(encoding="utf-8")
        for valeur in (COMMUN, SERVICE):
            self.assertNotIn(valeur, sortie)
            self.assertNotIn(valeur, journal)

    # ------------------------------------------------------- les emplacements

    def test_par_defaut_les_deux_fichiers_vivent_sous_la_configuration(self):
        """Rien de réglé : les deux fichiers sont là où le service les attend."""
        lignes = SCRIPT.read_text(encoding="utf-8").splitlines()
        debut = next(i for i, ligne in enumerate(lignes) if ligne.startswith("# --- Réglages"))
        fin = next(i for i in range(debut + 1, len(lignes)) if lignes[i].startswith("# ---"))
        dossier = Path(tempfile.mkdtemp(prefix="obsia-ui-secrets-"))
        self.addCleanup(shutil.rmtree, dossier, True)
        fichier = dossier / "reglages.sh"
        fichier.write_text(
            "\n".join(lignes[debut : fin + 1])
            + '\nprintf "%s\\n" "$SECRETS_COMMUN" "$SECRETS_SERVICE"\n',
            encoding="utf-8",
        )
        depart = {
            nom: valeur
            for nom, valeur in os.environ.items()
            if nom not in ("XDG_CONFIG_HOME", "OBSIA_UI_FICHIER_SECRETS",
                           "OBSIA_UI_FICHIER_SECRETS_COMMUN")
        }
        resultat = subprocess.run(
            ["bash", str(fichier)],
            capture_output=True,
            text=True,
            env={**depart, "XDG_CONFIG_HOME": str(dossier / "xdg")},
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 0, resultat.stderr)
        commun, service = resultat.stdout.strip().splitlines()
        self.assertEqual(commun, str(dossier / "xdg" / "obsia" / "secrets.enc.yaml"))
        self.assertEqual(
            service, str(dossier / "xdg" / "obsia" / "obsia-ui.secrets.enc.yaml")
        )


if __name__ == "__main__":
    programme = unittest.main(argv=[sys.argv[0]], exit=False, verbosity=2)
    sys.exit(0 if programme.result.wasSuccessful() else 1)
