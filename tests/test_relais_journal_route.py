#!/usr/bin/env python3
"""Tranche S5 — lire le relevé : GET /relais-journal.

Pendant la semaine de relevé, le relais consigne une ligne par connexion du
bac (mode journal : horodatage, version, hôte, port, octets, durée, refus —
jamais de contenu, jamais d'en-tête, jamais d'URL). Cette suite prouve que la
route qui le rend :

  1. est authentifiée : fermée sans jeton ;
  2. rend les N dernières lignes du journal, dans son ordre (la dernière
     connexion en dernier) ;
  3. filtre par version (paramètre `version`, champ `sous_agent`) ;
  4. borne `n` : rien ne déclenche un 500, les bornesserrent ;
  5. dit un journal absent, et dit un journal vide ;
  6. ne rend **que** les champs du journal — une ligne empoisonnée d'une URL
     ou d'une valeur d'en-tête ne la traverse pas — et ignore une ligne
     illisible sans tomber ;
  7. porte le refus du relais quand la ligne en dit un ;
  8. ne rend jamais une valeur que le journal n'écrit pas — un octet non fini
     (NaN, forgé par un dessous) ne traverse pas : le champ part, la ligne
     reste, et la réponse reste du JSON strict que le navigateur parse
     (revue de la PR n°233).

Usage : python3 tests/test_relais_journal_route.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-relais-journal-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
DONNEES = os.path.join(racine, "donnees")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": DONNEES, "OBSIA_UI_TERMINAL": ""})

from obsia_ui import config, server  # noqa: E402


def demarrer():
    srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def lire(base, chemin, jeton="j"):
    url = f"{base}{chemin}" + (f"{'&' if '?' in chemin else '?'}token={jeton}" if jeton else "")
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, (json.loads(r.read().decode("utf-8"))
                              if r.headers.get("Content-Type", "").startswith("application/json")
                              else r.read())
    except urllib.error.HTTPError as exc:
        corps = exc.read()
        try:
            corps = json.loads(corps.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            pass
        return exc.code, corps


def ligne(sous_agent, hote, port, montants=10, descendants=20, duree=500, refus=""):
    entree = {"horodatage": "2026-11-17T10:00:00+0100", "sous_agent": sous_agent,
              "hote": hote, "port": port, "octets_montants": montants,
              "octets_descendants": descendants, "duree_ms": duree}
    if refus:
        entree["refus"] = refus
    return json.dumps(entree, ensure_ascii=False)


# 1 — fermée sans jeton, avant même qu'un journal existe.
with contextlib.redirect_stderr(io.StringIO()):
    srv, base = demarrer()
st, corps = lire(base, "/relais-journal", jeton="")
verifier("fermée sans jeton", st == 401, (st, corps[:80] if isinstance(corps, bytes) else corps))

# 5 — un journal absent se dit.
st, corps = lire(base, "/relais-journal")
verifier("journal absent : dit absent, lignes vides",
         st == 200 and isinstance(corps, dict) and corps["journal"] == "absent" and corps["lignes"] == [], (st, corps))

# 5 — un journal vide se dit.
os.makedirs(DONNEES, exist_ok=True)
JOURNAL = os.path.join(DONNEES, "relais-journal.jsonl")
open(JOURNAL, "w", encoding="utf-8").close()
st, corps = lire(base, "/relais-journal")
verifier("journal vide : dit vide", st == 200 and corps["journal"] == "vide" and corps["lignes"] == [], (st, corps))

# 2 — les lignes : N dernières, ordre du journal (la dernière en dernier).
with open(JOURNAL, "w", encoding="utf-8") as f:
    for i in range(1, 6):
        e = json.loads(ligne("v1", "api.mistral.ai", 443, montants=i))
        e["horodatage"] = f"2026-11-17T10:0{i}:00+0100"
        f.write(json.dumps(e, ensure_ascii=False) + "\n")
st, corps = lire(base, "/relais-journal")
verifier("cinq lignes rendues, la dernière en dernier",
         st == 200 and len(corps["lignes"]) == 5
         and corps["lignes"][-1]["horodatage"].endswith("10:05:00+0100"), (st, corps.get("lignes")) if isinstance(corps, dict) else st)

# 2' — n=2 : les deux dernières, pas les deux premières.
st, corps = lire(base, "/relais-journal?n=2")
verifier("n=2 : les deux dernières lignes",
         st == 200 and len(corps["lignes"]) == 2
         and corps["lignes"][0]["horodatage"].endswith("10:04:00+0100")
         and corps["lignes"][1]["horodatage"].endswith("10:05:00+0100"), (st, corps.get("lignes")))

# 4 — n invalide ou délirant : jamais de 500, borné.
for n in ["0", "-3", "pas-un-nombre", "999999"]:
    st, _ = lire(base, f"/relais-journal?n={n}")
    verifier(f"n={n} : pas de 500", st == 200, st)
st, corps = lire(base, "/relais-journal?n=999999")
verifier("n délirant : borné, tout le journal est là (5 lignes)",
         len(corps["lignes"]) == 5, len(corps["lignes"]))
st, corps = lire(base, "/relais-journal?n=0")
verifier("n=0 : le minimum, pas le vide absolu", len(corps["lignes"]) >= 1, len(corps["lignes"]))

# 3 — filtre par version (champ sous_agent du journal).
with open(JOURNAL, "a", encoding="utf-8") as f:
    f.write(ligne("v2", "claude.example", 443) + "\n")
st, corps = lire(base, "/relais-journal?version=v2")
verifier("version=v2 : sa ligne seule",
         st == 200 and len(corps["lignes"]) == 1
         and corps["lignes"][0]["sous_agent"] == "v2"
         and corps["lignes"][0]["hote"] == "claude.example", (st, corps.get("lignes")))
st, corps = lire(base, "/relais-journal?version=personne")
verifier("version inconnue : aucune ligne, journal encore là",
         st == 200 and corps["lignes"] == [] and corps["journal"] == "present", (st, corps))

# 7 — le refus du relais traversé tel quel.
with open(JOURNAL, "a", encoding="utf-8") as f:
    f.write(ligne("v1", "refuse-par-exces.example", 443, refus="plafond_de_version") + "\n")
st, corps = lire(base, "/relais-journal?version=v1&n=1")
verifier("le refus traverse (en évidence dans la vue)",
         st == 200 and len(corps["lignes"]) == 1
         and corps["lignes"][0]["refus"] == "plafond_de_version", (st, corps.get("lignes")))

# 6 — une ligne empoisonnée ne rend ni URL ni valeur d'en-tête ; une
# ligne illisible est ignorée ; la route ne tombe pas.
with open(JOURNAL, "a", encoding="utf-8") as f:
    f.write(json.dumps({"horodatage": "2026-11-17T11:00:00+0100", "sous_agent": "v1",
                        "hote": "piege.example", "port": 443, "octets_montants": 1,
                        "octets_descendants": 2, "duree_ms": 3,
                        "url": "https://secret.example/chemin?cle=xyz",
                        "en_tete": "Authorization: Bearer LE-SECRET"}, ensure_ascii=False) + "\n")
    f.write("{ceci n'est pas du json\n")
st, corps = lire(base, "/relais-journal")
texte = json.dumps(corps, ensure_ascii=False)
verifier("aucune URL, aucune valeur d'en-tête dans la réponse",
         st == 200 and "secret.example" not in texte and "LE-SECRET" not in texte, (st, texte[:120]))
piege = [l for l in corps["lignes"] if l["hote"] == "piege.example"]
verifier("la ligne empoisonnée passe, yeux bandés : champs du journal seuls",
         len(piege) == 1 and set(piege[0]) == {"horodatage", "sous_agent", "hote", "port",
                                              "octets_montants", "octets_descendants", "duree_ms"},
         sorted(piege[0]) if piege else None)
verifier("la ligne illisible est ignorée, la route tient", st == 200, st)

# Revue de la PR n°233 : une valeur non finie (octets forgés en NaN) ne
# doit jamais partir dans la réponse — `json.dumps` écrirait « NaN », que
# le strict JSON du navigateur refuse, et la vue entière en disparaîtrait.
# Un octet que le journal n'écrit jamais ne traverse pas ; le champ part.
with open(JOURNAL, "a", encoding="utf-8") as f:
    f.write('{"horodatage": 123, "sous_agent": "forge", "hote": "forge.example", '
            '"port": 443, "octets_montants": "12", "octets_descendants": NaN}\n')
st, corps = lire(base, "/relais-journal")
texte_brut = json.dumps(corps, ensure_ascii=False)
verifier("la ligne forgée à valeurs impossibles ne bloque pas la réponse",
         st == 200 and "api.mistral.ai" in texte_brut, (st, str(corps)[:150]))
forge = [l for l in (corps or {}).get("lignes", []) if l.get("hote") == "forge.example"]
verifier("un octet non fini ne traverse pas : le champ part, la ligne reste",
         len(forge) == 1 and "octets_descendants" not in forge[0], forge)
verifier("la réponse reste du JSON strict — jamais le mot NaN",
         "NaN" not in texte_brut and "Infinity" not in texte_brut, texte_brut[:150])

srv.shutdown()

print()
if not ECHECS:
    print("relais-journal : tout passe")
if __name__ == "__main__":
    sys.exit(1 if ECHECS else 0)
