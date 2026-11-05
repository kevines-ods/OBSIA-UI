"""L'adresse d'appairage mène quelque part, quel que soit le mode d'exposition.

Le QR code d'appairage et l'adresse copiable étaient composés en dur
`http://<OBSIA_UI_PUBLIC_HOST>:<port>/?token=…`. Tant que l'interface vivait
sur le réseau local, c'était juste. Servie derrière un nom public en HTTPS sur
un autre port, la même composition envoie le téléphone sur une porte fermée :
schéma faux, port faux, nom absent. On constate ici ce que cette correction
promet, et rien de plus :

- sans `OBSIA_UI_PUBLIC_URL`, l'adresse reste celle d'avant — aucune
  installation existante ne change de comportement ;
- avec, c'est l'origine publique qui sert, schéma et port compris, suivie du
  jeton — et elle n'est pas doublée d'une barre oblique quand on en met une ;
- une valeur qui n'est pas une origine seule (un chemin, une requête, un
  schéma absent, une valeur vide après nettoyage) est refusée au démarrage,
  bruyamment, plutôt que de produire une adresse fausse que personne ne
  remarque avant le premier scan.

Ce que ces tests ne prouvent pas : que le nom public résout et que le
certificat est bon — cela se vérifie depuis le téléphone, ou par curl.
"""

import os
import subprocess
import sys
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))

from obsia_ui.config import Config, adresse_d_appairage, charger  # noqa: E402

JETON = "jeton-de-test"

# Les champs obligatoires seuls ; le reste prend ses défauts.
def config_simple(adresse_publique: str = "") -> Config:
    return Config(
        jeton=JETON,
        hote="127.0.0.1",
        port=8081,
        chemin_coffre="/coffre",
        dossier_donnees="/donnees",
        hote_public="100.64.0.6",
        openai_base_url="",
        openai_cle_api="",
        adresse_publique=adresse_publique,
    )


class AdresseDAppairage(unittest.TestCase):
    def test_sans_adresse_publique_on_garde_l_ancienne_forme(self):
        """Le repli : rien ne change pour une interface servie en local."""
        self.assertEqual(
            adresse_d_appairage(config_simple()),
            f"http://100.64.0.6:8081/?token={JETON}",
        )

    def test_avec_adresse_publique_c_est_elle_qui_sert(self):
        """Le nom public porte son schéma et son port — d'où l'origine entière."""
        self.assertEqual(
            adresse_d_appairage(
                config_simple("https://mon-nom.example.org:8443")
            ),
            f"https://mon-nom.example.org:8443/?token={JETON}",
        )


class ValidationDeLAdressePublique(unittest.TestCase):
    """`charger()` refuse au démarrage ce qui produirait une adresse fausse."""

    def charger_avec(self, valeur: str) -> Config:
        ancien = os.environ.get("OBSIA_UI_PUBLIC_URL")
        os.environ["OBSIA_UI_TOKEN"] = JETON
        # Un coffre qui existe : la validation de l'adresse est ce qu'on éprouve.
        os.environ.setdefault("OBSIA_VAULT_PATH", str(RACINE))
        os.environ["OBSIA_UI_PUBLIC_URL"] = valeur
        try:
            return charger()
        finally:
            if ancien is None:
                os.environ.pop("OBSIA_UI_PUBLIC_URL", None)
            else:
                os.environ["OBSIA_UI_PUBLIC_URL"] = ancien

    def test_vide_ou_absente_donne_la_chaine_vide(self):
        self.assertEqual(self.charger_avec("").adresse_publique, "")
        self.assertEqual(self.charger_avec("   ").adresse_publique, "")

    def test_une_barre_oblique_finale_est_retiree(self):
        """Sinon l'adresse afficherait `…:8443//?token=`."""
        self.assertEqual(
            self.charger_avec("https://mon-nom.example.org:8443/").adresse_publique,
            "https://mon-nom.example.org:8443",
        )

    def test_les_valeurs_qui_ne_sont_pas_une_origine_sont_refusees(self):
        """Un chemin, une requête, un fragment, ou pas de schéma : refus."""
        for valeur in (
            "https://mon-nom.example.org:8443/ui",
            "https://mon-nom.example.org:8443?token=abc",
            "https://mon-nom.example.org:8443#haut",
            "mon-nom.example.org:8443",
            "https://",
        ):
            with self.subTest(valeur=valeur):
                with self.assertRaises(SystemExit):
                    self.charger_avec(valeur)

    def test_le_refus_sort_en_code_1_et_dit_quoi_ecrire(self):
        """Un refus muet se chercherait longtemps : il nomme la variable."""
        env = dict(os.environ)
        env["OBSIA_UI_TOKEN"] = JETON
        env["OBSIA_VAULT_PATH"] = str(RACINE)
        env["OBSIA_UI_PUBLIC_URL"] = "https://nom:8443/ui"
        resultat = subprocess.run(
            [
                sys.executable,
                "-c",
                "from obsia_ui.config import charger; charger()",
            ],
            cwd=str(RACINE),
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(resultat.returncode, 1)
        self.assertIn("OBSIA_UI_PUBLIC_URL", resultat.stderr)
        self.assertIn("https://mon-nom.example.org:8443", resultat.stderr)
        # Le jeton n'a rien à faire dans un message d'erreur.
        self.assertNotIn(JETON, resultat.stderr)


if __name__ == "__main__":
    # `argv` figé au seul nom du script : `unittest.main()` est le seul à
    # décider ici, et il refuse en erreur tout argument qu'il ne connaît pas —
    # la mesure de couverture le relance avec `--traceur`, qui n'est pas pour lui.
    unittest.main(verbosity=2, argv=[sys.argv[0]])
