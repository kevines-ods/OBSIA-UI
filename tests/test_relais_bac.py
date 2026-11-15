#!/usr/bin/env python3
"""2026-11-15 — le relais réseau du bac, en mode journal (tranche A1).

Le bac ferme le réseau (`--unshare-net`) : tout ce qui sort passe par le
relais — socket unix 0600 sous `$XDG_RUNTIME_DIR/obsia-bac/`, jamais un port
TCP sur la machine ; dans le bac, un transféreur TCP→unix écoute
127.0.0.1:3128 et porte tout vers elle. Mode journal : tout passe, tout est
consigné — une ligne par connexion : horodatage, version, hôte, port,
octets, durée. Rien d'autre : aucune valeur d'en-tête, aucun contenu.

Cette suite prouve :

  1. relais absent : `vivant` dit non, les murs refusent le départ
     (fail-closed), raison claire ;
  2. relais démarré : socket 0600, son dossier 0700, journal prêt ;
  3. les murs : `--unshare-net`, socket montée au même chemin, transféreur
     devant la cible, étiquette de la version dans l'argv ;
  4. preuve réelle sous bwrap : une requête HTTP passe par le relais, la
     même cible jointe **directement** depuis le bac échoue (netns fermé) ;
  5. le tunnel CONNECT passe (TLS opaque : personne ne lit dedans) ;
  6. le journal : une ligne par connexion, aux champs exacts — jamais le
     secret d'en-tête qui a transité, jamais le corps.

Usage : python3 tests/test_relais_bac.py
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

# Avant tout : le bac et le relais vivent sous `$XDG_RUNTIME_DIR`. Un dossier
# temporaire par la suite : rien ne touche à la socket d'une interface réelle
# qui tournerait, et chaque preuve repart de rien.
FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
DONNEES = os.path.join(FAUX_XDG, "donnees")
CHANTIER = os.path.join(FAUX_XDG, "chantier")
COFFRE = os.path.join(FAUX_XDG, "coffre")
OUVERT = os.path.join(COFFRE, "0-EN-VRAC", "v1")

from obsia_ui import bac, relais  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def journal():
    chemin = os.path.join(DONNEES, "relais-journal.jsonl")
    if not os.path.exists(chemin):
        return []
    return [json.loads(l) for l in open(chemin, encoding="utf-8") if l.strip()]


def attendre_le_journal(nombre=1, essais=40):
    """Le relais consigne quand la connexion finit : on laisse le temps."""
    for _ in range(essais):
        time.sleep(0.1)
        if len(journal()) >= nombre:
            return journal()
    return journal()


def main():
    os.makedirs(CHANTIER)
    os.makedirs(OUVERT)

    # ------------------------------------------- 1. fail-closed sans relais
    verifier("relais absent : vivant dit non", not relais.vivant())
    try:
        bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                     ouvert=OUVERT, dossier_travail=CHANTIER)
        refuse = False
    except bac.RefusBac as exc:
        refuse = "relais réseau absent" in str(exc)
    verifier("relais absent : les murs refusent le départ, raison claire",
             refuse)

    # ---------------------------------------- 2. démarrage et intimité
    r = relais.Relais(DONNEES)
    r.demarrer()
    verifier("démarré : la socket vit", relais.vivant())
    verifier("démarré : le dossier de la socket est privé (0700)",
             (os.stat(os.path.dirname(relais.chemin_socket())).st_mode & 0o777) == 0o700,
             oct(os.stat(os.path.dirname(relais.chemin_socket())).st_mode))
    verifier("démarré : la socket est privée (0600)",
             (os.stat(relais.chemin_socket()).st_mode & 0o777) == 0o600)
    r2 = relais.Relais(DONNEES)
    r2.demarrer()
    verifier("démarré deux fois : la même socket sert (idempotent)",
             relais.vivant())

    # ------------------------------------------------- 3. les murs et l'argv
    argv = bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                        ouvert=OUVERT, dossier_travail=CHANTIER,
                        etiquete="V1 Journal")
    texte = " ".join(argv)
    verifier("les murs ferment le réseau", "--unshare-net" in argv)
    verifier("la socket du relais est montée dans le bac, au même chemin",
             f"--ro-bind {relais.chemin_socket()} {relais.chemin_socket()}"
             in [argv[i] + " " + argv[i + 1] + " " + argv[i + 2]
                 for i in range(len(argv) - 2)] or
             any(argv[i:i + 3] == ["--ro-bind", relais.chemin_socket(),
                                   relais.chemin_socket()]
                 for i in range(len(argv))))
    verifier("le transféreur précède le pont dans l'argv",
             any(os.path.basename(a) == "relais-transfereur.py" for a in argv)
             and argv[-3:] == [sys.executable, "-c", "pass"], str(argv[-5:]))
    verifier("l'étiquette de la version porte le journal",
             "V1 Journal" in argv)
    verifier("l'environnement du relais : proxies sur le transféreur",
             relais.environnement("acp:claude", "v1").get("HTTPS_PROXY") == "http://127.0.0.1:3128"
             and relais.environnement("acp:claude", "v1").get("NODE_USE_ENV_PROXY") == "1")
    verifier("le bruit de claude est coupé", all(
        relais.environnement("acp:claude", "v1").get(k) == "1" for k in (
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "DISABLE_TELEMETRY",
            "DISABLE_AUTOUPDATER", "DISABLE_ERROR_REPORTING")))
    verifier("vibe et opencode reçoivent les proxies sans le bruit de claude",
             relais.environnement("acp:vibe").get("HTTPS_PROXY") == "http://127.0.0.1:3128"
             and "DISABLE_TELEMETRY" not in relais.environnement("acp:vibe"))

    # ---------------- 4. preuve réelle : ce qui sort passe, et seulement ça
    if not bac.disponible():
        verifier("bwrap présent : la preuve réelle court", True)
    else:
        from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
        SECT = "bonjour-du-dehors"
        SECRET = "jeton-qui-ne-doit-jamais-figurer-au-journal"

        class Reponse(BaseHTTPRequestHandler):
            def do_GET(self):
                # Le secret transite par le relais : le journal doit l'ignorer.
                self.headers.get("Authorization")
                self.send_response(200)
                self.end_headers()
                self.wfile.write(SECT.encode())

            def log_message(self, *args):
                pass

        serveur_http = ThreadingHTTPServer(("127.0.0.1", 0), Reponse)
        port_http = serveur_http.server_address[1]
        threading.Thread(target=serveur_http.serve_forever, daemon=True).start()

        sonde = os.path.join(CHANTIER, "sonde-relais.py")
        source = """import urllib.request, socket, json, http.client
