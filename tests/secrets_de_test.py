"""Un fichier de service jetable pour les tests qui enregistrent une clé.

Depuis la règle §4 (contrat OBSIA, `IA/system/secrets-solutions.md` §3 et §5),
une clé de fournisseur ne s'écrit plus en clair dans `fournisseurs.json` : le
service la range dans son fichier chiffré sops+age, et **refuse** de l'écrire
sans le témoin `OBSIA_FICHIER_DE_SERVICE` ni sops. Un test qui enregistre une clé
par `POST /fournisseurs` a donc besoin de ce décor.

`pose()` installe un faux sops et un fichier factice dans un dossier temporaire,
et pose les variables qui les désignent — jamais la vraie clé, jamais
`~/.config`, jamais le vrai sops. `retirer()` remet l'environnement d'avant et
efface le dossier : à appeler dans un `finally`, pour que deux suites ne se
marchent pas dessus.
"""

import os
import shutil
import tempfile

import fake_sops

# Les variables que ce décor pose, et qu'il doit rendre telles qu'il les a
# trouvées : un test ne laisse pas son faux sops derrière lui.
VARIABLES = (
    "PATH",
    "OBSIA_FICHIER_DE_SERVICE",
    "OBSIA_UI_FICHIER_SECRETS",
    "OBSIA_FAUX_SOPS_JOURNAL",
)


class Decor:
    """Le décor posé : de quoi le retirer proprement."""

    def __init__(self):
        self.dossier = tempfile.mkdtemp(prefix="obsia-secrets-test-")
        self.sops = fake_sops.installer(os.path.join(self.dossier, "sops"))
        # Le fichier de service : le témoin seul, comme en production.
        fake_sops.ecrire_fichier(self.sops.fichier, {"OBSIA_FICHIER_DE_SERVICE": fake_sops.TEMOIN_NOM})
        self.avant = {nom: os.environ.get(nom) for nom in VARIABLES}
        os.environ["PATH"] = self.sops.bacs + os.pathsep + os.environ.get("PATH", "")
        os.environ["OBSIA_FICHIER_DE_SERVICE"] = fake_sops.TEMOIN_NOM
        os.environ["OBSIA_UI_FICHIER_SECRETS"] = self.sops.fichier
        os.environ["OBSIA_FAUX_SOPS_JOURNAL"] = self.sops.journal

    def cles_enregistrees(self) -> dict:
        """Ce que le faux sops a réellement rangé : noms et valeurs, pour vérifier."""
        return fake_sops.lire(self.sops.fichier)

    def retirer(self) -> None:
        for nom, valeur in self.avant.items():
            if valeur is None:
                os.environ.pop(nom, None)
            else:
                os.environ[nom] = valeur
        shutil.rmtree(self.dossier, ignore_errors=True)


def pose() -> Decor:
    """Pose le décor et le rend — `retirer()` dans un `finally`."""
    return Decor()
