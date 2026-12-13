"""Les pièces jointes (2026-12-13) : une photo, une capture ou un fichier,
joint depuis le « + » d'Envoyer.

Ce que cette suite prouve, côté serveur (`POST /sessions/<id>/pieces-jointes`) :

  1. jeton exigé ; session inconnue : 404 ;
  2. liste fermée de types, vérifiée deux fois — extension **et** premiers
     octets : un `.png` qui n'en est pas un est refusé, un `.exe` aussi ;
  3. 20 Mo au plus, refusé **avant** lecture ;
  4. session de chantier : rangé dans `PROJETS/<projet>/documents/`, créé
     s'il manque, et commité par l'interface — ce fichier seul ;
  5. session sans chantier : rangé dans le dossier de données de l'interface,
     rien dans le coffre ;
  6. nom daté et assaini, jamais d'écrasement, jamais hors du dossier ;
  7. la réponse donne le chemin absolu, que la page ajoute au message.
"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
import zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = os.path.realpath(tempfile.mkdtemp(prefix="obsia-pj-coffre-"))
donnees = os.path.realpath(tempfile.mkdtemp(prefix="obsia-pj-donnees-"))
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: false\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-13-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: alpha\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")
autre = os.path.join(coffre, "PROJETS", "alpha", "autre.md")
open(autre, "w", encoding="utf-8").write("avant\n")
for args in (["init", "-q"], ["config", "user.name", "essai"], ["config", "user.email", "essai@exemple.invalid"],
             ["add", "--", carnet, "PROJETS/alpha/autre.md"], ["commit", "-qm", "départ"]):
    subprocess.run(["git", "-C", coffre, *args], check=True, capture_output=True)
open(autre, "w", encoding="utf-8").write("modifiée par quelqu'un d'autre\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, pieces_jointes, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def requete(methode, chemin, corps=b"", entetes=None, jeton="j"):
    url = f"{base}{chemin}" + (f"?token={jeton}" if jeton else "")
    r = urllib.request.Request(url, method=methode, data=corps, headers=entetes or {})
    try:
        with urllib.request.urlopen(r) as rep:
            return rep.status, json.load(rep)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.load(e)
        except ValueError:
            return e.code, {}


def joindre(id_session, nom, octets, jeton="j", longueur=None):
    entetes = {"X-Nom-Fichier": urllib.parse.quote(nom), "Content-Type": "application/octet-stream"}
    if longueur is not None:
        entetes["Content-Length"] = str(longueur)
    return requete("POST", f"/sessions/{id_session}/pieces-jointes", octets, entetes, jeton)


def git(*args):
    return subprocess.run(["git", "-C", coffre, "-c", "core.quotePath=false", *args],
                          capture_output=True, text=True).stdout


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PDF = b"%PDF-1.7\n" + b"x" * 64
HEIC = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64


def docx():
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
    return tampon.getvalue()


try:
    code, s_chantier = requete("POST", "/sessions", json.dumps({"chantier": carnet}).encode(),
                               {"Content-Type": "application/json"})
    verifier("une session de chantier se crée", code == 201, (code, s_chantier))
    code, s_libre = requete("POST", "/sessions", json.dumps({"agent": "assistant"}).encode(),
                            {"Content-Type": "application/json"})
    verifier("une session sans chantier se crée", code == 201, (code, s_libre))
    idc, idl = s_chantier.get("id"), s_libre.get("id")

    # 1. jeton, session
    code, _ = joindre(idc, "capture.png", PNG, jeton="faux")
    verifier("sans jeton valide : 401", code == 401, code)
    code, _ = joindre("inconnue", "capture.png", PNG)
    verifier("session inconnue : 404", code == 404, code)

    # 4. chantier : documents/ créé, fichier rangé, commité seul
    documents = os.path.join(coffre, "PROJETS", "alpha", "documents")
    verifier("au départ, le projet n'a pas de documents/", not os.path.exists(documents))
    code, r = joindre(idc, "Capture d'écran 2026.png", PNG)
    chemin = r.get("chemin", "")
    verifier("une capture PNG est acceptée", code == 201, (code, r))
    verifier("… rangée dans PROJETS/alpha/documents/, créé pour l'occasion",
             os.path.dirname(chemin) == documents and os.path.isfile(chemin), chemin)
    verifier("… le contenu est celui envoyé", os.path.isfile(chemin) and open(chemin, "rb").read() == PNG)
    nom = os.path.basename(chemin)
    verifier("… le nom est daté et assaini (ni espace ni apostrophe)",
             len(nom) > 16 and nom[:4].isdigit() and nom.endswith(".png") and " " not in nom and "'" not in nom, nom)
    relatif = os.path.relpath(chemin, coffre)
    commit = git("show", "--format=%s", "--name-only", "HEAD").strip().splitlines()
    verifier("… commité par l'interface, ce fichier seul",
             [l for l in commit[1:] if l] == [relatif] and commit[0].startswith("obsia-ui : pièce jointe"), commit)
    verifier("… la note modifiée d'un autre écrivain n'entre pas dans le commit",
             "PROJETS/alpha/autre.md" in git("status", "--short"), git("status", "--short"))
    verifier("… la réponse le dit commité", bool(r.get("commit")), r)

    # 6. jamais d'écrasement
    code, r2 = joindre(idc, "Capture d'écran 2026.png", PNG)
    verifier("le même nom, envoyé deux fois : un second fichier, le premier intact",
             code == 201 and r2.get("chemin") != chemin and open(chemin, "rb").read() == PNG, (code, r2))
    code, r3 = joindre(idc, "../../../evade.pdf", PDF)
    verifier("un nom qui remonte l'arborescence reste dans documents/",
             code == 201 and os.path.dirname(r3.get("chemin", "")) == documents, (code, r3))

    # 2. liste fermée, signature vérifiée
    for nom_ok, octets in (("photo.jpg", JPEG), ("photo.jpeg", JPEG), ("photo.heic", HEIC), ("image.webp", WEBP),
                           ("doc.pdf", PDF), ("notes.md", "# Titre\n".encode()), ("table.csv", b"a,b\n1,2\n"),
                           ("lisez.txt", "été\n".encode()), ("rapport.docx", docx())):
        code, r = joindre(idl, nom_ok, octets)
        verifier(f"accepté : {nom_ok}", code == 201, (code, r))
    for nom_ko, octets, raison in (("faux.png", b"MZ\x90\x00" + b"\x00" * 64, "contenu"),
                                   ("outil.exe", b"MZ\x90\x00", "type"),
                                   ("archive.zip", docx(), "type"),
                                   ("faux.docx", b"PK\x03\x04" + b"\x00" * 64, "contenu"),
                                   ("binaire.txt", b"\x00\x01\x02\xff", "contenu"),
                                   ("sans-extension", PNG, "type")):
        code, r = joindre(idl, nom_ko, octets)
        verifier(f"refusé : {nom_ko} ({raison}), avec la raison", code == 400 and r.get("erreur"), (code, r))

    # 3. taille
    code, r = joindre(idl, "gros.png", PNG, longueur=pieces_jointes.TAILLE_MAX + 1)
    verifier("au-delà de 20 Mo : refusé avant lecture, avec la limite dite",
             code in (400, 413) and "20" in (r.get("erreur") or ""), (code, r))
    code, r = joindre(idl, "vide.png", b"")
    verifier("un fichier vide est refusé", code == 400, (code, r))

    # Relecture #328 : durcissements.
    # n° 3 — un dossier de rangement qui est un lien n'est pas suivi.
    cible_lien = os.path.realpath(tempfile.mkdtemp(prefix="obsia-pj-dehors-"))
    os.makedirs(os.path.join(coffre, "PROJETS", "beta", "carnets"))
    carnet_b = "PROJETS/beta/carnets/2026-12-13-beta.md"
    open(os.path.join(coffre, carnet_b), "w").write("---\nprojet: beta\nagent: assistant\nstatut: en cours\n---\n")
    os.symlink(cible_lien, os.path.join(coffre, "PROJETS", "beta", "documents"))
    code, s_b = requete("POST", "/sessions", json.dumps({"chantier": carnet_b}).encode(), {"Content-Type": "application/json"})
    code, r = joindre(s_b.get("id"), "capture.png", PNG)
    verifier("relecture #328 : documents/ qui est un lien — refusé, rien écrit hors du coffre",
             code == 400 and os.listdir(cible_lien) == [], (code, r, os.listdir(cible_lien)))
    # n° 1 — une longueur illisible est une faute du client (400), et la
    # connexion ne survit pas à un envoi (un corps plus long que annoncé ne
    # devient pas la requête suivante).
    import http.client
    hote, port = srv.server_address[:2]
    cx = http.client.HTTPConnection(hote, port, timeout=10)
    cx.putrequest("POST", f"/sessions/{idl}/pieces-jointes?token=j")
    cx.putheader("X-Nom-Fichier", "a.png"); cx.putheader("Content-Length", "abc"); cx.endheaders()
    rep = cx.getresponse(); rep.read()
    verifier("relecture #328 : Content-Length illisible → 400", rep.status == 400, rep.status)
    cx = http.client.HTTPConnection(hote, port, timeout=10)
    cx.request("POST", f"/sessions/{idl}/pieces-jointes?token=j", body=PNG, headers={"X-Nom-Fichier": "a.png"})
    rep = cx.getresponse(); rep.read()
    # Le serveur parle HTTP/1.0 et ferme déjà chaque connexion ; le gestionnaire
    # la ferme aussi explicitement, si le protocole change un jour.
    verifier("relecture #328 : la connexion se ferme après un envoi", rep.will_close is True, rep.version)
    # n° 2 — le commit ne prend que le contenu envoyé, binaire compris.
    from obsia_ui import ligne_de_tour
    chemin_b = os.path.join(coffre, "PROJETS", "alpha", "documents", "temoin.png")
    open(chemin_b, "wb").write(b"\x89PNG change par un autre")
    try:
        ligne_de_tour.commiter_ecriture(coffre, [chemin_b], "essai", cible=chemin_b, attendu=PNG)
        refuse = False
    except ligne_de_tour.LigneRefusee:
        refuse = True
    verifier("relecture #328 : un fichier binaire changé depuis l'envoi n'est pas commité",
             refuse and "temoin.png" not in git("log", "--name-only", "--format="), refuse)
    os.unlink(chemin_b)

    # 5. sans chantier : dossier de données, rien dans le coffre
    code, r = joindre(idl, "photo.png", PNG)
    dossier = os.path.join(donnees, "pieces-jointes", idl)
    verifier("sans chantier : rangé dans le dossier de données de l'interface",
             code == 201 and os.path.dirname(r.get("chemin", "")) == dossier, (code, r))
    verifier("… et non commité (hors du coffre)", not r.get("commit"), r)
    verifier("… le dossier de données n'est pas dans le coffre", os.path.commonpath([coffre, dossier]) != coffre)

    # 8. la page (Chromium, format téléphone)
    import shutil
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        avant_tours = len(requete("GET", f"/sessions/{idl}")[1].get("tours", []))
        sortie = subprocess.run([node, os.path.join(ICI, "pieces_jointes_page.mjs"), f"{base}/?token=j", idl],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        o, d = m.get("ouvert", {}), m.get("deplie", {})
        verifier("page : le « + » porte une ligne « Joindre ▾ », repliée",
                 (o.get("ligne") or {}).get("texte") == "Joindre ▾" and (o.get("ligne") or {}).get("deplie") == "false"
                 and o.get("entrees") == [], str(o))
        verifier("page : dépliée, elle propose « Photo » et « Fichier », chacune liée à son champ",
                 d.get("entrees") == [{"texte": "Photo", "pour": "champ-piece-photo"},
                                      {"texte": "Fichier", "pour": "champ-piece-fichier"}], str(d.get("entrees")))
        ap, af = d.get("acceptPhoto") or "", d.get("acceptFichier") or ""
        verifier("page : « Photo » n'accepte que des images (galerie, appareil photo)",
                 "image/*" in ap and ".heic" in ap and not any(x in ap for x in (".pdf", ".docx", ".csv", ".txt")), ap)
        verifier("page : « Fichier » n'accepte que des documents (gestionnaire de fichiers)",
                 all(x in af for x in (".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md"))
                 and "image/" not in af and ".png" not in af and ".exe" not in af, af)
        js = open(os.path.join(os.path.dirname(ICI), "obsia_ui", "static", "terminal.js"), encoding="utf-8").read()
        verifier("page : aucun champ de pièce jointe ouvert par un clic de script",
                 not re.search(r"champ-piece-(photo|fichier|jointe)\"\)\.click\(", js), "un .click() par script subsiste")
        rf = m.get("refuse", {})
        verifier("page : un type refusé le dit tout de suite, et rien ne s'attache",
                 rf.get("etiquette") is None and "outil.exe" in (rf.get("refus") or ""), str(rf))
        at = m.get("attachee", {})
        verifier("page : la capture choisie s'affiche en étiquette (nom et taille)",
                 "capture.png" in (at.get("etiquette") or "") and "o" in (at.get("etiquette") or ""), str(at))
        verifier("page : ✕ ôte l'étiquette", m.get("otee", {}).get("etiquette") is None, str(m.get("otee")))
        env = m.get("envoyee", {})
        verifier("page : envoyée, l'étiquette disparaît et la saisie se vide",
                 env.get("etiquette") is None and env.get("saisie") == "", str(env))
        tours = requete("GET", f"/sessions/{idl}")[1].get("tours", [])
        dernier = tours[-1].get("instruction", "") if len(tours) > avant_tours else ""
        attendu = os.path.join(donnees, "pieces-jointes", idl)
        verifier("page : le message porte le texte et « Pièce jointe : `<chemin>` », fichier rangé",
                 dernier.startswith("Regarde ça") and f"Pièce jointe : `{attendu}" in dernier
                 and os.path.isfile(dernier.split("`")[1]), dernier)
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
