"""La migration des secrets restés dans .env — une commande, des gardes testées.

D'une machine existante, le jeton (et parfois une vraie clé de modèles) traîne
encore dans `.env`. Le verser à la main dans le fichier commun chiffré est un
enchaînement de pièges : une redirection `>` **tronque** un fichier existant et
emporte tous les secrets de la machine ; une valeur vide écrite puis effacée de
`.env` est **perdue** ; retirer la ligne avant d'avoir vérifié que le fichier la
porte, c'est effacer la seule copie.

`./lancer-obsia-ui.sh migrer-secrets` applique ces gardes dans le code :

- le fichier commun n'est **jamais recréé** : créé seulement s'il manque
  (chiffrement posé par `ln`), sinon complété par `sops set --value-stdin` ;
- les lignes **commentées** de `.env` ne sont pas lues, et une valeur lue mais
  **vide se saute** — en le disant, sa ligne reste en place : la configuration
  livrée (`.env` copié de `.env.example`) en porte une, et le jeton, lui, est
  valide ; sortir en erreur obligerait à toucher un secret vide ;
- un nom **déjà** dans le fichier chiffré n'est pas réécrit depuis `.env` ;
- les noms sont **relus** du fichier avant tout retrait : un nom qu'on n'y
  retrouve pas interdit le retrait ;
- le retrait emporte aussi les lignes commentées (`# OBSIA_UI_TOKEN=…`).

`.env.example`, lui, ne doit livrer **aucun** secret affecté, même vide : une
affectation vide est déjà une valeur dans `.env`, et c'est ce qui a fait refuser
la migration sur une configuration fraîche.

Aucune valeur ne sort : ni sur la sortie, ni dans les arguments consignés par le
faux sops.
"""

import subprocess
import sys
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import fake_sops  # noqa: E402
import test_nouveau_jeton as socle  # noqa: E402

# Des valeurs reconnaissables : si l'une ressort, ces tests le voient.
COMMUN = "valeur-commune-a-ne-jamais-sortir-1001"
JETON = "jeton-du-env-assez-long-pour-migrer-0123456789ab"
JETON_COURANT = "jeton-deja-range-dans-le-fichier-chiffre-9876"
CLE = "cle-des-modeles-dans-le-env-a-migrer"


