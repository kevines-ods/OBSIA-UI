"""L'écoute vient du .env, et l'adresse publique est une URL — pas une valeur gravée.

Le lanceur gravait `HOTE="0.0.0.0"` (toutes les interfaces) et l'exportait
APRÈS avoir sourcé le .env : le .env mentait, seule une règle firewalld
retenait le LAN. Aucune attente n'est ajoutée, aucune reprise : le défaut
était dans le script, pas dans le temps.

Ce que ce test tient, une preuve par critère :
1. une **valeur d'écoute n'est jamais gravée** dans le lanceur — ni
   `HOTE="0.0.0.0"`, ni aucune autre : le réglage part vide et se remplit
   de `OBSIA_UI_HOST`, avec `127.0.0.1` pour défaut sûr (la boucle locale,
   pas toutes les interfaces) ;
2. **le serveur reçoit l'hôte du .env** — éprouvé de bout en bout par le
   mode `service` du vraie copie réglée : le faux serveur dit ce qu'il
   reçoit, jamais ce que ça vaut ;
3. **l'adresse publique est une URL de configuration** (`OBSIA_UI_PUBLIC_URL`),
   pas une concaténation scheme+hôte+port : aucune adresse publique en
   `http://$HOTE_PUBLIC:$PORT` ne reste dans le script, et la bannière dit
   l'URL, pas une adresse composée ; son défaut est le nom public qui rend
   la page (pas l'IP interne signée par une CA qu'aucun téléphone ne
   reconnaît) ;
4. **l'interface affichée ne dit plus que le jeton vit dans le .env** — il
   vit dans le fichier chiffré (sops+age), et la ligne le dit.
"""
import re
import sys
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import fake_sops  # noqa: E402
import test_nouveau_jeton as socle  # noqa: E402
import test_lanceur_secrets as secrets  # noqa: E402

SCRIPT = ICI.parent / "lancer-obsia-ui.sh"


class EcouteEtAdressePublique(unittest.TestCase):
    """Le texte du lanceur : aucune écoute gravée, aucune adresse composée."""

    def test_aucune_valeur_d_ecoute_gravee(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r'^HOTE="0\.0\.0\.0"', texte, re.MULTILINE),
                          "le lanceur grave encore HOTE=\"0.0.0.0\" : le .env ne décide de rien")
        self.assertIsNone(re.search(r'^HOTE="[^"]"', texte, re.MULTILINE),
                          "le lanceur grave encore une valeur d'écoute : elle doit venir de OBSIA_UI_HOST")

    def test_le_defaut_sur_est_la_boucle_locale(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("${OBSIA_UI_HOST:-127.0.0.1}", texte,
                      "sans OBSIA_UI_HOST, le défaut sûr 127.0.0.1 doit être écrit, pas implicite")

    def test_aucune_adresse_publique_composee(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"http://\$HOTE_PUBLIC:\$PORT", texte),
                          "une adresse publique composée scheme+hôte+port reste dans le lanceur")

    def test_l_adresse_publique_est_une_url_de_configuration(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("OBSIA_UI_PUBLIC_URL", texte,
                      "l'adresse publique doit être une valeur de configuration, pas une concaténation")
        self.assertIn("https://kevinesobsia.duckdns.org:8443", texte,
                      "le défaut public doit être le nom public joignable, pas une IP de CA interne")

    def test_le_texte_d_interface_ne_dit_plus_jeton_du_env(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("jeton de .env", texte,
                          "le jeton vit dans le fichier chiffré (sops+age), plus dans le .env")


class EcouteVenueDuEnv(secrets.PreparationSecrets, socle.OutilsDuLanceur):
    """Le mode `service` du lanceur : ce que le serveur reçoit, c'est le .env qui le décide."""

    def _script_de_test(self) -> str:
        texte = super()._script_de_test()
        # Le réglage d'écoute repart à vide : c'est le .env du test qui
        # décide — sinon le test éprouverait le réglage du test, pas le sien.
        texte, combien = re.subn(r'^(HOTE=")[^"\n]*(")', r'\g<1>\g<2>', texte,
                                 count=1, flags=re.MULTILINE)
        self.assertEqual(combien, 1, "le réglage HOTE du script a dérivé — le test est à refaire")
        texte, combien = re.subn(r'^(URL_PUBLIQUE=")[^"\n]*(")', r'\g<1>\g<2>', texte,
                                 count=1, flags=re.MULTILINE)
        self.assertEqual(combien, 1, "le réglage URL_PUBLIQUE du script a dérivé — le test est à refaire")
        # Le faux serveur dit l'hôte qu'il reçoit, jamais ce qu'elle vaut.
        python = self.dossier / "venv" / "bin" / "python"
        python.write_text(
            python.read_text(encoding="utf-8")
            + 'echo "HOTE-RECUE-${OBSIA_UI_HOST}"\n'
              'echo "PORT-RECU-${OBSIA_UI_PORT}"\n',
            encoding="utf-8",
        )
        return texte

    def _ecoute_du_env(self, lignes=None):
        self.preparer(
            commun={"OBSIA_TEST_COMMUN": "marque-commune"},
            service={"OBSIA_TEST_SERVICE": "marque-service", "OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM},
        )
        with self.env.open("a", encoding="utf-8") as f:
            for ligne in lignes or []:
                f.write(ligne + "\n")
        resultat = self.lancer("service")
        return resultat, resultat.stdout + resultat.stderr

    def test_le_serveur_recoit_l_hote_du_env(self):
        resultat, sortie = self._ecoute_du_env(["OBSIA_UI_HOST=127.0.0.1"])
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("HOTE-RECUE-127.0.0.1", sortie,
                      "le .env dit 127.0.0.1 et le serveur reçoit autre chose")

    def test_sans_hote_le_defaut_est_la_boucle_locale(self):
        resultat, sortie = self._ecoute_du_env()
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("HOTE-RECUE-127.0.0.1", sortie,
                      "sans OBSIA_UI_HOST, le serveur doit écouter la boucle locale, pas toutes les interfaces")

    def test_le_hote_du_env_surcharge_le_defaut(self):
        resultat, sortie = self._ecoute_du_env(["OBSIA_UI_HOST=127.0.0.2"])
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("HOTE-RECUE-127.0.0.2", sortie,
                      "le .env doit surcharger le défaut : c'est lui qui décide de l'écoute")

    def test_la_banniere_dit_l_url_publique(self):
        resultat, sortie = self._ecoute_du_env(
            ["OBSIA_UI_HOST=127.0.0.1", "OBSIA_UI_PUBLIC_URL=https://exemple.duckdns.org:8443"])
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("adresse publique : https://exemple.duckdns.org:8443", sortie,
                      "la bannière compose encore l'adresse publique au lieu de la lire")
        self.assertNotIn("http://127.0.0.1:…", sortie)

    @socle.avant_les_outils
    def test_une_url_publique_sans_schema_est_refusee(self):
        resultat, sortie = self._ecoute_du_env(["OBSIA_UI_PUBLIC_URL=sans-schéma.example"])
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("OBSIA_UI_PUBLIC_URL", sortie)


if __name__ == "__main__":
    unittest.main(verbosity=2)
