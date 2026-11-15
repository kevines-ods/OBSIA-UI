"""Harnais d'outils — tranche H2 : le masquage vers un modèle distant (2026-11-15).

Ce qu'un outil rend part chez le modèle. Pour un modèle **distant** (API hors
de la machine et du réseau privé), les valeurs à forme de secret sont masquées
avant de partir ; un modèle local reçoit tout. Ce que cette suite prouve :

  1. les formes reconnues sont masquées : clé privée entière (corps compris),
     bloc base64 sans en-tête, jeton d'API, clé AWS, secret affecté, jeton
     isolé à forte entropie ;
  2. le texte ordinaire passe intact : prose, chemins, empreintes de commit,
     UUID, noms de variables, URL ;
  3. la boucle masque pour un modèle distant, pas pour un local, et dit combien
     de valeurs ont été masquées — sans les montrer.
"""
import json
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import harnais, masquage  # noqa: E402
from obsia_ui.providers.base import Morceau  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


CORPS = "\n".join(["MIIEowIBAAKCAQEAuF3x9kQ7pL2mZr8vT1yWc0aB5nH6jK" + str(i) * 18 for i in range(5)])
CAS = {
    "clé privée entière": f"avant\n-----BEGIN OPENSSH PRIVATE KEY-----\n{CORPS}\n-----END OPENSSH PRIVATE KEY-----\naprès",
    "clé privée tronquée": f"-----BEGIN RSA PRIVATE KEY-----\n{CORPS}",
    "bloc base64 sans en-tête": f"début\n{CORPS}\nfin",
    "jeton d'API": "export GH=ghp_A1b2C3d4E5f6G7h8I9j0KlMnOpQr",
    "clé AWS": "aws_secret = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "secret affecté": "OPENAI_API_KEY=une-valeur-tres-secrete-123",
    "jeton isolé": "le mot : Zq8#vR2!mK9@pL4$xN7&wT1*",
    "clé sk- générique": "cle sk-abcdEFGH1234ijklMNOP5678",
    "secret affecté en JSON": '{"api_key": "0123456789abcdef0123456789abcdef"}',
    "secret affecté court": "mdp: abc12345",
    "base64 en lignes courtes": "\n".join(["QWxhZGRpbjpvcGVuIHNlc2FtZTEyMzQ1" + str(i) for i in range(5)]),
    "clé age": "AGE-SECRET-KEY-1QYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQY",
}
SECRETS = {
    "clé privée entière": CORPS.splitlines()[0],
    "clé privée tronquée": CORPS.splitlines()[2],
    "bloc base64 sans en-tête": CORPS.splitlines()[1],
    "jeton d'API": "ghp_A1b2C3d4E5f6G7h8I9j0KlMnOpQr",
    "clé AWS": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
    "secret affecté": "une-valeur-tres-secrete-123",
    "jeton isolé": "Zq8#vR2!mK9@pL4$xN7&wT1*",
    "clé sk- générique": "sk-abcdEFGH1234ijklMNOP5678",
    "secret affecté en JSON": "0123456789abcdef0123456789abcdef",
    "secret affecté court": "abc12345",
    "base64 en lignes courtes": "QWxhZGRpbjpvcGVuIHNlc2FtZTEyMzQ1" + "2",
    "clé age": "AGE-SECRET-KEY-1QYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQYQSZQGPQY",
}
for nom, texte in CAS.items():
    masque, compte = masquage.masquer(texte)
    verifier(f"masqué : {nom}", SECRETS[nom] not in masque and compte >= 1 and "[masqué" in masque, masque)
masque, _ = masquage.masquer(CAS["clé privée entière"])
verifier("… le texte autour reste", masque.startswith("avant") and masque.endswith("après"), masque)

ORDINAIRES = [
    "Le fruit du jour est la banane, et la note le dit en toutes lettres.",
    "/srv/mon-coffre/0-PROJETS/OBSIA-UI/code/obsia_ui/providers/openai_compat.py",
    "commit 5223bdf0c1a2e3f4b5c6d7e8f9a0b1c2d3e4f5a6",
    "id 3f2b8c1e-9a4d-4e7b-8c2f-1a2b3c4d5e6f",
    "OBSIA_UI_OPENAI_API_KEY",
    "cle = os.environ.get(\"OBSIA_UI_OPENAI_API_KEY\")",
    "https://github.com/kevines-ods/OBSIA-UI/pull/206",
    "test_fournisseur_local_sans_cle.py",
    "skeleton_des_competences_du_coffre",
    "les skills_index_generated et skills-index-du-coffre",
]
for texte in ORDINAIRES:
    masque, compte = masquage.masquer(texte)
    verifier(f"intact : {texte[:50]}", masque == texte and compte == 0, masque)
verifier("un texte vide reste vide", masquage.masquer("") == ("", 0))


class Scenario:
    def __init__(self, reponses):
        self.reponses = list(reponses)
        self.recus = []

    def repondre(self, prompt_systeme, instruction, historique=None, outils=None, suite=None):
        self.recus.append([dict(m) for m in (suite or [])])
        for m in self.reponses.pop(0):
            yield m


coffre = os.path.realpath(tempfile.mkdtemp(prefix="obsia-masquage-"))
with open(os.path.join(coffre, "config.txt"), "w") as f:
    f.write("serveur ok\n" + CAS["jeton d'API"] + "\n")


def tourner(masquer):
    s = Scenario([[Morceau(type="appel", texte="", donnees={"appels": [
        {"id": "c1", "nom": "lire", "arguments": json.dumps({"chemin": "config.txt"})}]})],
        [Morceau(type="reponse", texte="ok")]])
    rendus = list(harnais.boucle(s, "sys", "i", [], lambda d: True, coffre, masquer=masquer))
    return s.recus[1][-1]["content"], [m.texte for m in rendus if m.type == "avis"]


contenu, avis = tourner(True)
verifier("distant : le jeton ne part pas", SECRETS["jeton d'API"] not in contenu and "serveur ok" in contenu, contenu)
verifier("… et l'écran dit combien, sans montrer", avis and "1 valeur" in avis[0]
         and SECRETS["jeton d'API"] not in avis[0], avis)
contenu, avis = tourner(False)
verifier("local : le contenu part tel quel, sans avis", SECRETS["jeton d'API"] in contenu and not avis, (contenu, avis))

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
