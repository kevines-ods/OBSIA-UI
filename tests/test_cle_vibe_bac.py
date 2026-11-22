#!/usr/bin/env python3
"""Le pont vibe en bac : la clé d'abonnement, lue dans ~/.vibe/.env (2026-11-18).

Le bac monte un `$HOME` jetable et, de propos délibéré, **rien de `~/.vibe`**
(mesuré 2026-11-15) : le pont vibe n'y voit donc pas la clé que `vibe --setup`
a rangée (plan chat), et ses appels partent en « Missing API key for mistral
provider ». Décision de l'utilisateur : au lancement de vibe **dans le bac**,
le service lit `MISTRAL_API_KEY` dans `~/.vibe/.env` et la passe au processus.

Critères, écrits avant le code :

  1. la clé se lit dans le `~/.vibe/.env` d'un HOME de test — valeur factice,
     jamais recopiée ailleurs ;
  2. fichier absent, ou variable absente : un message clair qui dit où la
     ranger (`vibe --setup`), sans jamais porter la moindre valeur ;
  3. `relais.environnement("acp:vibe", …)` porte la clé dans le bac ;
  4. aucun autre pont ne la reçoit ;
  5. `bac.epurer` la laisse entrer (jeton d'API reconnu par son nom) ;
  6. sans la clé, le message du refus est celui-là, mot pour mot — c'est lui
     qui s'affiche sur la carte du sous-agent (le refus, pas la clé).

Usage : python3 tests/test_cle_vibe_bac.py
"""

import os
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import bac, relais  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def home_avec_env(contenu: str) -> str:
    home = tempfile.mkdtemp(prefix="obsia-vibe-home-")
    os.makedirs(os.path.join(home, ".vibe"), exist_ok=True)
    with open(os.path.join(home, ".vibe", ".env"), "w", encoding="utf-8") as f:
        f.write(contenu)
    return home


try:
    VARIABLES = "MISTRAL_API_KEY=factice-inventee-jamais-vraie"

    # 1 — la clé se lit, valeur factice.
    cle, message = relais.cle_de_vibe(home_avec_env(VARIABLES + "\n"))
    verifier("la clé se lit dans ~/.vibe/.env du HOME donné",
             cle == "factice-inventee-jamais-vraie" and message == "", (bool(cle), message[:80]))

    # les guillemets des .env honnêtes sont enlevés
    cle, _ = relais.cle_de_vibe(home_avec_env("MISTRAL_API_KEY=factice-entre-guillemets\n"))
    verifier("les guillemets de la valeur sont retirés",
             cle == "factice-entre-guillemets", cle[:40] if cle else "")
    cle, _ = relais.cle_de_vibe(home_avec_env("MISTRAL_API_KEY='factice-entre-apostrophes'\n"))
    verifier("les apostrophes de la valeur sont retirées aussi",
             cle == "factice-entre-apostrophes", cle[:40] if cle else "")

    # 2 — fichier absent : un message clair, jamais une valeur.
    vide = tempfile.mkdtemp(prefix="obsia-vibe-sans-")
    cle, message = relais.cle_de_vibe(vide)
    verifier("fichier absent : pas de clé, un message",
             cle == "" and message != "" and "vibe" in message.lower(), message[:100])
    verifier("le message dit où la ranger",
             ".vibe" in message and "setup" in message.lower(), message[:120])
    verifier("le message ne porte jamais de valeur",
             "factice" not in message, message[:120])

    # Revue de la PR n°237 : les .env honnêtes portent aussi « export » et
    # des commentaires en ligne — l'un et l'autre se lisent.
    cle, _ = relais.cle_de_vibe(home_avec_env("export MISTRAL_API_KEY=factice-exportee\n"))
    verifier("le préfixe « export » se lit", cle == "factice-exportee", cle[:40] if cle else "")
    cle, _ = relais.cle_de_vibe(home_avec_env("MISTRAL_API_KEY=factice-avec-commentaire # un mot d'env\n"))
    verifier("un commentaire en ligne hors guillemets est retiré",
             cle == "factice-avec-commentaire", cle[:60] if cle else "")
    cle, _ = relais.cle_de_vibe(home_avec_env('MISTRAL_API_KEY="factice # dièse entre guillemets"\n'))
    verifier("un dièse entre guillemets reste dans la valeur",
             cle == "factice # dièse entre guillemets", cle[:60] if cle else "")

    # variable absente : même loi.
    cle, message = relais.cle_de_vibe(home_avec_env("AUTRE_CHOSE=1\n"))
    verifier("variable absente : le même message clair",
             cle == "" and "MISTRAL_API_KEY" in message and "factice" not in message, message[:120])

    # 3 — l'environnement du bac la porte, pour vibe seul.
    maison = home_avec_env(VARIABLES + "\n")
    env = relais.environnement("acp:vibe", "semainiere", maison=maison)
    verifier("l'environnement du pont vibe en bac porte la clé",
             env.get("MISTRAL_API_KEY") == "factice-inventee-jamais-vraie",
             sorted(env.keys()))
    env = relais.environnement("acp:claude", "semainiere", maison=maison)
    verifier("claude ne la reçoit pas", "MISTRAL_API_KEY" not in env, sorted(env.keys()))
    env = relais.environnement("acp:opencode", "semainiere", maison=maison)
    verifier("opencode ne la reçoit pas", "MISTRAL_API_KEY" not in env, sorted(env.keys()))

    # sans la clé : l'environnement part quand même, le refus se dit ailleurs
    env = relais.environnement("acp:vibe", "semainiere", maison=vide)
    verifier("sans la clé, l'environnement part sans elle — pas de plante",
             "MISTRAL_API_KEY" not in env and "HTTP_PROXY" in env, sorted(env.keys()))

    # 6 — le message du refus, mot pour mot : c'est lui qui s'affiche.
    _, message_sans = relais.cle_de_vibe(vide)
    verifier("le message de refus est posé une fois, au module du relais",
             relais.MESSAGE_CLE_VIBE == message_sans and "Missing API key" not in message_sans,
             message_sans[:150])

    # 5 — la clé entre dans le bac (bac de l'API, motif des jetons).
    epuree = bac.epurer({"MISTRAL_API_KEY": "factice", "AUTRE": "x"})
    verifier("bac.epurer garde la clé (jeton reconnu par son nom)",
             epuree.get("MISTRAL_API_KEY") == "factice" and "AUTRE" not in epuree, epuree)

finally:
    pass

print()
if not ECHECS:
    print("la clé vibe en bac : tout passe")
if __name__ == "__main__":
    sys.exit(1 if ECHECS else 0)
