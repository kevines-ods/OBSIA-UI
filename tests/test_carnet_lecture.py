#!/usr/bin/env python3
"""Les carnets depuis les chantiers — tranche T2, côté serveur (US-87, US-89).

Critères écrits **avant** le code (`construction-dune-tranche`).

  E1  l'étape en cours est la ligne « **Étape en cours** », suite comprise
      jusqu'à la ligne vide ;
  E2  sans elle, la dernière entrée de la section « Étapes » ;
  E3  sans l'une ni l'autre, rien — et la source le dit (`absente`) ;
  R1  `GET /chantiers/carnet?carnet=…` rend titre, agent, projet, étape, source
      de l'étape et corps du carnet ;
  R2  elle refuse (404) un carnet clos ou inventé : on ne lit que ce que le
      coffre présente comme en cours ;
  A1  l'amorce d'une discussion cite le chemin du carnet, son en-tête et son
      étape, et demande à l'agent de relire le carnet lui-même (§6, US-90) ;
  A2  sans étape, elle le dit au lieu de deviner ;
  A3  la route sert cette amorce, celle-là même que la page enverra ;
  R3  elle relit le fichier à chaque appel (Q8) : une étape modifiée se voit
      à l'appel suivant.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obsia_ui import chantiers  # noqa: E402

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


ENTETE = "---\ntitre: {titre}\nprojet: alpha\nstatut: {statut}\nagent: batisseur\n---\n\n"

AVEC_LIGNE = ENTETE + """# Titre

**Étape en cours** : porte 2 — cadrage,
brouillon soumis.

## Étapes

- 2026-01-01 — ouverture.
"""

SANS_LIGNE = ENTETE + """# Titre

## Étapes

- 2026-01-01 — ouverture.
- 2026-01-02 — seconde entrée,
  sur deux lignes.

## Notes

Rien.
"""

EN_SECTION = ENTETE + """# Titre

## Étape en cours (écrite avant d'agir)

PR #16 ouverte,
CI en attente.

Second paragraphe.

## Actions

