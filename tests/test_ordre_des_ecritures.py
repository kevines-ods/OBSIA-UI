"""Deux écritures simultanées d'une même session : la plus récente reste.

`_sauvegarder` lisait la session, puis la publiait plus tard. Une écriture lente,
partie la première, écrasait donc une écriture rapide partie après elle : le
disque gardait l'état d'avant, et le tour se perdait au redémarrage. La course
est **provoquée** : l'écriture lente est retenue juste après sa lecture.

    python3 tests/test_ordre_des_ecritures.py
"""

import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from obsia_ui import session as module_session  # noqa: E402


class OrdreDesEcritures(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory(prefix="obsia-ordre-")
        self.addCleanup(dossier.cleanup)
        self.dossier = dossier.name
        self.magasin = module_session.MagasinDeSessions(self.dossier)
        self.session = self.magasin.creer("assistant", "openai_compat", "m")

    def nom_sur_disque(self):
        with open(self.magasin._chemin(self.session.id), encoding="utf-8") as f:
            return json.load(f)["nom"]

    def retenir_la_premiere(self):
        """Lance `renommer("ancien")` et l'arrête entre lecture et publication."""
        lue, reprendre = threading.Event(), threading.Event()
        self.addCleanup(reprendre.set)
        reel = json.dump
        premiere = threading.Thread(target=self.magasin.renommer, args=(self.session, "ancien"))

        def dump(*args, **kwargs):
            reel(*args, **kwargs)
            if threading.current_thread() is premiere:
                lue.set()
                reprendre.wait(10)

        trompe = mock.patch.object(module_session.json, "dump", dump)
        trompe.start()
        self.addCleanup(trompe.stop)
        premiere.start()
        self.assertTrue(lue.wait(10))
        return premiere, reprendre

    def test_une_ecriture_doublee_n_ecrase_pas_la_plus_recente(self):
        premiere, reprendre = self.retenir_la_premiere()
        self.magasin.renommer(self.session, "neuf")
        reprendre.set()
        premiere.join(10)
        self.assertEqual(self.nom_sur_disque(), "neuf")
        self.assertEqual([n for n in os.listdir(self.dossier) if n.endswith(".tmp")], [])
        # Et l'écriture suivante passe : l'ordre n'a rien bloqué.
        self.magasin.renommer(self.session, "suivant")
        self.assertEqual(self.nom_sur_disque(), "suivant")

    def test_si_la_plus_recente_echoue_la_premiere_s_ecrit(self):
        premiere, reprendre = self.retenir_la_premiere()
        with mock.patch.object(module_session.os, "replace", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                self.magasin.renommer(self.session, "neuf")
        reprendre.set()
        premiere.join(10)
        self.assertEqual(self.nom_sur_disque(), "ancien")

    def test_une_suppression_pendant_l_ecriture_ne_ressuscite_rien(self):
        premiere, reprendre = self.retenir_la_premiere()
        self.magasin.supprimer(self.session.id)
        reprendre.set()
        premiere.join(10)
        self.assertEqual(os.listdir(self.dossier), [])

    def test_deux_lectures_simultanees_rendent_le_meme_objet(self):
        """Après un redémarrage : deux objets pour une conversation, et ce qui
        s'ajoute à l'un se perd quand l'autre s'enregistre."""
        magasin = module_session.MagasinDeSessions(self.dossier)
        barriere = threading.Barrier(2)
        reel = module_session.Session.depuis_dict

        def lire(document):
            barriere.wait(10)
            return reel(document)

        rendus = []
        with mock.patch.object(module_session.Session, "depuis_dict", side_effect=lire):
            fils = [threading.Thread(target=lambda: rendus.append(magasin.obtenir(self.session.id)))
                    for _ in range(2)]
            for fil in fils:
                fil.start()
            for fil in fils:
                fil.join(10)
        self.assertEqual(len(rendus), 2)
        self.assertIs(rendus[0], rendus[1])


if __name__ == "__main__":
    unittest.main()