class Migration(socle.OutilsDuLanceur):
    """`migrer-secrets` sur un faux sops et des fichiers factices."""

    def preparer(self, commun=None, jeton_env=None, cle_env=None, commentaires=True) -> None:
        """Les deux fichiers chiffrés, puis un .env qui porte encore les secrets."""
        if commun is not None:
            fake_sops.ecrire_fichier(self.commun, commun)
        fake_sops.ecrire_fichier(self.service, {"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM})
        lignes = [
            "# .env du test — jamais celui du vrai projet\n",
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
        if commentaires:
            lignes.append("# le jeton est un secret, il ne vit pas ici\n")
        self.env.write_text("".join(lignes), encoding="utf-8")
        self.env.chmod(0o600)

    def lignes_du_jeton_env(self) -> list[str]:
        return [
            ligne
            for ligne in self.env.read_text(encoding="utf-8").splitlines()
            if "OBSIA_UI_TOKEN=" in ligne
        ]

    def sortie(self, resultat) -> str:
        return resultat.stdout + resultat.stderr

    # ------------------------------------------------------- la migration

    def test_ne_tronque_jamais_un_fichier_commun_existant(self):
        """Le fichier commun porte déjà un secret : il ne doit pas y passer.

        Une redirection `>` sur un fichier existant l'aurait vidé — et, avec lui,
        tous les secrets que la machine y range.
        """
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, jeton_env=JETON)

        resultat = self.lancer("migrer-secrets")
        self.assertEqual(resultat.returncode, 0, self.sortie(resultat))

        valeurs = fake_sops.lire(self.commun)
        self.assertEqual(valeurs.get("OBSIA_UI_TOKEN"), JETON)
        self.assertEqual(valeurs.get("OBSIA_TEST_COMMUN"), COMMUN, "le fichier a été tronqué")
        # Et la ligne quitte le .env, commentaires compris.
        self.assertEqual(self.lignes_du_jeton_env(), [])
        sortie = self.sortie(resultat)
        self.assertNotIn(JETON, sortie)
        self.assertNotIn(COMMUN, sortie)

    def test_une_valeur_vide_se_saute_et_le_jeton_valide_est_verse(self):
        """Une clé des modèles vide ne bloque plus la migration du jeton.

        La configuration livrée arrive ainsi : `.env` copié de `.env.example`,
        clé des modèles affectée à vide. Refuser la migration obligerait à
        toucher un secret vide pour ranger un jeton, lui, valide.
        """
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, jeton_env=JETON, cle_env="")

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("rien à verser", sortie)
        self.assertIn("OBSIA_UI_OPENAI_API_KEY", sortie)
        # Le jeton valide est versé, et sa ligne quitte le .env…
        valeurs = fake_sops.lire(self.commun)
        self.assertEqual(valeurs.get("OBSIA_UI_TOKEN"), JETON)
        self.assertEqual(valeurs.get("OBSIA_TEST_COMMUN"), COMMUN)
        self.assertEqual(self.lignes_du_jeton_env(), [])
        # … la clé vide, non : rien n'est écrit et sa ligne reste en place.
        self.assertNotIn("OBSIA_UI_OPENAI_API_KEY", valeurs)
        self.assertIn("OBSIA_UI_OPENAI_API_KEY=", self.env.read_text(encoding="utf-8"))
        self.assertNotIn(JETON, sortie)

    def test_un_env_copie_de_l_exemple_ne_bloque_pas(self):
        """Le cas livré : `.env` copié de `.env.example`, aucun secret dedans."""
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, cle_env="")
        self.env.write_text(
            self.env.read_text(encoding="utf-8")
            + f"# OBSIA_UI_TOKEN={JETON}\n",  # ce que l'exemple montre, commenté
            encoding="utf-8",
        )

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("rien à verser", sortie)
        # Rien n'est écrit, et rien n'est retiré du .env.
        self.assertNotIn("OBSIA_UI_TOKEN", fake_sops.lire(self.commun))
        contenu = self.env.read_text(encoding="utf-8")
        self.assertIn("OBSIA_UI_OPENAI_API_KEY=", contenu)
        self.assertIn(f"# OBSIA_UI_TOKEN={JETON}\n", contenu)
        self.assertNotIn(JETON, sortie)

    def test_l_exemple_ne_porte_aucun_secret_affecte(self):
        """`.env.example` ne doit pas livrer de secret affecté, même vide.

        Une ligne vide affectée est déjà une valeur de secret dans `.env`, et
        c'est le cas qui a fait refuser la migration sur une configuration
        fraîche : on la commente, comme le reste du fichier l'annonce.
        """
        texte = (socle.RACINE / ".env.example").read_text(encoding="utf-8")
        affectees = [
            ligne for ligne in texte.splitlines() if not ligne.lstrip().startswith("#")
        ]
        for variable in ("OBSIA_UI_TOKEN", "OBSIA_UI_OPENAI_API_KEY", "OBSIA_UI_NTFY_JETON"):
            self.assertFalse(
                [ligne for ligne in affectees if ligne.startswith(variable + "=")],
                f"{variable} est affecté dans .env.example",
            )
            self.assertIn(
                f"# {variable}=", texte, f"{variable} n'est même pas montré, commenté"
            )

    def test_les_lignes_commentees_ne_sont_pas_lues(self):
        """`# OBSIA_UI_TOKEN=…` n'est pas une affectation : rien à migrer."""
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN})
        self.env.write_text(
            self.env.read_text(encoding="utf-8") + f"# OBSIA_UI_TOKEN={JETON}\n",
            encoding="utf-8",
        )

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)

        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("Rien à migrer", sortie)
        self.assertIn("commentées", sortie)
        self.assertNotIn("OBSIA_UI_TOKEN", fake_sops.lire(self.commun))
        self.assertNotIn(JETON, sortie)

    def test_rien_n_est_retire_si_le_fichier_ne_porte_pas_le_nom_apres_ecriture(self):
        """Le retrait vient APRÈS la vérification, jamais avant.

        Premier piège : un `sops set` qui réussit sans écrire. La ligne du .env
        doit rester — c'est la seule copie du secret.
        """
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, jeton_env=JETON)
        # Un sops muet sur `set` : il prétend écrire et ne touche à rien.
        # Il lit son entrée, comme le vrai : sorti trop tôt, il ferait échouer
        # l'écriture d'en face (`pipefail`), et l'épreuve rougirait au hasard.
        muet = self.dossier / "sops-muet"
        muet.mkdir()
        (muet / "sops").write_text(
            "#!/bin/sh\nif [ \"$1\" = set ]; then cat >/dev/null; exit 0; fi\nexec \""
            + str(Path(self.sops.bacs) / "sops")
            + '" "$@"\n',
            encoding="utf-8",
        )
        (muet / "sops").chmod(0o755)
        self.env.write_text(
            self.env.read_text(encoding="utf-8").replace(
                f'PATH="{self.sops.bacs}:$PATH"', f'PATH="{muet}:{self.sops.bacs}:$PATH"'
            ),
            encoding="utf-8",
        )

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)

        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_TOKEN", sortie)
        self.assertIn("n'a pas été retrouvé", sortie)
        # La seule copie est intacte.
        self.assertIn(f"OBSIA_UI_TOKEN={JETON}", self.env.read_text(encoding="utf-8"))
        self.assertNotIn(JETON, sortie)

    def test_le_retrait_emporte_les_lignes_commentees(self):
        """Toutes les formes, ou l'ancien jeton reste en clair dans .env."""
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN})
        self.env.write_text(
            self.env.read_text(encoding="utf-8")
            + f"export  OBSIA_UI_TOKEN={JETON}\n"
            + f"    OBSIA_UI_TOKEN={JETON}\n"
            + f"# OBSIA_UI_TOKEN={JETON}\n",
            encoding="utf-8",
        )

        resultat = self.lancer("migrer-secrets")
        self.assertEqual(resultat.returncode, 0, self.sortie(resultat))

        self.assertEqual(fake_sops.lire(self.commun).get("OBSIA_UI_TOKEN"), JETON)
        self.assertEqual(self.lignes_du_jeton_env(), [])
        contenu = self.env.read_text(encoding="utf-8")
        self.assertNotIn(JETON, contenu)
        # Le reste du fichier n'a pas bougé.
        self.assertIn("OBSIA_UI_MODELES_CLE=cle-factice", contenu)

    def test_un_jeton_deja_range_n_est_pas_ecrase_par_une_valeur_perimee(self):
        """Le fichier chiffré fait foi : `.env` n'écrase pas le jeton courant."""
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": COMMUN, "OBSIA_UI_TOKEN": JETON_COURANT},
            jeton_env=JETON,
        )

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)
        self.assertEqual(resultat.returncode, 0, sortie)

        self.assertEqual(fake_sops.lire(self.commun).get("OBSIA_UI_TOKEN"), JETON_COURANT)
        self.assertIn("déjà", sortie)
        # La ligne périmée quitte le .env, puisqu'on a vérifié que le fichier
        # porte le nom.
        self.assertEqual(self.lignes_du_jeton_env(), [])
        self.assertNotIn(JETON, sortie)
        self.assertNotIn(JETON_COURANT, sortie)

    def test_aucune_valeur_dans_les_arguments_ni_sur_la_sortie(self):
        self.preparer(commun={"OBSIA_TEST_COMMUN": COMMUN}, jeton_env=JETON, cle_env=CLE)

        resultat = self.lancer("migrer-secrets")
        sortie = self.sortie(resultat)
        self.assertEqual(resultat.returncode, 0, sortie)

        valeurs = fake_sops.lire(self.commun)
        self.assertEqual(valeurs.get("OBSIA_UI_TOKEN"), JETON)
        self.assertEqual(valeurs.get("OBSIA_UI_OPENAI_API_KEY"), CLE)
        for valeur in (JETON, CLE, COMMUN):
            self.assertNotIn(valeur, sortie)
            self.assertNotIn(valeur, Path(self.sops.journal).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
