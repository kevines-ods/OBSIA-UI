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
# Le jeton du service : long, comme un vrai.
JETON = "jeton-commun-assez-long-pour-servir-0123456789ab"


class PreparationSecrets:
    """Deux fichiers chiffrés factices, un `.env` de réglages, un faux serveur.

    Pas un `TestCase` : c'est de la mise en place, prêtée aux suites qui parlent
    des secrets — les épreuves vivent dans les classes qui l'emploient, pour
    qu'aucune ne se rejoue chez les autres.
    """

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
            '    "${OBSIA_FICHIER_DE_SERVICE:+TEMOIN-VU}" \\\n'
            '    "JETON-LONGUEUR-${#OBSIA_UI_TOKEN}" \\\n'
            '    "CLE-LONGUEUR-${#OBSIA_UI_OPENAI_API_KEY}"\n',
            encoding="utf-8",
        )
        python.chmod(0o755)
        return texte

    def setUp(self):
        super().setUp()
        self.sops = fake_sops.installer(str(self.dossier / "sops"))
        self.commun = os.path.join(self.sops.config, "secrets.enc.yaml")
        self.service = self.sops.fichier

    def preparer(self, commun=None, service=None, avec_jeton=True, jeton_env=None, cle_env=None) -> None:
        """Les deux fichiers chiffrés (factices), et un .env de réglages seuls.

        Le jeton vit dans le fichier commun, comme sur une machine à jour ; au
        besoin, `avec_jeton=False` le laisse absent des fichiers, `jeton_env`
        le remet dans .env pour éprouver la transition.
        """
        if commun is not None and avec_jeton:
            commun = dict(commun, OBSIA_UI_TOKEN=JETON)
        for chemin, contenu in ((self.commun, commun), (self.service, service)):
            if contenu is None:
                Path(chemin).unlink(missing_ok=True)
            else:
                fake_sops.ecrire_fichier(chemin, contenu)
        lignes = [
            "# .env du test — jamais celui du vrai projet\n",
            "# Aucun secret ici : ils vivent dans les fichiers chiffrés.\n",
            "OBSIA_UI_MODELES_CLE=cle-factice\n",
            f'PATH="{self.sops.bacs}:$PATH"\n',
            f"OBSIA_UI_FICHIER_SECRETS_COMMUN={self.commun}\n",
            f"OBSIA_UI_FICHIER_SECRETS={self.service}\n",
            f"OBSIA_FAUX_SOPS_JOURNAL={self.sops.journal}\n",
        ]
        if jeton_env is not None:
            lignes.append(f"OBSIA_UI_TOKEN={jeton_env}\n")
        if cle_env is not None:
            lignes.append(f"OBSIA_UI_OPENAI_API_KEY={cle_env}\n")
        self.env.write_text("".join(lignes), encoding="utf-8")
        self.env.chmod(0o600)

    def execs(self):
        return [appel for appel in fake_sops.appels(self.sops) if appel["appel"] == "exec-env"]

    def execs_du_serveur(self):
        """Les injections qui finissent par lancer l'application — le contrôle du
        jeton passe par le même outil, sans lancer l'application."""
        return [appel for appel in self.execs() if "obsia_ui" in " ".join(appel["arguments"])]


