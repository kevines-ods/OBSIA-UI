"""La réponse d'un agent rendue depuis son Markdown (2026-12-11), dans un vrai
Chromium, fonctions du fil appelées telles quelles.

  1. Titres, gras, italique, barré, code en ligne, listes imbriquées et
     numérotées, cases à cocher, citation, filet, liens : plus aucun signe de
     mise en page (`**`, `#`, « ``` ») ne reste à l'écran.
  2. Aucune injection : balises reçues échappées partout, lien `javascript:`
     jamais rendu en lien, liens externes en `noopener noreferrer`.
  3. Ce qui n'est pas du Markdown reste intact : `snake_case`, `2 * 3 * 4`,
     ponctuation après une adresse.
  4. Un bloc de code pas encore fermé (streaming) se montre déjà en bloc.
  5. « Copier » copie la commande sans l'invite `$ ` et le dit.
  6. Les choix : une question suivie d'options courtes devient des boutons,
     au dernier tour fini seulement ; un toucher remplit la saisie sans
     rien envoyer.
  7. La lecture à voix haute ne lit pas les signes de mise en page.
  8. Au téléphone (390×844), un bloc de code large défile dans son cadre,
     la bulle reste dans l'écran, « Copier » et les choix font 44 px.

Usage : python3 tests/test_reponse_markdown.py
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


AGENT = """---
name: assistant
description: un agent
read_only: true
---

Bonjour.
"""


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = tempfile.mkdtemp(prefix="obsia-reponse-md-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-reponse-md-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_TERMINAL": "", "OBSIA_UI_STT_URL": "", "OBSIA_UI_TTS_URL": "",
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        pass
        sortie = subprocess.run(
            [node, os.path.join(ICI, "reponse_markdown.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if sortie.returncode != 0 or "telephone" not in vu:
        print(sortie.stdout[-2500:])
        print(sortie.stderr[-2500:])
    verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "telephone" in vu)

    r = vu.get("rendu", {})
    verifier("aucun signe de mise en page ne reste à l'écran", r.get("signesRestants") == [], str(r))
    verifier("titres, gras, italique, barré, code en ligne",
             r.get("titres") == ["Plan", "Détail"] and r.get("gras") == ["important"]
             and r.get("italique") == ["vraiment"] and r.get("barre") == ["ancien"]
             and r.get("codeEnLigne") == ["npm test"], str(r))
    verifier("listes : puces imbriquées, numérotée qui commence à 3, cases à cocher",
             r.get("puces") == 3 and r.get("imbriquee") == 1 and r.get("olStart") == "3"
             and r.get("cases") == ["☐", "☑"], str(r))
    verifier("citation, filet, paragraphes et retour à la ligne",
             r.get("citation") == "Une citation." and r.get("filets") == 1
             and r.get("paragraphes", 0) >= 3 and r.get("br", 0) >= 1, str(r))
    verifier("liens : libellé, adresse nue sans le point final, sortie protégée",
             r.get("liens") == [["la doc", "https://exemple.org/doc"], ["https://exemple.org/a", "https://exemple.org/a"]]
             and r.get("relsSurs"), str(r))
    verifier("un bloc de code : sa langue, son contenu tel quel, un bouton Copier",
             r.get("langue") == "bash" and r.get("code") == "$ ls -la\n$ echo **pas gras**"
             and r.get("boutonCopier") == "Copier", str(r))

    lc = vu.get("liens-code", {})
    verifier("un lien garde le code, l'emphase et les caractères échappés de son libellé et de son adresse",
             lc.get("liens", [])[:3] == [
                 ["<code>niveaux.py</code>", "https://exemple.org/x"],
                 ["le <strong><code>b</code></strong> de <code>a</code>", "https://exemple.org/y"],
                 ["mon_fichier", "https://exemple.org/mon_fichier"]], str(lc))
    verifier("le code d'un lien n'en sort pas : ni balise par le libellé, ni attribut par l'adresse",
             len(lc.get("liens", [])) == 5 and lc.get("images") == 0
             and lc.get("attributs") == ["href", "rel", "target"]
             and lc["liens"][4][1] == 'https://exemple.org/`" onmouseover="vol(6)" x="`', str(lc))

    li = vu.get("lien-dans-adresse", {})
    verifier("une adresse entre chevrons se lit telle quelle, même si elle contient un lien ou du code",
             li.get("liens") == [[u, u] for u in ("https://exemple.org/a[x](https://exemple.org/b)",
                                                  "https://exemple.org/c`d`")], str(li))

    inj = vu.get("injection", {})
    verifier("aucune balise reçue ne devient du HTML",
             inj.get("scripts") == 0 and inj.get("images") == 0 and inj.get("enClair"), str(inj))
    verifier("un lien javascript: n'est jamais un lien", inj.get("liensJs") == 0, str(inj))

    ni = vu.get("intact", {})
    verifier("snake_case, 2 * 3 * 4 et les tirets bas restent tels quels",
             ni.get("texte") == "mon_fichier_test.py et 2 * 3 * 4 = 24" and ni.get("em") == 0, str(ni))

    st = vu.get("streaming", {})
    verifier("un bloc de code pas encore fermé se montre déjà en bloc",
             st.get("blocs") == 1 and st.get("code") == "git status", str(st))

    c = vu.get("copier", {})
    verifier("Copier copie la commande sans l'invite $", c.get("copie") == "ls -la\necho **pas gras**", str(c))
    verifier("Copier dit que c'est fait", c.get("libelle") == "Copié ✓", str(c))

    ch = vu.get("choix", {})
    verifier("une question et ses options deviennent des boutons",
             ch.get("boutons") == ["1. Garder le thème Bleu", "2. Passer au thème OBSIA", "3. Essayer Violet"], str(ch))
    verifier("un toucher remplit la saisie, sans rien envoyer",
             ch.get("saisie") == "2. Passer au thème OBSIA" and ch.get("envois") == 0, str(ch))
    verifier("pas de choix sans question, ni sur un tour pas fini, ni sur un tour passé",
             ch.get("sansQuestion") == 0 and ch.get("enCours") == 0 and ch.get("passe") == 0, str(ch))

    v = vu.get("voix", {})
    verifier("la voix lit le texte, pas les signes",
             v.get("signes") == [] and "important" in (v.get("texte") or ""), str(v))

    t = vu.get("telephone", {})
    verifier("téléphone : le bloc de code large défile dans son cadre",
             t.get("blocDefile") and t.get("bulleDansLEcran"), str(t))
    verifier("téléphone : Copier et les choix font au moins 44 px",
             t.get("copierHaut", 0) >= 44 and t.get("choixHaut", 0) >= 44, str(t))

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        return 1
    print("\nTout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(issue if issue else (1 if ECHECS else 0))