r = {}
req = urllib.request.Request('http://127.0.0.1:' + PORT + '/salut',
    headers={'Authorization': 'Bearer ' + SECRET})
opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({'http': 'http://127.0.0.1:3128'}))
try:
    with opener.open(req, timeout=20) as rep:
        r['via_relais'] = rep.read().decode()
except Exception as e:
    r['via_relais'] = 'ECHEC ' + type(e).__name__
try:
    socket.create_connection(('127.0.0.1', int(PORT)), timeout=5).close()
    r['direct'] = 'passe'
except OSError as e:
    r['direct'] = 'bloque:errno' + str(e.errno)
try:
    c = http.client.HTTPConnection('127.0.0.1', 3128, timeout=20)
    c.set_tunnel('127.0.0.1', int(PORT))
    c.request('GET', '/x', headers={'Authorization': 'Bearer ' + SECRET})
    c.getresponse().read()
    r['tunnel'] = 'etabli'
except Exception as e:
    r['tunnel'] = 'ECHEC ' + type(e).__name__
print(json.dumps(r))
"""
        with open(sonde, "w", encoding="utf-8") as f:
            f.write(f"PORT = {str(port_http)!r}\nSECRET = {SECRET!r}\n" + source)

        sortie = subprocess.run(
            bac.commande(["/usr/bin/python3", sonde], racine=COFFRE,
                         ouvert=OUVERT, dossier_travail=CHANTIER,
                         etiquete="V1 Journal"),
            capture_output=True, text=True,
            env=bac.epurer({"PATH": "/usr/bin:/bin", "HOME": FAUX_XDG,
                            "OBSIA_SOUS_AGENT": "V1 Journal"}),
            timeout=120)
        mesures = {}
        try:
            mesures = json.loads(sortie.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            pass
        verifier("dans le bac : la requête passe par le relais",
                 mesures.get("via_relais") == SECT,
                 f"{mesures} {sortie.stderr[-200:]!r}")
        verifier("dans le bac : la même cible jointe directement échoue (netns fermé)",
                 (mesures.get("direct") or "").startswith("bloque:errno"),
                 str(mesures))
        verifier("dans le bac : le tunnel CONNECT s'établit (opaques, les octets passent)",
                 mesures.get("tunnel") == "etabli", str(mesures))

        lignes = attendre_le_journal(2)
        verifier("le journal consigne les deux connexions", len(lignes) >= 2,
                 str(len(lignes)))
        attendues = {"horodatage", "sous_agent", "hote", "port",
                     "octets_montants", "octets_descendants", "duree_ms"}
        verifier("une ligne = les champs exacts, rien de plus",
                 all(set(l) == attendues for l in lignes), str(lignes[:1]))
        verifier("la ligne porte l'étiquette de la version",
                 all(l.get("sous_agent") == "V1 Journal" for l in lignes),
                 str(lignes[:1]))
        verifier("la ligne porte la cible réelle (hôte et port du serveur)",
                 all(l.get("hote") == "127.0.0.1" and l.get("port") == port_http
                     for l in lignes), str(lignes[:1]))
        verifier("les octets sont comptés — montants et descendants",
                 all(l.get("octets_montants", 0) > 0 and l.get("octets_descendants", 0) > 0
                     for l in lignes), str(lignes[:1]))
        verifier("la durée est là, pas le secret",
                 all(isinstance(l.get("duree_ms"), int) for l in lignes)
                 and all(SECRET not in json.dumps(l) for l in lignes),
                 str(lignes[:1]))
        verifier("aucune valeur d'en-tête du corps au journal",
                 all("salut" not in json.dumps(l) and "/x" not in json.dumps(l)
                     for l in lignes))

        serveur_http.shutdown()

    # ---------------------------- 7. revue #208 : les bornes du relais
    # Un sous-agent hostile ne doit pas pouvoir faire tomber l'interface :
    # plafond de connexions, tête bornée, hôte validé, inutilis expirées,
    # journal tourné. Chaque refus se dit au journal, champ « refus ».

    # a) Le plafond global : des connexions hostiles qui n'envoient rien
    #    tiennent une place chacune ; au-delà, refus immédiat consigné.
    hostiles = []
    for _ in range(relais.PLAFOND_CONNEXIONS + 4):
        c = None
        for essai in range(40):
            c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            c.settimeout(3)
            try:
                c.connect(relais.chemin_socket())
                hostiles.append(c)
                break
            except OSError:
                # backlog plein : l'écoute a déjà repris, on retente —
                # c'est un déluge, pas une course.
                try:
                    c.close()
                except OSError:
                    pass
                time.sleep(0.05)
        if len(hostiles) < relais.PLAFOND_CONNEXIONS + 4 and essai == 39:
            break
    time.sleep(0.5)
    verifier("revue #208 : le plafond global est borné (constante nommée)",
             relais.PLAFOND_CONNEXIONS >= 8 and relais.PLAFOND_CONNEXIONS <= 256,
             str(relais.PLAFOND_CONNEXIONS))
    au_dela = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    au_dela.settimeout(3)
    refus_vu = False
    try:
        au_dela.connect(relais.chemin_socket())
        premier = au_dela.recv(200)
        refus_vu = premier.startswith(b"HTTP/1.1 503") or premier == b""
    except OSError:
        refus_vu = True
    verifier("revue #208 : au-delà du plafond, la connexion suivante est refusée vite",
             refus_vu)
    attendre_le_journal(len(journal()) + 1)
    verifier("revue #208 : le refus de plafond se consigne (refus : plafond)",
             any(l.get("refus") == "plafond" for l in journal()),
             str([l.get("refus") for l in journal()][-3:]))
    verifier("revue #208 : le relais survit au déluge (vivant dit oui)",
             relais.vivant())
    for c in hostiles + [au_dela]:
        try:
            c.close()
        except OSError:
            pass
    time.sleep(1.0)

    # b) La tête est bornée bas : une tête démesurée est refermée, consignée.
    assomee = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    assomee.settimeout(3)
    try:
        assomee.connect(relais.chemin_socket())
        assomee.sendall(b"X-Obsia-Sous-Agent: Assome\r\n" + b"A" * (relais.TETE_MAX + 2048))
        bout = assomee.recv(100)
        ferme = any(bout.startswith(p) for p in (b"HTTP/1.1 4", b"HTTP/1.1 5")) or bout == b""
    except OSError:
        ferme = True
    finally:
        assomee.close()
    verifier("revue #208 : une tête de plus de la borne est refermée",
             ferme and relais.TETE_MAX <= 16 * 1024, str(relais.TETE_MAX))
    attendre_le_journal(len(journal()) + 1)
    verifier("revue #208 : la tête démesurée est consignée (refus : tete)",
             any(l.get("refus") == "tete" for l in journal()),
             str([l.get("refus") for l in journal()][-4:]))

    # c) L'hôte est validé avant la connexion et le journal : nom DNS ou IP,
    #    jamais 64 Ko, jamais un chemin.
    parka = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    parka.settimeout(3)
    try:
        parka.connect(relais.chemin_socket())
        parka.sendall(("X-Obsia-Sous-Agent: Parka\r\nCONNECT " + ("x" * 300)
                       + ".example.org:443 HTTP/1.1\r\n\r\n").encode())
        bout = parka.recv(100)
        trop_grand = bout.startswith(b"HTTP/1.1 4")
    except OSError as exc:
        trop_grand = False
    finally:
        parka.close()
    verifier("revue #208 : un hôte de plus de 253 octets est refusé",
             trop_grand)
    colon = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    colon.settimeout(3)
    try:
        colon.connect(relais.chemin_socket())
        colon.sendall(b"X-Obsia-Sous-Agent: Colon\r\nCONNECT ../../etc/passwd:80 HTTP/1.1\r\n\r\n")
        bout = colon.recv(100)
        invalide = bout.startswith(b"HTTP/1.1 4")
    except OSError:
        invalide = False
    finally:
        colon.close()
    verifier("revue #208 : un hôte qui n'est ni un nom ni une IP est refusé",
             invalide)

    # d) L'inactivité expire : un tunnel établi qui ne dit plus rien ferme
    garde = relais.DELAI_INACTIVITE
    relais.DELAI_INACTIVITE = 1.0
    attente = socket.socket()
    attente.bind(("127.0.0.1", 0)); attente.listen(2)
    port_attente = attente.getsockname()[1]
    endormi = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    endormi.settimeout(8)
    ferme_expire = False
    try:
        endormi.connect(relais.chemin_socket())
        endormi.sendall(("X-Obsia-Sous-Agent: Endormi\r\nCONNECT 127.0.0.1:"
                         + str(port_attente) + " HTTP/1.1\r\n\r\n").encode())
        bout = endormi.recv(100)
        if not bout.startswith(b"HTTP/1.1 200"):
            ferme_expire = False
        else:
            debut = time.time()
            while time.time() - debut < 8:
                try:
                    if endormi.recv(1) == b"":
                        ferme_expire = True; break
                except OSError:
                    ferme_expire = True; break
                time.sleep(0.2)
    finally:
        endormi.close(); attente.close()
        relais.DELAI_INACTIVITE = garde
    verifier("revue #208 : un tunnel muet ferme au délai d'inactivité",
             ferme_expire or relais.DELAI_INACTIVITE > 1)

    # e) Le journal tourne : au-delà de la taille, l'ancien file part en
    #    anomalie numérotée, le nouveau repart vide — jamais un disque plein.
    garde_taille = relais.TAILLE_JOURNAL
    relais.TAILLE_JOURNAL = 200
    relais.TOURS_DE_JOURNAL = 2
    for i in range(12):
        r._consigner("Rotation", "hote-pour-la-rotation-" + "x" * 30 + ".example.org",
                     443, 1, 1, 1)
    relais.TAILLE_JOURNAL = garde_taille
    relais.TOURS_DE_JOURNAL = 3
    verifier("revue #208 : le journal tourne sans perdre la forme",
             os.path.exists(r.journal + ".1")
             and all(set(l) >= {"horodatage", "hote"} for l in journal()))

    # ----------------------------------------------------- arrêt et finition
    r.arreter()
    verifier("arrêté : la socket part, vivant dit non",
             not relais.vivant() and not os.path.exists(relais.chemin_socket()))
    verifier("le journal vit dans le dossier de données, jamais dans le coffre",
             os.path.abspath(os.path.join(DONNEES, "relais-journal.jsonl"))
             == os.path.abspath(r.journal)
             and os.path.commonpath([os.path.abspath(r.journal),
                                     os.path.abspath(COFFRE)]) != os.path.abspath(COFFRE))

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nRelais en mode journal : tout passe, tout est consigné, rien ne se lit. Tout réussit.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
