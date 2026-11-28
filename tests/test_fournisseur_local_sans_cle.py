"""Un fournisseur ajouté sur une adresse locale se passe de clé (2026-11-15).

llama-swap, un serveur llama.cpp ou vLLM du réseau privé ne demandent aucune
clé. Le panneau exigeait pourtant d'en enregistrer une : sans elle, le
formulaire d'une version ne listait pas les modèles. Ce que cette suite prouve :

  1. un fournisseur enregistré sur une adresse locale (boucle, IP privée,
     tailnet), sans clé, liste ses modèles — et n'envoie aucun en-tête
     `Authorization` vide ;
  2. un fournisseur local qui a une clé l'envoie toujours ;
  3. un fournisseur distant sans clé reste refusé, avec le même message,
     avant toute connexion.
"""
import json
import os
import sys
import tempfile
import types

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_openai  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402
from obsia_ui.providers.base import FournisseurMalConfigure  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


en_tetes = []
origine_get = fake_openai.GestionnaireFauxOpenAI.do_GET


def do_get_espion(self):
    en_tetes.append(self.headers.get("Authorization"))
    origine_get(self)


fake_openai.GestionnaireFauxOpenAI.do_GET = do_get_espion
serveur, port = fake_openai.demarrer()

donnees = tempfile.mkdtemp(prefix="obsia-local-sans-cle-")
with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
    json.dump({"fournisseurs": [
        {"id": "local1", "nom": "llama-swap", "adresse": f"http://127.0.0.1:{port}/v1"},
        {"id": "local2", "nom": "llama-swap protégé", "adresse": f"http://127.0.0.1:{port}/v1",
         "cle": "jeton-local"},
        {"id": "distant1", "nom": "Lointain", "adresse": "https://api.example.com/v1"},
    ]}, f)

os.environ.pop("OBSIA_UI_SECRETS_ATTENDUS", None)
config = types.SimpleNamespace(dossier_donnees=donnees, openai_cle_api="", openai_base_url="",
                               delai_modele=5.0, delai_demarrage=180.0)

try:
    modeles = commun._construire_fournisseur(config, "enregistre:local1", "").modeles()
    verifier("local sans clé : les modèles se listent", modeles == ["test-model"], modeles)
    verifier("… sans en-tête Authorization", en_tetes == [None], en_tetes)
except FournisseurMalConfigure as exc:
    verifier("local sans clé : les modèles se listent", False, str(exc))

en_tetes.clear()
commun._construire_fournisseur(config, "enregistre:local2", "").modeles()
verifier("local avec clé : la clé part quand même", en_tetes == ["Bearer jeton-local"], en_tetes)

try:
    commun._construire_fournisseur(config, "enregistre:distant1", "")
    verifier("distant sans clé : refusé", False, "accepté")
except FournisseurMalConfigure as exc:
    verifier("distant sans clé : refusé, la clé nommée", "n'a pas de clé" in str(exc), str(exc))

serveur.shutdown()
print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
