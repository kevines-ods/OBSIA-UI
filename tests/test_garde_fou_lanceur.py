"""Le garde-fou du lanceur : hors de main, rien ne se déploie.

Incident du 2026-11-16 : une séance de travail avait basculé l'arbre principal
(celui que l'unité systemd sert) sur une branche de travail. Le prochain
redémarrage l'aurait déployée tel quel — personne n'aurait rien vu avant les
écrans. Ce que ce test tient, une preuve par critère :

1. **`lancer` et `installer-unite` refusent hors de `main`** — code non
   nul, message qui dit la branche, la raison (l'incident) et comment
   revenir ; un dépôt git illisible refuse lui aussi : on ne déploie pas
   sans savoir quelle version part ;
2. **des fichiers suivis modifiés refusent pareil** — l'arbre déployé doit
   être exactement ce que le dépôt connaît ;
3. **sur `main` propre, le lancement poursuit** — le garde-fou ne bloque
   pas le déploiement légitime ;
4. **`statut` ne refuse jamais** — il signale la branche (et prévient
   quand le prochain `lancer` refusera), il ne coupe pas l'information ;
5. **l'attente de la réponse éprouve l'adresse écoutée** (`$HOTE`, venu de
   `OBSIA_UI_HOST`), pas 127.0.0.1 qui disait « ne répond pas » même
   service en marche (constat du 2026-11-16 : l'écoute sur une IP du
   tailnet, 100.64.0.6).
"""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))

import test_nouveau_jeton as socle  # noqa: E402

SCRIPT = ICI.parent / "lancer-obsia-ui.sh"


class LeTexteDuGardeFou(unittest.TestCase):
    """Ce que le script écrit : l'adresse éprouvée, les commandes épargnées."""

    def test_l_attente_eprouve_l_adresse_ecoutee(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('adresse="http://$HOTE:$PORT/"', texte,
                      "l'attente doit éprouver l'adresse écoutée, pas la boucle locale")

    def test_l_attente_ne_parle_plus_de_boucle_locale(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn('adresse="http://127.0.0.1', texte,
                          "l'attente éprouve encore 127.0.0.1 : une écoute hors de la "
                          "boucle locale (OBSIA_UI_HOST) donnerait un faux « ne répond pas »")

    def test_le_statut_garde_sa_sonde_sur_la_boucle_locale(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('"http://127.0.0.1:$PORT/"', texte,
                      "la sonde du mode `statut` reste sur la boucle locale : elle "
                      "demande si quelque chose répond, pas si cette instance écoute là")

    def test_le_garde_fou_ne_regarde_que_les_fichiers_suivis(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("status --porcelain -uno", texte,
                      "les fichiers non suivis (.env, venv, données) ne sont pas "
                      "l'affaire du garde-fou ; les suivis modifiés, si")

    def test_le_garde_fou_dit_l_incident(self):
        texte = SCRIPT.read_text(encoding="utf-8")
        for refus in re.findall(r"Refus :[^\n]*", texte):
            self.assertIn("incident du 2026-11-16", refus,
                          "un refus du garde-fou se justifie par l'incident qui l'a fait naître")


class GardeFouAuLancement(socle.OutilsDuLanceur):
    """Le vrai script sur un vrai dépôt : ce qui refuse, ce qui passe.

    Le dossier du test est un dépôt git sur `main`, seul le script étant
    suivi (le socle l'écrit ainsi) : chaque test déplace le dépôt dans
    l'état qu'il éprouve, et le remet.
    """

    def _git(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(self.dossier), *args],
                              capture_output=True, text=True, timeout=30)

    def _sur_une_branche_de_travail(self) -> None:
        branche = self._git("checkout", "-b", "travail-du-jour")
        self.assertEqual(branche.returncode, 0, branche.stderr)

    def test_sur_main_propre_le_lancement_poursuit(self):
        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr
        self.assertNotIn("Refus :", sortie, "default : le dépôt du socle est sur main, propre")
        # Le lancement est allé jusqu'à son propre refus à lui (aucune unité
        # installée) : le garde-fou ne l'a pas précédé.
        self.assertIn("installer-unite", sortie,
                      "sur main propre, le lancement doit poursuivre jusqu'au "
                      "refus d'unité absente, pas s'arrêter avant")

    @socle.avant_les_outils
    def test_hors_de_main_le_lancement_refuse(self):
        self._sur_une_branche_de_travail()

        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("Refus :", sortie)
        self.assertIn("« travail-du-jour »", sortie, "le refus doit nommer la branche en cause")
        self.assertIn("incident du 2026-11-16", sortie)
        self.assertIn("checkout main", sortie, "le refus doit dire comment revenir")
        # Rien n'a tourné : aucune unité de ce dossier n'a été touchée.
        self.assertNotIn("Unité", sortie)

    @socle.avant_les_outils
    def test_hors_de_main_installer_unite_refuse_aussi(self):
        self._sur_une_branche_de_travail()

        resultat = self.lancer("installer-unite")
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("Refus :", sortie)
        self.assertIn("« travail-du-jour »", sortie)

    @socle.avant_les_outils
    def test_un_fichier_suivi_modifie_refuse(self):
        with self.script.open("a", encoding="utf-8") as f:
            f.write("# modification non commitée posée par le test\n")

        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("Refus :", sortie)
        self.assertIn("modifiés sans être commités", sortie)
        self.assertIn("status --porcelain -uno", sortie,
                      "le refus doit dire comment voir ce qui bloque")

    @socle.avant_les_outils
    def test_un_depot_git_illisible_refuse(self):
        shutil.rmtree(self.dossier / ".git")

        resultat = self.lancer("lancer")
        sortie = resultat.stdout + resultat.stderr
        self.assertNotEqual(resultat.returncode, 0, sortie)
        self.assertIn("Refus :", sortie)
        self.assertIn("pas un dépôt git lisible", sortie)

    @socle.avant_les_outils
    def test_nouveau_jeton_est_couvert_par_le_garde_fou(self):
        self._sur_une_branche_de_travail()

        # `nouveau-jeton` relance par `lancer` (exec) : son refus arrive par
        # ce chemin, et le service en cours ne doit pas être redémarré.
        resultat = self.lancer("nouveau-jeton")
        sortie = resultat.stdout + resultat.stderr
        self.assertIn("Refus :", sortie)
        self.assertIn("« travail-du-jour »", sortie)

    @socle.avant_les_outils
    def test_statut_ne_refuse_pas_et_signale_la_branche(self):
        self._sur_une_branche_de_travail()

        resultat = self.lancer("statut")
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("« travail-du-jour »", sortie,
                      "`statut` ne refuse pas : il signale la branche")
        self.assertIn("refusera", sortie, "le signalement doit prévenir du prochain refus")

        retour = self._git("checkout", "main")
        self.assertEqual(retour.returncode, 0, retour.stderr)
        resultat = self.lancer("statut")
        sortie = resultat.stdout + resultat.stderr
        self.assertEqual(resultat.returncode, 0, sortie)
        self.assertIn("branche main", sortie)


if __name__ == "__main__":
    unittest.main(verbosity=2)
