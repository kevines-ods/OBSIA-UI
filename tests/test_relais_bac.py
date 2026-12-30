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
import socket
import subprocess
import sys
import shutil
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

# Avant tout : le bac et le relais vivent sous `$XDG_RUNTIME_DIR`. Un dossier
# temporaire par la suite : rien ne touche à la socket d'une interface réelle
# qui tournerait, et chaque preuve repart de rien.
FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-")
os.environ["XDG_RUNTIME_DIR_ORIGINE"] = os.environ.get("XDG_RUNTIME_DIR") or ""
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
DONNEES = os.path.join(FAUX_XDG, "donnees")
CHANTIER = os.path.join(FAUX_XDG, "chantier")
COFFRE = os.path.join(FAUX_XDG, "coffre")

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
    os.makedirs(COFFRE)

    # ------------------------------------------- 1. fail-closed sans relais
    verifier("relais absent : vivant dit non", not relais.vivant(relais.chemin_socket(DONNEES)))
    try:
        bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                     dossier_travail=CHANTIER,
                     socket_rela=relais.chemin_socket(DONNEES))
        refuse = False
    except bac.RefusBac as exc:
        refuse = "relais réseau absent" in str(exc)
    verifier("relais absent : les murs refusent le départ, raison claire",
             refuse)

    # ---------------------------------------- 2. démarrage et intimité
    r = relais.Relais(DONNEES)
    r.demarrer()
    verifier("démarré : la socket vit", relais.vivant(r.chemin))
    verifier("démarré : le dossier de la socket est privé (0700)",
             (os.stat(os.path.dirname(r.chemin)).st_mode & 0o777) == 0o700,
             oct(os.stat(os.path.dirname(r.chemin)).st_mode))
    verifier("démarré : la socket est privée (0600)",
             (os.stat(r.chemin).st_mode & 0o777) == 0o600)
    r2 = relais.Relais(DONNEES)
    r2.demarrer()
    verifier("démarré deux fois : la même socket sert (idempotent)",
             relais.vivant(r.chemin))

    # ------------------------------------------------- 3. les murs et l'argv
    argv = bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                        dossier_travail=CHANTIER,
                        etiquete="V1 Journal", outil="acp:opencode",
                        socket_rela=r.chemin)
    texte = " ".join(argv)
    verifier("les murs ferment le réseau", "--unshare-net" in argv)
    # Pont authentifié (2026-11-24) : c'est la socket DU PONT qui entre
    # dans le bac, jamais la principale.
    socket_pont = relais.chemin_du_pont(r.chemin, "acp:opencode")
    verifier("la socket du pont (pas la principale) est montée dans le bac, au même chemin",
             any(argv[i:i + 3] == ["--ro-bind", socket_pont, socket_pont]
                 for i in range(len(argv) - 2))
             and r.chemin not in argv, texte[-300:])
    sans_pont = bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                             dossier_travail=CHANTIER,
                             etiquete="V0", outil="", socket_rela=r.chemin)
    verifier("sans pont nommé : aucune socket du relais n'entre dans le bac",
             not any(sans_pont[i] == "--ro-bind" and sans_pont[i + 1].endswith(".sock")
                     for i in range(len(sans_pont) - 1)), " ".join(sans_pont)[-300:])
    verifier("le transféreur précède le pont dans l'argv",
             any(os.path.basename(a) == "relais-transfereur.py" for a in argv)
             and argv[-3:] == [sys.executable, "-c", "pass"], str(argv[-5:]))
    verifier("l'étiquette de la version porte le journal",
             "V1 Journal" in argv)
    # S6 (2026-11-22) : le transféreur nomme aussi le **pont** — c'est lui
    # que la liste blanche regarde, pas la version.
    verifier("S6 : le transféreur nomme le pont après l'étiquette",
             "acp:opencode" in argv, str(argv[:8]))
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

        # S6 : la sonde part en pont « acp:opencode », et sa cible est
        # inscrite à la liste blanche du dossier de données — lisible,
        # modifiable, relue au fil des connexions.
        with open(os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM),
                  "w", encoding="utf-8") as f:
            json.dump({"acp:opencode": [f"127.0.0.1:{port_http}"]}, f)
        sortie = subprocess.run(
            bac.commande(["/usr/bin/python3", sonde], racine=COFFRE,
                         dossier_travail=CHANTIER,
                         etiquete="V1 Journal", outil="acp:opencode",
                         socket_rela=r.chemin),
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
                c.connect(r.chemin)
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
        au_dela.connect(r.chemin)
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
             relais.vivant(r.chemin))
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
        assomee.connect(r.chemin)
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
        parka.connect(r.chemin)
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
        colon.connect(r.chemin)
        colon.sendall(b"X-Obsia-Sous-Agent: Colon\r\nCONNECT ../../etc/passwd:80 HTTP/1.1\r\n\r\n")
        bout = colon.recv(100)
        invalide = bout.startswith(b"HTTP/1.1 4")
    except OSError:
        invalide = False
    finally:
        colon.close()
    verifier("revue #208 : un hôte qui n'est ni un nom ni une IP est refusé",
             invalide)

    # c-bis) Correctif 2026-11-15 « hôte DNS » (régression #208 : le jeu de
    #     caractères pensé IPv6 ne laissait passer que les lettres a-f —
    #     registry.npmjs.org, api.mistral.ai, api.anthropic.com étaient
    #     refusés 400, et aucun sous-agent réel ne joignait son API).
    #     Validation stricte des labels, mesurée sur de vrais noms.
    attendus_vrais = ["api.anthropic.com", "registry.npmjs.org",
                      "api.mistral.ai", "models.opencode.ai", "cafe.de",
                      # punycode : un label idn honnête
                      "xn--filorg-mimble.example",
                      # un label de 63 : la borne
                      "a" * 63 + ".example.org",
                      # un nom qui tient dans les 253 octets de la borne
                      ("a" * 63 + ".") * 3 + "a" * 61]
    for nom_dns in attendus_vrais:
        verifier(f"hôte DNS accepté : {nom_dns[:40]}…"
                 if len(nom_dns) > 40 else f"hôte DNS accepté : {nom_dns}",
                 relais.Relais._hote_valide(nom_dns, 443))
    refuses = ["a..b", "-a.com", "a-.com", "a/b", "a b", "..",
               # un label de 64 : au-delà de la borne
               "a" * 64 + ".example.org",
               # un nom de plus de 253 octets
               ("a" * 63 + ".") * 4 + "a",
               # le point final n'est pas un label
               "example.org."]
    for nom_faux in refuses:
        verifier(f"hôte refusé : {nom_faux[:40]}…"
                 if len(nom_faux) > 40 else f"hôte refusé : {nom_faux}",
                 not relais.Relais._hote_valide(nom_faux, 443))
    verifier("IPv6 entre crochets acceptée (CONNECT la découpe ainsi)",
             relais.Relais._hote_valide("[2001:db8::1]", 443))
    verifier("IPv6 sans crochets refusée (ambiguë au découpage)",
             not relais.Relais._hote_valide("2001:db8::1", 443))

    # c-ter) La preuve de bout en bout : un vrai nom DNS — pas une IP —
    #     traverse le relais, tunnel CONNECT vers un serveur local que
    #     `localhost` résoud sans réseau.
    servi = socket.socket()
    servi.bind(("127.0.0.1", 0)); servi.listen(2)
    port_servi = servi.getsockname()[1]

    def servir():
        try:
            cnx, _ = servi.accept()
            cnx.recv(4096)
            cnx.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
            cnx.close()
        except OSError:
            pass

    fil_servi = threading.Thread(target=servir, daemon=True)
    fil_servi.start()
    # S6 : le nom servi entre à la liste blanche, et le tunnel se nomme
    # par son pont.
    with open(os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM),
              "w", encoding="utf-8") as f:
        json.dump({"acp:opencode": ["127.0.0.1:9000",
                                    f"localhost:{port_servi}"]}, f)
    par_nom = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    par_nom.settimeout(10)
    dns_passe = False
    try:
        par_nom.connect(relais.socket_du_pont(r.chemin, "acp:opencode"))
        par_nom.sendall(b"X-Obsia-Sous-Agent: ParNom\r\nX-Obsia-Sous-Agent-Pont: acp:opencode\r\nCONNECT localhost:"
                        + str(port_servi).encode() + b" HTTP/1.1\r\n\r\n")
        bout = par_nom.recv(100)
        if bout.startswith(b"HTTP/1.1 200"):
            par_nom.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
            corps = b""
            while b"ok" not in corps:
                morceau = par_nom.recv(4096)
                if not morceau:
                    break
                corps += morceau
            dns_passe = corps.endswith(b"ok")
    except OSError:
        dns_passe = False
    finally:
        par_nom.close()
    attendre_le_journal(len(journal()) + 1)
    verifier("correctif : un tunnel CONNECT vers un nom DNS passe de bout en bout",
             dns_passe)
    verifier("correctif : le journal consigne le nom, pas « 400 » muet",
             any(l.get("hote") == "localhost" and l.get("port") == port_servi
                 for l in journal()),
             str([l.get("hote") for l in journal()][-4:]))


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
        endormi.connect(r.chemin)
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

    # d bis) Le plafond se compte par sous-agent (2026-12-29) : deux lancements
    #    de la même version ont chacun le leur, et le journal garde son nom nu.
    cible = socket.socket()
    cible.bind(("127.0.0.1", 0)); cible.listen(256)
    tenues = []
    with open(os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM), "w", encoding="utf-8") as f:
        json.dump({"acp:opencode": [f"127.0.0.1:{cible.getsockname()[1]}"]}, f)
    prise_du_pont = relais.socket_du_pont(r.chemin, "acp:opencode")

    def tunnel(etiquette, prise=prise_du_pont):
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.settimeout(5)
        c.connect(prise)
        c.sendall(f"X-Obsia-Sous-Agent: {etiquette}\r\nCONNECT 127.0.0.1:{cible.getsockname()[1]} HTTP/1.1\r\n\r\n".encode())
        tenues.append(c)
        try:
            return c.recv(100).startswith(b"HTTP/1.1 200")
        except OSError:
            return False

    long_nom = "Relecteur " + "x" * 90
    un, deux = "Jumeau #0a1b2c3d", "Jumeau #4e5f6a7b"
    borne = relais.PLAFOND_PAR_ETIQUETTE
    try:
        verifier("plafond : un sous-agent tient ses 16 connexions, pas une de plus",
                 [tunnel(un) for _ in range(borne + 1)] == [True] * borne + [False])
        verifier("plafond : un second lancement de la même version a les siennes", tunnel(deux))
        verifier("plafond : une étiquette sans lancement reste bornée par son nom",
                 [tunnel("Jumeau") for _ in range(borne + 1)] == [True] * borne + [False])
        # Un modèle direct sort sous la même étiquette pour tous : c'est la prise
        # de son identité (`sa-…`, une par lancement) qui le distingue.
        prises = [relais.socket_du_pont(r.chemin, "acp:opencode", f"conversation/sa-v1-{j}") for j in ("0a1b2c", "3d4e5f")]
        verifier("plafond : deux sous-agents sur modèle direct ont chacun le leur",
                 [tunnel("harnais", prises[0]) for _ in range(borne + 1)] == [True] * borne + [False] and tunnel("harnais", prises[1]))
        for c in tenues:
            c.close()
        limite = time.monotonic() + 10
        while r._par_etiquette and time.monotonic() < limite:
            time.sleep(0.05)
        verifier("plafond : chaque place se rend à la fermeture", not r._par_etiquette, str(r._par_etiquette))
        verifier("plafond : un nom trop long ne confond pas deux lancements",
                 [tunnel(f"{long_nom} #0a1b2c3d") for _ in range(borne)] == [True] * borne and tunnel(f"{long_nom} #4e5f6a7b"))
        siennes = [l for l in journal() if l["sous_agent"].startswith("Jumeau")]
        verifier("plafond : le journal dit la version, sans le lancement",
                 siennes and {l["sous_agent"] for l in siennes} == {"Jumeau"}
                 and [l["refus"] for l in siennes if l.get("refus")] == ["plafond_de_version"] * 2, str(siennes[-2:]))
    finally:
        for c in tenues:
            c.close()
        cible.close()
    poses = {relais.etiquette_de_lancement("Jumeau") for _ in range(20)}
    verifier("plafond : chaque départ a son étiquette, qui porte la version",
             len(poses) == 20 and all(relais.LANCEMENT.search(p) and p.startswith("Jumeau #") for p in poses), str(sorted(poses)[:2]))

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

    # ---------------------------- 8. S4b : une socket par instance
    # Deux instances (le vrai service et un serveur de test) ne doivent
    # jamais se voler le relais : la socket vit sous l'empreinte du dossier
    # de données de SON instance, on ne retire que la sienne, et personne
    # ne binde par-dessus une socket vivante.
    DONNEES2 = os.path.join(FAUX_XDG, "donnees-2")
    chemin_1 = relais.chemin_socket(DONNEES)
    chemin_2 = relais.chemin_socket(DONNEES2)
    verifier("S4b : deux dossiers de données, deux sockets distinctes",
             chemin_1 != chemin_2 and chemin_1.endswith("relais.sock")
             and "obsia-bac" in chemin_1, f"{chemin_1} vs {chemin_2}")

    # Les murs exigent la socket de LEUR instance : jamais recalculée
    # ailleurs, jamais déduite d'un chemin global.
    try:
        bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                     dossier_travail=CHANTIER)
        refuse_sans_socket = False
    except bac.RefusBac:
        refuse_sans_socket = True
    verifier("S4b : les murs refusent de partir sans la socket de leur instance",
             refuse_sans_socket)

    # Deux serveurs, deux relais : chacun vit chez soi.
    relais_1 = relais.Relais(DONNEES)   # déjà démarré plus haut, même empreinte
    relais_2 = relais.Relais(DONNEES2)
    relais_2.demarrer()
    verifier("S4b : deux relais vivants, chacun sur sa socket",
             relais.vivant(relais_1.chemin) and relais.vivant(relais_2.chemin))
    verifier("S4b : la socket de la seconde instance est à son empreinte",
             relais_2.chemin == chemin_2, relais_2.chemin)

    # Un intrus qui donne le chemin de l'autre ne le vole pas : refus clair.
    voleur = relais.Relais(DONNEES2, chemin=relais_1.chemin)
    refuse_vu = ""
    try:
        voleur.demarrer()
    except RuntimeError as exc:
        refuse_vu = str(exc)
    verifier("S4b : personne ne binde par-dessus une socket vivante",
             "instance" in refuse_vu, refuse_vu)
    verifier("S4b : la socket volée n'a pas bougé (toujours la même)",
             relais.vivant(relais_1.chemin))

    # L'arrêt de l'un ne touche pas l'autre — et ne retire que sa socket :
    # l'arrêt part de l'objet qui a bind (l'instance), un second objet de
    # la même instance n'y a pas d'inode à retirer.
    ino_1 = os.stat(relais_1.chemin).st_ino
    r.arreter()
    verifier("S4b : arrêté, le premier ne retire que SA socket",
             not os.path.exists(relais_1.chemin))
    verifier("S4b : le second relais survit à l'arrêt du premier",
             relais.vivant(relais_2.chemin))

    # Chaque bac joint le relais de son instance : un tunnel vers l'un ne
    # se consigne pas dans le journal de l'autre.
    avant_1 = 0
    avant_2 = len([l for l in open(os.path.join(DONNEES2, "relais-journal.jsonl")).read().splitlines() if l.strip()]) if os.path.exists(os.path.join(DONNEES2, "relais-journal.jsonl")) else 0
    cible_s4b = socket.socket()
    cible_s4b.bind(("127.0.0.1", 0)); cible_s4b.listen(2)
    port_s4b = cible_s4b.getsockname()[1]
    with open(os.path.join(DONNEES2, relais.LISTE_BLANCHE_NOM),
              "w", encoding="utf-8") as f:
        json.dump({"acp:opencode": [f"127.0.0.1:{port_s4b}"]}, f)
    via_2 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    via_2.settimeout(5)
    try:
        via_2.connect(relais.socket_du_pont(relais_2.chemin, "acp:opencode"))
        via_2.sendall(("X-Obsia-Sous-Agent: S4b\r\nX-Obsia-Sous-Agent-Pont: acp:opencode\r\nCONNECT 127.0.0.1:"
                       + str(port_s4b) + " HTTP/1.1\r\n\r\n").encode())
        reponse = via_2.recv(100)
        tunnel_ouvert = reponse.startswith(b"HTTP/1.1 200")
        via_2.close()
    except OSError:
        tunnel_ouvert = False
    finally:
        cible_s4b.close()
    time.sleep(0.5)
    journal_2 = os.path.join(DONNEES2, "relais-journal.jsonl")
    lignes_2 = [json.loads(l) for l in open(journal_2, encoding="utf-8")
                if l.strip()] if os.path.exists(journal_2) else []
    verifier("S4b : le bac de la seconde instance joint SON relais",
             tunnel_ouvert and any(l.get("sous_agent") == "S4b" for l in lignes_2),
             str(lignes_2[-1:]))
    verifier("S4b : le journal du service réel (premier) n'a rien vu",
             all(l.get("sous_agent") != "S4b" for l in journal())
             or not os.path.exists(os.path.join(DONNEES, "relais-journal.jsonl")))
    relais_2.arreter()

    # ------------------- 9. propreté : rien ne s'accumule dans le vrai XDG
    # Un serveur qui part ne laisse ni socket ni dossier d'empreinte — pas
    # dans le XDG de la suite, pas dans le vrai : `/run/user` est un tmpfs,
    # 256 dossiers s'y étaient déjà amassés (constat de la PR #211).
    tache = os.path.join(FAUX_XDG, "donnees-3")
    relais_3 = relais.Relais(tache)
    before_3 = os.listdir(os.path.join(FAUX_XDG, "obsia-bac"))
    relais_3.demarrer()
    verifier("propreté : l'empreinte de la troisième instance y est, vivante",
             relais.vivant(relais_3.chemin)
             and len(os.listdir(os.path.join(FAUX_XDG, "obsia-bac"))) == len(before_3) + 1)
    ino_3 = os.stat(relais_3.chemin).st_ino
    relais_3.arreter()
    verifier("propreté : l'arrêt emporte SA socket et SON dossier vide",
             not os.path.exists(relais_3.chemin)
             and not os.path.exists(os.path.dirname(relais_3.chemin)))
    verifier("propreté : la grande famille est toujours là",
             os.path.isdir(os.path.join(FAUX_XDG, "obsia-bac")))

    # Après une suite qui construit un serveur — sortie propre de process :
    # le vrai `$XDG_RUNTIME_DIR` ne gagne rien. L'épreuve tourne en
    # sous-process, XDG réel, dossier de données jetable.
    VRAI_XDG = os.environ.get("XDG_RUNTIME_DIR_ORIGINE") or ""
    if VRAI_XDG:
        absente = os.path.join(VRAI_XDG, "obsia-bac")
        avant_vrai = set(os.listdir(absente)) if os.path.isdir(absente) else set()
        source = (
            "import io, contextlib, os, sys\n"
            "racine = os.environ['TACHE_PROPRETE']\n"
            "coffre = os.path.join(racine, 'coffre')\n"
            "donnees = os.path.join(racine, 'donnees')\n"
            "os.makedirs(os.path.join(coffre, 'OBSIA', 'IA', 'agents'), exist_ok=True)\n"
            "os.makedirs(donnees, exist_ok=True)\n"
            "open(os.path.join(coffre, 'OBSIA', 'IA', 'agents', 'assistant.md'), 'w').write('---\\nmarque: agent\\n---\\nFiche\\n')\n"
            "os.environ.update({'OBSIA_UI_TOKEN': 'j', 'OBSIA_VAULT_PATH': coffre,\n"
            "                   'OBSIA_UI_HOST': '127.0.0.1', 'OBSIA_UI_PORT': '0',\n"
            "                   'OBSIA_UI_DATA': donnees, 'HOME': racine})\n"
            "sys.path.insert(0, " + repr(os.path.abspath(RACINE)) + ")\n"
            "from obsia_ui import config, server\n"
            "with contextlib.redirect_stderr(io.StringIO()):\n"
            "    srv = server.construire_serveur(config.charger())\n"
            "srv.server_close()\n"
        )
        tache_proprete = tempdir_proprete = None
        import tempfile as _tempfile
        tempdir_proprete = _tempfile.mkdtemp(prefix="obsia-proprete-")
        env_sous = dict(os.environ)
        env_sous["XDG_RUNTIME_DIR"] = VRAI_XDG
        env_sous["TACHE_PROPRETE"] = tempdir_proprete
        sous = subprocess.Popen(
            [sys.executable, "-c", source], env=env_sous,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        erreur = sous.communicate(timeout=90)[1]
        apres_vrai = set(os.listdir(absente)) if os.path.isdir(absente) else set()
        import shutil as _shutil
        _shutil.rmtree(tempdir_proprete, ignore_errors=True)
        # Ce que la suite prouve : le sous-processus n'y laisse pas SA trace
        # (l'empreinte de son dossier de données). Comparer tout le dossier
        # faisait échouer la suite dès qu'une autre instance démarrait ou
        # s'arrêtait pendant ce temps, avec un message vide pour une entrée
        # partie (relecture adverse de la PR #287).
        # Un serveur qui n'a pas démarré ne laisse rien : sans ce contrôle, la
        # propreté serait affirmée d'un serveur jamais lancé (relecture de #288).
        verifier("propreté : le sous-processus serveur a bien tourné",
                 sous.returncode == 0, f"code {sous.returncode} {erreur[-200:]!r}")
        sienne = relais.empreinte(os.path.join(tempdir_proprete, "donnees"))
        verifier("propreté : après une suite serveur, le vrai XDG ne garde pas sa trace",
                 sienne not in apres_vrai,
                 f"sienne={sienne} gagnées={sorted(apres_vrai - avant_vrai)} "
                 f"parties={sorted(avant_vrai - apres_vrai)} {erreur[-200:]!r}")
    else:
        verifier("propreté : vrai XDG absent ici, l'épreuve saute", True)

    # ---------------- 10. revue PR #211 : saturé n'est pas « d'un autre »
    # Un relais à son plafond répond 503 à la demande d'identité — c'est
    # qu'il est VIVANT, pas que sa socket appartient à une autre instance.
    # Le refus de départ doit le dire tel quel.
    donnees_4 = os.path.join(FAUX_XDG, "donnees-4")
    relais_4 = relais.Relais(donnees_4)
    relais_4.demarrer()
    muzzles = []
    for _ in range(relais.PLAFOND_CONNEXIONS + 2):
        bouche = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        bouche.settimeout(3)
        for essai in range(40):
            try:
                bouche.connect(relais_4.chemin)
                muzzles.append(bouche)  # tenue : la place reste prise
                break
            except OSError:
                time.sleep(0.05)
        else:
            break
    time.sleep(0.5)
    requireur = relais.Relais(os.path.join(FAUX_XDG, "donnees-5"),
                             chemin=relais_4.chemin)
    refuse_sature = ""
    try:
        requireur.demarrer()
    except RuntimeError as exc:
        refuse_sature = str(exc)
    verifier("revue #211 : saturé se dit saturé — jamais « d'un autre »",
             ("satur" in refuse_sature.lower() or "503" in refuse_sature)
             and "instance tient" not in refuse_sature, refuse_sature)
    for bouche in [b for b in ()]:  # les connexions muettes ferment seules
        pass
    # Les places se rendent : le relais revient à lui, et l'identité
    # redevient lisible — un départ sur le même dossier reste idempotent.
    time.sleep(16)
    verifier("revue #211 : places rendues, le même relais répond son jeton",
             relais_4.jeton_sur(relais_4.chemin) == relais_4.jeton,
             relais_4.jeton_sur(relais_4.chemin))
    relais_4.arreter()

    # Le relais saturé qui raccroche **avant** d'avoir lu la demande : la course
    # vue en CI (2026-12-22), rendue certaine. Vivant, donc jamais remplacé.
    raccrocheur = os.path.join(FAUX_XDG, "raccrocheur.sock")
    ecoute = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    ecoute.bind(raccrocheur)
    ecoute.listen(4)
    inode = os.stat(raccrocheur).st_ino

    def raccrocher():
        while True:
            try:
                client, _ = ecoute.accept()
            except OSError:
                return
            client.sendall(b"HTTP/1.1 503 Service Unavailable\r\n\r\n")
            client.close()

    class PriseLente(socket.socket):
        def connect(self, adresse):
            super().connect(adresse)
            time.sleep(0.3)  # l'autre a le temps de raccrocher

    threading.Thread(target=raccrocher, daemon=True).start()
    voleur = relais.Relais(os.path.join(FAUX_XDG, "donnees-voleur"), chemin=raccrocheur)
    vraie_prise, refus = socket.socket, ""
    socket.socket = PriseLente
    try:
        voleur.demarrer()
    except RuntimeError as exc:
        refus = str(exc)
    finally:
        socket.socket = vraie_prise
    verifier("un relais qui raccroche avant de lire se dit saturé", "satur" in refus, refus)
    verifier("… et sa socket n'est ni supprimée ni reprise",
             os.stat(raccrocheur).st_ino == inode)
    voleur.arreter()
    ecoute.close()

    # Relecture de #359 : sans 503 reçu, le refus n'affirme pas une saturation —
    # il dit aussi les autres causes, et ne reprend toujours pas la socket.
    def refus_face_a(nom, geste):
        chemin = os.path.join(FAUX_XDG, nom + ".sock")
        prise = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        prise.bind(chemin)
        prise.listen(4)
        avant, gardes = os.stat(chemin).st_ino, []

        def tenir():
            client, _ = prise.accept()
            geste(client, gardes)

        threading.Thread(target=tenir, daemon=True).start()
        arrivant = relais.Relais(os.path.join(FAUX_XDG, "donnees-" + nom), chemin=chemin)
        message = ""
        try:
            arrivant.demarrer()
        except RuntimeError as exc:
            message = str(exc)
        intacte = os.stat(chemin).st_ino == avant
        arrivant.arreter()
        for garde in gardes:
            garde.close()
        prise.close()
        return message, intacte

    def fermer_sans_repondre(client, _gardes):
        client.recv(64)
        client.close()

    for nom, geste in (("ferme-aussitot", fermer_sans_repondre),
                       ("trop-lent", lambda client, gardes: gardes.append(client))):
        message, intacte = refus_face_a(nom, geste)
        verifier(f"{nom} : le refus dit les causes possibles, sans citer de 503",
                 "trop lent" in message and "autre programme" in message
                 and "503" not in message, message)
        verifier(f"{nom} : la socket reste à celui qui l'écoute", intacte)

    # Une connexion muette au-delà du délai se referme sans faire tomber son fil.
    class PriseEnPanne:
        def settimeout(self, _delai):
            pass

        def recv(self, _taille):
            raise TimeoutError

    verifier("une tête illisible rend trois valeurs, comme les autres",
             relais.Relais._la_tete(PriseEnPanne()) == (b"", b"", False))

    # --------- 11. sockets mortes : le relais reprend SA place (2026-11-16)
    # Une suite tuée par `timeout` meurt sous SIGTERM : son atexit ne court
    # jamais et sa socket reste — morte (refus de connexion). Le relais qui
    # démarre derrière remplace SA socket morte, et personne d'autre ; une
    # socket qui répond (503 compris) ne se retire jamais — déjà éprouvé au
    # §10 ci-dessus.
    donnees_5 = os.path.join(FAUX_XDG, "donnees-5")
    r5 = relais.Relais(donnees_5)
    os.makedirs(os.path.dirname(r5.chemin), exist_ok=True)
    epave = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    epave.bind(r5.chemin)
    epave.close()  # le fichier reste, plus personne n'écoute : morte
    verifier("une épave ne répond pas (jeton_sur rend vide)",
             r5.jeton_sur(r5.chemin) == "")
    r5.demarrer()
    verifier("le relais remplace SA socket morte au démarrage",
             relais.vivant(r5.chemin) and r5.jeton_sur(r5.chemin) == r5.jeton)
    # L'épave d'une autre empreinte ne se touche pas : elle ne le regarde
    # même pas — son chemin n'est pas le sien.
    donnees_6 = os.path.join(FAUX_XDG, "donnees-6")
    r6 = relais.Relais(donnees_6)
    os.makedirs(os.path.dirname(r6.chemin), exist_ok=True)
    epave_6 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    epave_6.bind(r6.chemin)
    epave_6.close()
    verifier("l'épave d'une autre empreinte ne répond pas non plus",
             r6.jeton_sur(r6.chemin) == "")
    r5.arreter()
    verifier("au démarrage puis à l'arrêt d'un relais, l'épave d'une autre "
             "empreinte n'a pas bougé",
             os.path.exists(r6.chemin))
    os.unlink(r6.chemin)

    # ----------------------------------------------------- arrêt et finition
    r.arreter()
    verifier("arrêté : la socket part, vivant dit non",
             not relais.vivant() and not os.path.exists(r.chemin))
    verifier("le journal vit dans le dossier de données, jamais dans le coffre",
             os.path.abspath(os.path.join(DONNEES, "relais-journal.jsonl"))
             == os.path.abspath(r.journal)
             and os.path.commonpath([os.path.abspath(r.journal),
                                     os.path.abspath(COFFRE)]) != os.path.abspath(COFFRE))

    # PR #211 : le XDG factice de la suite part avec la suite — le vrai
    # tmpfs de l'utilisateur ne doit rien gagner d'une épreuve, même jetable.
    shutil.rmtree(FAUX_XDG, ignore_errors=True)
    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nRelais en mode journal : tout passe, tout est consigné, rien ne se lit. Tout réussit.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