class LanceurEtSecrets(PreparationSecrets, socle.OutilsDuLanceur):
    """Le mode `service` du lanceur, avec un faux sops et deux fichiers factices."""


    # ------------------------------------------------------------- les refus

    @socle.avant_les_outils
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

    @socle.avant_les_outils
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

    @socle.avant_les_outils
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

    @socle.avant_les_outils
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

    @socle.avant_les_outils
    def test_une_cle_imbriquee_dans_le_fichier_commun_est_nommee(self):
        """Un bloc YAML sous une clé n'a pas de forme `nom=valeur` : sops le
        refuse alors que la clé age est bonne. Le refus nomme la clé fautive et
        dit comment aplatir — accuser la clé age enverrait chercher ailleurs."""
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
        )
        with open(self.commun, "a", encoding="utf-8") as f:
            f.write("ntfy:\n    alertes-hote: " + COMMUN + "\n")

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("« ntfy »", resultat.stderr)
        self.assertIn("sops edit " + self.commun, resultat.stderr)
        self.assertNotIn("clé age", resultat.stderr)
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
        execs = self.execs_du_serveur()
        self.assertEqual(len(execs), 2, execs)
        self.assertEqual(execs[0]["arguments"][1], self.commun)
        self.assertEqual(execs[1]["arguments"][1], self.service)
        self.assertIn(self.service, execs[0]["arguments"][2])
        self.assertIn("obsia_ui", execs[1]["arguments"][2])

        # Ni sur la sortie, ni dans le journal des appels : aucune valeur.
        sortie = resultat.stdout + resultat.stderr
        journal = Path(self.sops.journal).read_text(encoding="utf-8")
        for valeur in (COMMUN, SERVICE, JETON):
            self.assertNotIn(valeur, sortie)
            self.assertNotIn(valeur, journal)

    # ------------------------------------------------------- le jeton

    def test_le_jeton_se_lit_dans_l_environnement_injecte_pas_dans_le_env(self):
        """Un jeton court dans .env ne doit plus rien décider.

        La longueur vient de l'environnement que sops construit : le jeton du
        fichier commun est long, celui de .env est court, et le serveur reçoit
        bien celui du fichier — sans le moindre avertissement de longueur.
        """
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN, "OBSIA_UI_TOKEN": JETON},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            jeton_env="ab12",
        )

        resultat = self.lancer("service")
        self.assertEqual(resultat.returncode, 0, resultat.stdout + resultat.stderr)
        sortie = resultat.stdout + resultat.stderr

        # Le jeton du fichier l'emporte, et il est assez long : pas d'alerte.
        self.assertIn("JETON-LONGUEUR-48", sortie)
        self.assertNotIn("trop court", sortie)
        # La ligne restée dans .env est dite, sans valeur, avec de quoi l'ôter.
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn(self.env.name, sortie)
        self.assertNotIn(JETON, sortie)
        self.assertNotIn("ab12", sortie)

    @socle.avant_les_outils
    def test_un_jeton_reste_dans_le_env_est_dit_et_jamais_recopie(self):
        """Le repli de transition : le lanceur le dit, donne la commande, et
        s'arrête — sans jamais recopier la valeur lui-même."""
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            avec_jeton=False,
            jeton_env=JETON,
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn(str(self.env), sortie)
        # La commande de migration du dépôt — pas la valeur, et plus de
        # one-liner à recopier : les gardes (vide, relecture) vivent dans `migrer-secrets`.
        self.assertIn("migrer-secrets", sortie)
        self.assertIn(str(self.commun), sortie)
        self.assertIn("nouveau-jeton", sortie)
        self.assertNotIn(JETON, sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        # Rien n'a été lancé, rien n'a été recopié : .env garde sa ligne, le
        # fichier commun ne reçoit rien.
        self.assertEqual(self.execs(), [])
        self.assertIn(f"OBSIA_UI_TOKEN={JETON}", self.env.read_text(encoding="utf-8"))
        self.assertNotIn("OBSIA_UI_TOKEN", fake_sops.lire(self.commun))

    @socle.avant_les_outils
    def test_un_jeton_absent_des_fichiers_arrete_et_propose_nouveau_jeton(self):
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            avec_jeton=False,
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn("nouveau-jeton", sortie)
        self.assertIn(str(self.commun), sortie)
        self.assertIn(str(self.service), sortie)
        self.assertNotIn("FAUX-SERVEUR-A-LANCE", resultat.stdout)
        self.assertEqual(self.execs_du_serveur(), [])

    def test_la_cle_des_modeles_reste_dans_le_env_est_dite_et_le_fichier_fait_foi(self):
        """Les deux secrets suivent la même règle : .env n'en porte plus.

        La clé du fichier chiffré l'emporte (longueur distincte, jamais la
        valeur), et la commande de migration est donnée sans la citer.
        """
        self.preparer(
            commun={"OBSIA_UI_TOKEN": JETON, "OBSIA_UI_OPENAI_API_KEY": "cle-du-fichier-chiffre-longue-123"},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            cle_env="sk-dans-le-env",
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)

        self.assertIn("OBSIA_UI_OPENAI_API_KEY", sortie)
        self.assertIn("l'emporte", sortie)
        self.assertIn("migrer-secrets", sortie)
        self.assertNotIn("sk-dans-le-env", sortie)
        self.assertNotIn("cle-du-fichier-chiffre-longue-123", sortie)
        # Le serveur a reçu la clé du fichier : sa longueur le dit.
        self.assertIn("CLE-LONGUEUR-33", sortie)

    def test_la_cle_des_modeles_seule_dans_le_env_recoit_sa_commande_de_migration(self):
        self.preparer(
            commun={"OBSIA_UI_TOKEN": JETON, "OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            cle_env="sk-dans-le-env",
        )

        resultat = self.lancer("service")
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)

        self.assertIn("OBSIA_UI_OPENAI_API_KEY", sortie)
        self.assertIn("migrer-secrets", sortie)
        self.assertIn(str(self.commun), sortie)
        self.assertNotIn("sk-dans-le-env", sortie)
        # Le repli factice prend sa place, sans dépendre de .env.
        self.assertIn("CLE-LONGUEUR-15", sortie)

    # ------------------------------------------------------ installer-unite

    def installer_unite(self) -> tuple[subprocess.CompletedProcess, Path]:
        """`installer-unite` sans toucher au gestionnaire de la machine : un faux
        `systemctl`, et l'unité écrite dans un XDG jetable."""
        faux = Path(self.sops.bacs) / "systemctl"
        faux.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        faux.chmod(0o755)
        xdg = self.dossier / "config"
        avant = os.environ.get("XDG_CONFIG_HOME")
        os.environ["XDG_CONFIG_HOME"] = str(xdg)
        try:
            return self.lancer("installer-unite"), xdg
        finally:
            if avant is None:
                os.environ.pop("XDG_CONFIG_HOME", None)
            else:
                os.environ["XDG_CONFIG_HOME"] = avant

    def test_installer_unite_ne_recopie_pas_un_jeton_perime_du_env(self):
        """installer-unite ne déchiffre pas les valeurs — mais elle doit lire les
        NOMS.

        Sinon elle affirme que le jeton est absent des deux fichiers alors qu'il
        est dans le fichier commun, et imprime la commande de migration, qui
        recopierait la valeur périmée du .env par-dessus le jeton courant.
        """
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN, "OBSIA_UI_TOKEN": JETON},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            jeton_env="jeton-perime-du-env",
        )

        resultat, xdg = self.installer_unite()
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)

        # Rien qui recopie une valeur périmée par-dessus le jeton courant.
        self.assertNotIn("sops set --value-stdin", sortie)
        self.assertNotIn("sops --encrypt", sortie)
        self.assertNotIn("absent des deux fichiers", sortie)
        # Le message est juste : le jeton est dans le fichier chiffré, il n'est
        # simplement plus lu dans .env — et la ligne reste à retirer.
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn("le fichier chiffré fait foi", sortie)
        self.assertIn("migrer-secrets", sortie)
        # Jamais une valeur.
        self.assertNotIn(JETON, sortie)
        self.assertNotIn("jeton-perime-du-env", sortie)
        # L'unité s'écrit quand même : installer-unite n'a pas été empêchée.
        self.assertEqual(len(list(xdg.rglob(f"{self.nom_unite}.service"))), 1)

    def test_installer_unite_ne_dit_rien_d_un_fichier_qu_elle_n_a_pas_lu(self):
        """Un fichier qui ne se déchiffre pas : elle n'affirme rien et n'imprime
        aucune commande — elle ne sait pas ce que le fichier porte."""
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN},
            service={"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
            avec_jeton=False,
            jeton_env="jeton-seulement-dans-le-env",
        )
        Path(self.commun).write_text("pas un fichier chiffré\n", encoding="utf-8")

        resultat, _ = self.installer_unite()
        sortie = resultat.stdout + resultat.stderr

        self.assertNotIn("absent des deux fichiers", sortie)
        self.assertNotIn("sops set --value-stdin", sortie)
        self.assertNotIn("sops --encrypt", sortie)
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn("n'ont pas pu être lus", sortie)
        self.assertNotIn("jeton-seulement-dans-le-env", sortie)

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