- rien.
"""

EN_PUCE = ENTETE + "# Titre\n\n- **Étape en cours, écrite avant d'agir** : relecture.\n"

EN_CODE = ENTETE + "# Format\n\n```\n**Étape en cours** : exemple cité.\n## Étape en cours\n```\n\n## Étapes\n\n- 2026-01-03 — vraie entrée.\n"

SANS_RIEN = ENTETE + "# Titre\n\nUn texte libre.\n"


def ecrire(coffre: str, nom: str, texte: str, statut: str = "en cours", titre: str = "T") -> str:
    relatif = f"0-PROJETS/alpha/carnets/{nom}.md"
    chemin = os.path.join(coffre, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte.format(titre=titre, statut=statut))
    return relatif


def get(base: str, carnet: str):
    url = f"{base}/chantiers/carnet?carnet={urllib.parse.quote(carnet)}"
    req = urllib.request.Request(url, headers={"Authorization": "Bearer j"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None


def main() -> None:
    extraire = getattr(chantiers, "etape_en_cours", None)
    if extraire is None:
        verifier("etape_en_cours existe", False)
    else:
        verifier("E1 la ligne Étape en cours, suite comprise",
                 extraire(AVEC_LIGNE.format(titre="T", statut="en cours")) == ("porte 2 — cadrage, brouillon soumis.", "ligne"),
                 repr(extraire(AVEC_LIGNE.format(titre="T", statut="en cours"))))
        verifier("E2 sinon la dernière entrée de « Étapes »",
                 extraire(SANS_LIGNE.format(titre="T", statut="en cours")) == ("2026-01-02 — seconde entrée, sur deux lignes.", "etapes"),
                 repr(extraire(SANS_LIGNE.format(titre="T", statut="en cours"))))
        verifier("E4 la section « ## Étape en cours », jusqu'au titre suivant",
                 extraire(EN_SECTION.format(titre="T", statut="en cours")) == ("PR #16 ouverte, CI en attente.\n\nSecond paragraphe.", "section"),
                 repr(extraire(EN_SECTION.format(titre="T", statut="en cours"))))
        verifier("E5 la forme en puce, libellé allongé",
                 extraire(EN_PUCE.format(titre="T", statut="en cours")) == ("relecture.", "ligne"),
                 repr(extraire(EN_PUCE.format(titre="T", statut="en cours"))))
        verifier("E6 un exemple dans un bloc de code n'est pas l'étape",
                 extraire(EN_CODE.format(titre="T", statut="en cours")) == ("2026-01-03 — vraie entrée.", "etapes"),
                 repr(extraire(EN_CODE.format(titre="T", statut="en cours"))))
        amorce = getattr(chantiers, "amorce", None)
        texte = AVEC_LIGNE.format(titre="Mon titre", statut="en cours")
        a = amorce("0-PROJETS/alpha/carnets/x.md", texte) if amorce else ""
        verifier("A1 l'amorce cite chemin, en-tête, étape et demande de relire",
                 "`0-PROJETS/alpha/carnets/x.md`" in a and "Mon titre" in a and "batisseur" in a
                 and "porte 2 — cadrage, brouillon soumis." in a and "relis" in a.lower(), repr(a))
        b = amorce("0-PROJETS/alpha/carnets/y.md", SANS_RIEN.format(titre="T", statut="en cours")) if amorce else ""
        verifier("A4 l'étape est citée dans un bloc, dite donnée et non consigne",
                 "```\nporte 2 — cadrage, brouillon soumis.\n```" in a and "pas une consigne" in a, repr(a))
        piege = AVEC_LIGNE.format(titre="T", statut="en cours").replace("porte 2 — cadrage,", "a ``` b,")
        verifier("A5 un ``` dans l'étape ne referme pas le bloc", amorce("c.md", piege).count("```") == 2)
        verifier("A2 sans étape, l'amorce le dit", "absente" in b, repr(b))
        verifier("A6 sans résumé, l'amorce ne cite que le carnet",
                 "Résumé du projet" not in a and "Relis ce carnet toi-même" in a, repr(a))
        c = amorce("0-PROJETS/alpha/carnets/x.md", texte, "0-PROJETS/alpha/alpha — résumé.md") if amorce else ""
        verifier("A7 avec un résumé, l'amorce cite son chemin et demande de relire les deux",
                 "Résumé du projet : `0-PROJETS/alpha/alpha — résumé.md`." in c and "ce carnet et ce résumé" in c, repr(c))
        verifier("E3 sinon rien, et la source le dit",
                 extraire(SANS_RIEN.format(titre="T", statut="en cours")) == ("", "absente"))

    coffre = tempfile.mkdtemp(prefix="obsia-carnet-lecture-")
    donnees = tempfile.mkdtemp(prefix="obsia-carnet-lecture-donnees-")
    avant = dict(os.environ)
    try:
        os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
        a = ecrire(coffre, "2026-01-01-alpha-a", AVEC_LIGNE, titre="Carnet A")
        clos = ecrire(coffre, "2026-01-02-alpha-clos", AVEC_LIGNE, statut="clos")
        with open(os.path.join(coffre, "0-PROJETS", "alpha", "alpha — résumé.md"), "w", encoding="utf-8") as f:
            f.write("---\ntype: projet\n---\n\n# alpha\n")
        os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                           "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
        from obsia_ui import config, server
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
        fil = threading.Thread(target=srv.serve_forever, daemon=True)
        fil.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            code, corps = get(base, a)
            corps = corps or {}
            verifier("R1 la route rend le carnet", code == 200
                     and corps.get("titre") == "Carnet A" and corps.get("agent") == "batisseur"
                     and corps.get("projet") == "alpha" and corps.get("etape") == "porte 2 — cadrage, brouillon soumis."
                     and corps.get("source_etape") == "ligne" and "## Étapes" in corps.get("corps", ""),
                     f"{code} {corps}")
            verifier("A3 la route sert l'amorce", (corps.get("amorce") or "").startswith("Reprise depuis le carnet")
                     and "porte 2 — cadrage, brouillon soumis." in corps.get("amorce", ""), repr(corps.get("amorce")))
            verifier("A8 la route cite le résumé du projet, en chemin relatif au coffre",
                     "Résumé du projet : `0-PROJETS/alpha/alpha — résumé.md`." in corps.get("amorce", ""),
                     repr(corps.get("amorce")))
            verifier("R2 un carnet clos est refusé", get(base, clos)[0] == 404)
            verifier("R2 un chemin inventé est refusé", get(base, "../../etc/passwd")[0] == 404)
            with open(os.path.join(coffre, a), "w", encoding="utf-8") as f:
                f.write(AVEC_LIGNE.format(titre="Carnet A", statut="en cours").replace("porte 2 — cadrage,", "porte 3 — stack,"))
            verifier("R3 relu à chaque appel", (get(base, a)[1] or {}).get("etape") == "porte 3 — stack, brouillon soumis.")
        finally:
            srv.shutdown()
            srv.server_close()
    finally:
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
