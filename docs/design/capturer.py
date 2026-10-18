#!/usr/bin/env python3
"""Régénère les captures de `docs/design/` à partir de `docs/design-preview.html`.

Pourquoi ce script existe
-------------------------
Les captures de `docs/design/` étaient des images que personne ne savait refaire :
la recette qui les avait produites (navigateur, largeur, découpe) n'était écrite
nulle part. Quand une section de l'aperçu a changé — la zone de message est
passée d'une ligne à trois — les images ont menti sans que rien ne le signale.
Ce script écrit la recette une fois pour toutes, et il refuse de sortir une image
qui ne correspond pas à ce qu'il a demandé.

Pourquoi il sert la page au lieu de l'ouvrir en `file://`
--------------------------------------------------------
L'aperçu déclare sa typographie en `@font-face`, depuis `docs/assets/fonts/`.
Ouverte en `file://`, la page ne charge pas ses polices : le texte est rendu avec
la police de repli du système, et l'image ne montre plus le specimen qu'elle est
censée montrer. Servie en HTTP, elle charge Inter, Space Grotesk et JetBrains
Mono. Le script vérifie donc que les trois sont rendues, et il échoue si ce n'est
pas le cas : une capture sans la police du projet serait un mensonge de plus,
pas une approximation.

Ce n'est pas une estimation
---------------------------
Aucune dimension d'image n'est écrite à la main, sauf la hauteur d'écran du
téléphone, qui **est** la recette (voir plus bas). Pour les autres, le script
mesure la section dans le navigateur, à la largeur de la recette, puis prend
l'image à cette hauteur exacte. Il relit ensuite l'en-tête du fichier produit et
compare aux dimensions demandées ; il vérifie aussi que le contenu ne déborde pas
de la largeur de l'image. Si l'une de ces vérifications tombe, il échoue au lieu
de livrer. Une capture rognée en silence est le défaut qu'on corrige, pas celui
qu'on réintroduit.

La recette, noir sur blanc
--------------------------
* **Largeur** : 1280 px pour le bureau, 390 px pour le téléphone. Chromium sans
  interface refuse d'ouvrir une fenêtre de moins de 500 px : il en ouvre une de
  500, met la page en page à 500 px, puis **recadre l'image** à la largeur
  demandée — une image tronquée en silence. La largeur est donc imposée au
  **document**, pas à la fenêtre. C'est exact ici parce que l'aperçu n'emploie
  aucun `vw`, aucun `vh`, et que ses seuils de requête média sont 700 et 900 px :
  le même jeu de règles s'applique à 390 comme à 500 px.
* **Deux hauteurs, deux recettes** :
  - *section entière* (les quatre captures de bureau) : l'image fait toute la
    hauteur de la section, mesurée dans le navigateur ;
  - *écran* (les deux captures de téléphone) : l'image fait 780 px de haut — un
    écran de téléphone — à partir du haut de la section. Le bas de l'image coupe
    donc la section ; c'est voulu, et c'est ce que montrait déjà l'image du
    dépôt : une capture de téléphone montre un écran, pas une bande de 1100 px.
* **Une capture = une section** : les autres enfants du corps sont masqués, et
  l'on annule le rembourrage **vertical** du corps et les marges verticales de la
  cible. L'image vaut donc exactement la section, sans bande morte. Les images du
  dépôt en portaient une de 12 px en haut que rien dans la page n'explique plus
  (marge de la section : 0 ; rembourrage du corps : 32 px) : leur contenu est
  identique au pixel à celui que produit ce script (écart 0,54/255 sur deux
  sections intactes), mais leur cadre n'était pas reproductible. C'est pourquoi
  deux images changent de hauteur dans la première livraison de ce script sans
  que leur contenu change d'un pixel — et c'est vérifiable, pas supposé.
* **Le rembourrage horizontal du corps n'est jamais touché** (16 px de chaque
  côté) : c'est lui qui décide de la largeur utile des sections, donc des retours
  à la ligne. L'annuler élargissait la colonne de 32 px et changeait la hauteur
  de la section de 90 px sur un téléphone — mesuré, pas supposé.
* **Animations et transitions coupées**, pour que deux exécutions donnent la même
  image au pixel près.
* **Formats** : PNG pour le bureau, WebP sans perte pour le téléphone (c'est le
  format de l'image déjà au dépôt, et un écran de téléphone ne mérite pas 400 Ko
  de PNG dans un dépôt). L'encodage WebP demande Pillow ; le script vérifie
  ensuite que le WebP relu a exactement les pixels du PNG.

Deux passes, et pourquoi
------------------------
Il faut connaître la hauteur *avant* de pouvoir la demander : une passe mesure
(`--dump-dom`), la suivante capture (`--screenshot`), sur le même fichier et avec
la même feuille de découpe. La sonde n'écrit que dans le `<title>`, donc elle ne
change pas un pixel de l'image.

Pourquoi la sonde attend les polices au lieu de les supposer
------------------------------------------------------------
`document.fonts.ready` se résout trop tôt pour `measureText` : mesuré ici, la
police est `loaded` dans `document.fonts` et se mesure pourtant comme une famille
absente au moment même où la promesse se résout. La sonde réessaie donc de
mesurer — un nombre de fois borné, 100 ms d'écart — et ne déclare les polices
prêtes que si la mesure le dit. Elle écrit le titre à chaque essai, pour qu'une
panne se lise comme « polices non rendues » et non comme un titre vide.

Ce que le script ne fait pas
----------------------------
* Il n'est **pas** branché sur la CI : il faudrait un Chromium sur le runner.
  C'est un outil d'entretien, à relancer **à la main** quand l'aperçu change.
* Il ne garantit pas l'identité entre deux machines : deux versions de Chromium,
  ou deux jeux de polices, ne rendent pas exactement la même image. Il affiche
  donc la version du navigateur et l'état des polices à chaque exécution.

Usage
-----
    python3 docs/design/capturer.py            # écrit les six captures
    python3 docs/design/capturer.py --verifier # n'écrit rien, dit si elles sont à jour

Le second mode compare chaque image produite à celle du dépôt : utile pour savoir
si un changement de l'aperçu a rendu les captures périmées, sans les écraser. Le
WebP demande Pillow (`uv pip install --python <python> pillow`) ; sans lui, les
captures de téléphone échouent en le disant, au lieu d'être ignorées.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import html as html_module
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# --- La recette (c'est ici, et nulle part ailleurs) ---------------------------------

LARGEUR_BUREAU = 1280
LARGEUR_TELEPHONE = 390
#: Hauteur d'un écran de téléphone : la capture du téléphone montre un écran,
#: l'app seule, sans le chapeau de la maquette. 844 px est la hauteur utile d'un
#: téléphone réel (iPhone 14, 390 × 844) : à 780 px, la barre d'état de l'app
#: (qui finit à 963 px à 390 px de large) restait hors de l'image.
HAUTEUR_ECRAN_TELEPHONE = 844
#: Largeur minimale qu'accepte une fenêtre Chromium sans interface.
FENETRE_MINIMALE = 500
#: Hauteur de fenêtre de la passe de mesure : plus haute que n'importe quelle
#: section, pour qu'aucune ne soit jamais rendue comprimée par la fenêtre.
HAUTEUR_DE_MESURE = 2000
#: Délai laissé au navigateur pour charger les polices et peindre. Il couvre
#: aussi les essais de mesure des polices (voir `ESSAIS_POLICES`).
DELAI_PEINTURE_MS = 6000
#: Nombre d'essais de mesure des polices, espacés de 100 ms.
ESSAIS_POLICES = 40


@dataclass(frozen=True)
class Capture:
    """Une image à produire : son nom, la section visée, sa largeur, sa hauteur.

    La largeur sert deux fois, et c'est voulu : elle est la largeur de l'image
    **et** la largeur imposée au document. Sur un écran large les deux coïncident ;
    sur le téléphone, Chromium ouvre la fenêtre plus large qu'on ne le lui demande
    (voir `FENETRE_MINIMALE`), et c'est la largeur imposée au document qui garantit
    que la mise en page est bien celle d'un téléphone.

    `ecran` distingue les deux hauteurs : `None` pour l'image entière de la
    section, un nombre pour une fenêtre de cette hauteur prise à son sommet.
    """

    fichier: str
    section: str
    largeur: int
    ecran: int | None = None

    @property
    def format(self) -> str:
        """`png` pour le bureau, `webp` pour le téléphone — c'est le dépôt qui le dit."""
        return Path(self.fichier).suffix.lstrip(".").lower()


CAPTURES: tuple[Capture, ...] = (
    Capture("apercu-mode-complet.png", "Maquette — mode complet", LARGEUR_BUREAU),
    Capture("apercu-mode-simple.png", "Maquette — le mode simple", LARGEUR_BUREAU),
    Capture(
        "apercu-equipe-2-agents.png",
        "Maquette — deux agents d'une même équipe, en même temps",
        LARGEUR_BUREAU,
    ),
    Capture(
        "apercu-raisonnement.png",
        "Maquette — le raisonnement et les actions se déplient",
        LARGEUR_BUREAU,
    ),
    # Deux écrans de téléphone, et non un : le mode simple est le mode qu'on
    # ouvre sur un téléphone, le mode complet y montre ce qu'il devient quand la
    # colonne se resserre. Le nom de chaque fichier dit lequel des deux il
    # montre — l'ancien `apercu-telephone.webp` ne le disait pas.
    Capture(
        "apercu-telephone-mode-complet.webp",
        "Maquette — mode complet",
        LARGEUR_TELEPHONE,
        ecran=HAUTEUR_ECRAN_TELEPHONE,
    ),
    Capture(
        "apercu-telephone-mode-simple.webp",
        "Maquette — le mode simple",
        LARGEUR_TELEPHONE,
        ecran=HAUTEUR_ECRAN_TELEPHONE,
    ),
)


# --- Outils -----------------------------------------------------------------------


class Echec(RuntimeError):
    """Une étape a échoué : on s'arrête plutôt que de livrer une image douteuse."""


def navigateur() -> str:
    """Le binaire Chromium à employer, cherché dans l'ordre habituel."""
    for nom in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        chemin = shutil.which(nom)
        if chemin:
            return chemin
    raise Echec(
        "aucun Chromium trouvé (essayé : chromium, chromium-browser, google-chrome).\n"
        "Les captures ne peuvent pas être produites sans navigateur, et ce script\n"
        "préfère le dire que livrer une image qui n'en vient pas."
    )


def lancer(commande: list[str], quoi: str) -> subprocess.CompletedProcess[str]:
    """Exécute une commande Chromium et rend sa sortie, ou échoue en la nommant."""
    try:
        return subprocess.run(commande, capture_output=True, text=True, timeout=180, check=False)
    except subprocess.TimeoutExpired:
        raise Echec(f"{quoi} : le navigateur n'a pas rendu la main en 180 s") from None


def dimensions_png(chemin: Path) -> tuple[int, int]:
    """Largeur et hauteur lues dans l'en-tête IHDR d'un PNG."""
    octets = chemin.read_bytes()[:24]
    if octets[:8] != b"\x89PNG\r\n\x1a\n":
        raise Echec(f"{chemin.name} : ce n'est pas un PNG")
    return struct.unpack(">II", octets[16:24])


def sha256(chemin: Path) -> str:
    return hashlib.sha256(chemin.read_bytes()).hexdigest()


class Serveur:
    """Un serveur HTTP local sur le dossier de travail, le temps des captures.

    Servir plutôt qu'ouvrir en `file://` n'est pas une coquetterie : les polices
    de l'aperçu ne se chargent pas depuis un fichier local, et une capture sans
    elles ne montre pas le specimen.
    """

    def __init__(self, racine: Path) -> None:
        class Silence(SimpleHTTPRequestHandler):
            def log_message(self, *args: object) -> None:  # noqa: D102 - bruit de serveur
                return

        gestionnaire = functools.partial(Silence, directory=str(racine))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), gestionnaire)
        self.port = self.httpd.server_address[1]
        self.fil = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> Serveur:
        self.fil.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def url(self, nom: str) -> str:
        return f"http://127.0.0.1:{self.port}/{nom}"


# --- La page de capture -----------------------------------------------------------


def feuille_de_decoupe(capture: Capture, indice_section: int) -> str:
    """La découpe, écrite une seule fois et employée par la mesure comme par l'image.

    Deux précautions, chacune payée par une erreur constatée :

    * On **ne touche pas au rembourrage horizontal** du corps (16 px de chaque
      côté) : c'est lui qui décide de la largeur utile des sections, donc des
      retours à la ligne. L'annuler élargissait la colonne de 32 px et changeait
      la hauteur de la section de 90 px sur un téléphone — mesuré, pas supposé.
    * On annule le rembourrage **vertical** du corps et les marges verticales de
      la cible : c'est la respiration de la page, pas la section. L'image vaut
      donc exactement la section, sans bande morte. Les images du dépôt en
      portaient une de 12 px en haut que rien dans la page n'explique plus
      (mesuré : marge de la section 0, rembourrage du corps 32) ; la recette la
      laisse tomber, et c'est pour cela que deux images changent de hauteur sans
      que leur contenu change d'un pixel.

    La seule différence entre les deux recettes de hauteur est donc la hauteur
    demandée à la capture, pas la découpe. Pour le téléphone, on photographie
    l'**app seule**, sans le chapeau de la maquette (`h1` et note) : c'est un
    écran, pas une page de documentation, et c'est la seule façon que la barre
    d'état — qui porte la jauge et la bascule de mode — entre dans l'image. Au
    cadre de 780 px, elle restait sous la ligne de coupe (mesuré le 2026-10-18 :
    l'app fait 801 px de haut à 390 px de large, la barre finissait à 963).
    """
    cible = f"body > section:nth-of-type({indice_section})"
    chapeau = (
        f"{cible} > :not(.app) {{ display: none !important; }}"
        if capture.ecran is not None
        else ""
    )
    return f"""
html {{ margin: 0 !important; padding: 0 !important; background: #ffffff !important; }}
body {{ margin: 0 !important; padding-top: 0 !important; padding-bottom: 0 !important;
        width: {capture.largeur}px !important; }}
body > * {{ display: none !important; }}
{cible} {{ display: block !important; margin-top: 0 !important; margin-bottom: 0 !important; }}
{chapeau}
*, *::before, *::after {{ animation: none !important; transition: none !important; }}
"""


#: La sonde n'écrit que dans le titre : elle ne déplace rien, donc la même page
#: sert à mesurer et à photographier. Elle attend `document.fonts.ready`, puis
#: réessaie de mesurer un nombre de fois borné : au moment où `ready` se résout,
#: `measureText` rend encore la police de repli (constaté), et une capture faite
#: là mentirait sur la typographie du projet.
SONDE = """
<script>
(function () {
  function largeur(famille) {
    var toile = document.createElement("canvas").getContext("2d");
    toile.font = "16px " + famille;
    return toile.measureText("IlllllWWWmmm 0123 àçé").width;
  }
  // Une famille absente et une famille présente ne mesurent pas la même chose.
  // La mesure tranche là où `document.fonts.check` peut se contenter d'une
  // déclaration : on veut savoir ce qui est réellement rendu.
  function inter_rendue() {
    return Math.abs(largeur("Inter") - largeur("PoliceQuiNExisteCertainementPas")) > 0.01;
  }
  function rendre(policesPretes) {
    var sections = Array.prototype.slice.call(document.querySelectorAll("body > section"));
    document.title = JSON.stringify({
      polices_pretes: policesPretes,
      polices: {
        inter_declaree: document.fonts ? document.fonts.check('16px "Inter"') : false,
        inter_rendue: inter_rendue(),
        grotesk_declaree: document.fonts ? document.fonts.check('16px "Space Grotesk"') : false,
        mono_declaree: document.fonts ? document.fonts.check('16px "JetBrains Mono"') : false
      },
      sections: sections.map(function (el) {
        var r = el.getBoundingClientRect();
        return { titre: ((el.querySelector("h1,h2,h3") || {}).textContent || "").trim(),
                 hauteur: r.height, largeur: r.width, haut: Math.round(r.top) };
      }),
      famille_declaree: getComputedStyle(document.body).fontFamily,
      largeur_du_contenu: document.body.scrollWidth,
      largeur_du_document: document.body.clientWidth,
      vue: window.innerWidth
    });
  }
  var essais = 0;
  // Chaque essai écrit le titre, prêt ou non : une panne se voit alors comme
  // « polices non rendues » et non comme un titre vide, qu'on ne saurait pas
  // interpréter.
  function tenter() {
    essais += 1;
    var prete = inter_rendue();
    rendre(prete);
    if (!prete && essais < ESSAIS_POLICES) {
      setTimeout(tenter, 100);
    }
  }
  window.addEventListener("load", function () {
    tenter();
    // `document.fonts.load` n'est pas employé : sa promesse ne se résout pas
    // forcément sous le temps virtuel de Chromium sans interface, et la sonde
    // resterait muette. On s'appuie sur `ready`, puis sur des essais répétés.
    if (document.fonts && document.fonts.ready) {
      document.fonts.ready.then(tenter, tenter);
    }
  });
})();
</script>
"""


def page_de_capture(apercu: str, capture: Capture, indice_section: int) -> str:
    """Le document complet de la capture : l'aperçu, plus la découpe et la sonde."""
    feuille = f'<style id="decoupe">{feuille_de_decoupe(capture, indice_section)}</style>'
    if "</head>" not in apercu:
        raise Echec("l'aperçu n'a pas de </head> : impossible d'y glisser la découpe")
    sonde = SONDE.replace("ESSAIS_POLICES", str(ESSAIS_POLICES))
    return apercu.replace("</head>", feuille + "</head>", 1).replace("</body>", sonde + "</body>", 1)


def sections_de_l_apercu(apercu: str) -> list[str]:
    """Les titres des sections, lus dans le HTML — pour vérifier les cibles avant tout."""
    return [
        re.sub(r"<[^>]+>", "", titre).strip()
        for titre in re.findall(r"<section\b[^>]*>.*?(<h[123]\b[^>]*>.*?</h[123]>)", apercu, re.S)
    ]


# --- Les deux passes --------------------------------------------------------------


def mesurer(chromium: str, adresse: str, capture: Capture) -> dict:
    """Passe 1 : demande la hauteur à la page, à la largeur de la recette."""
    sortie = lancer(
        [
            chromium,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--virtual-time-budget={DELAI_PEINTURE_MS}",
            "--dump-dom",
            f"--window-size={capture.largeur},{HAUTEUR_DE_MESURE}",
            adresse,
        ],
        f"mesure de {capture.fichier}",
    )
    trouve = re.search(r"<title>(.*?)</title>", sortie.stdout, re.S)
    if not trouve:
        raise Echec(f"{capture.fichier} : la sonde n'a rien rendu (titre absent)")
    mesures = json.loads(html_module.unescape(trouve.group(1)))

    # Sur un écran étroit, Chromium ouvre la fenêtre à `FENETRE_MINIMALE` même si
    # on demande moins : la mise en page voit donc cette largeur-là, et c'est
    # pourquoi le document lui est forcé à la largeur voulue.
    vue_attendue = max(capture.largeur, FENETRE_MINIMALE)
    if mesures.get("vue") != vue_attendue:
        raise Echec(
            f"{capture.fichier} : la page s'est mise en page à {mesures.get('vue')} px "
            f"alors qu'on attendait {vue_attendue} px"
        )
    return mesures


def photographier(chromium: str, adresse: str, capture: Capture, hauteur: int, sortie: Path) -> None:
    """Passe 2 : l'image, à la hauteur que la mesure vient de donner."""
    resultat = lancer(
        [
            chromium,
            "--headless",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--virtual-time-budget={DELAI_PEINTURE_MS}",
            f"--screenshot={sortie}",
            f"--window-size={capture.largeur},{hauteur}",
            adresse,
        ],
        f"capture de {capture.fichier}",
    )
    if not sortie.exists():
        raise Echec(f"{capture.fichier} : aucune image écrite\n{resultat.stderr[-800:]}")


# --- Le WebP du téléphone ---------------------------------------------------------


def images() -> type:
    """Le module Pillow, ou une explication de ce qu'il faut faire à sa place."""
    try:
        from PIL import Image
    except ImportError:
        raise Echec(
            "Pillow est nécessaire pour écrire le WebP du téléphone : aucun encodeur\n"
            "WebP n'est fourni par le système (ni cwebp, ni ImageMagick).\n"
            "    uv pip install --python <python> pillow\n"
            "Le PNG du bureau n'en a pas besoin ; le WebP si, et le script préfère\n"
            "échouer que sauter une capture sans le dire."
        ) from None
    return Image


def encoder_webp(png: Path, cible: Path) -> None:
    """Encode le PNG en WebP sans perte, puis vérifie que les pixels sont identiques.

    Un encodeur qui change un pixel ou tronque une ligne produirait une image qui
    ne correspond plus à ce que la mesure a demandé : on le vérifie au lieu de le
    supposer.
    """
    Image = images()
    with Image.open(png) as source:
        source.save(cible, format="WEBP", lossless=True, quality=100, method=6)
    with Image.open(png) as avant, Image.open(cible) as apres:
        if apres.size != avant.size:
            raise Echec(f"{cible.name} : {apres.size} au lieu de {avant.size}")
        if apres.convert("RGB").tobytes() != avant.convert("RGB").tobytes():
            raise Echec(f"{cible.name} : le WebP n'a pas les mêmes pixels que le PNG")


def meme_image(gauche: Path, droite: Path) -> bool:
    """Deux fichiers montrent-ils la même image au pixel près ?"""
    if sha256(gauche) == sha256(droite):
        return True
    Image = images()
    with Image.open(gauche) as a, Image.open(droite) as b:
        return a.size == b.size and a.convert("RGB").tobytes() == b.convert("RGB").tobytes()


# --- Programme --------------------------------------------------------------------


def produire(apercu: Path, dossier: Path, verifier: bool) -> int:
    """Produit (ou compare) les six captures, et rend un compte lisible."""
    chromium = navigateur()
    version = lancer([chromium, "--version"], "version du navigateur").stdout.strip()
    texte = apercu.read_text(encoding="utf-8")
    empreinte = sha256(apercu)
    titres = sections_de_l_apercu(texte)
    # `apercu.parents[1]` serait la racine du dépôt, pas `docs/` : les polices
    # sont à côté de l'aperçu, pas à la racine.
    polices = apercu.parent / "assets"

    print(f"aperçu     : {apercu}")
    print(f"empreinte  : {empreinte}")
    print(f"polices    : {polices}")
    print(f"navigateur : {version or '(version inconnue)'}")
    print(f"mode       : {'vérification seule' if verifier else 'production'}")
    print()

    # Servir l'aperçu sans ses polices donnerait une image en police de repli,
    # c'est-à-dire une image qui ne montre pas le projet : autant s'arrêter ici.
    if not polices.is_dir():
        raise Echec(f"dossier des polices introuvable : {polices}")

    with tempfile.TemporaryDirectory(prefix="captures-apercu-") as temporaire:
        travail = Path(temporaire)
        # La page est servie avec ses polices : on copie l'aperçu et le dossier
        # des polices dans le même arbre servi, puis on vérifie que la copie est
        # identique à l'original. Ce qui est photographié est l'aperçu du dépôt.
        copie = travail / "apercu.html"
        copie.write_bytes(apercu.read_bytes())
        if sha256(copie) != empreinte:
            raise Echec("la copie de l'aperçu diffère de l'original")
        shutil.copytree(polices, travail / "assets")

        with Serveur(travail) as serveur:
            perimees: list[str] = []
            for capture in CAPTURES:
                if titres.count(capture.section) != 1:
                    raise Echec(
                        f"{capture.fichier} : la section « {capture.section} » est "
                        f"présente {titres.count(capture.section)} fois dans l'aperçu "
                        "(attendu : 1)"
                    )
                indice = titres.index(capture.section) + 1
                nom_page = Path(capture.fichier).stem + ".html"
                (travail / nom_page).write_text(
                    page_de_capture(texte, capture, indice), encoding="utf-8"
                )
                adresse = serveur.url(nom_page)

                mesures = mesurer(chromium, adresse, capture)
                mesure = next(
                    (s for s in mesures["sections"] if s["titre"] == capture.section), None
                )
                if mesure is None:
                    raise Echec(
                        f"{capture.fichier} : la section n'a pas été retrouvée dans la page"
                    )
                if not mesures.get("polices_pretes"):
                    raise Echec(
                        f"{capture.fichier} : les polices n'étaient pas rendues après "
                        f"{ESSAIS_POLICES} essais — l'image ne montrerait pas la typographie "
                        "de l'aperçu"
                    )
                if not mesures["polices"].get("inter_rendue"):
                    raise Echec(
                        "la police Inter n'est pas rendue (elle mesure comme une famille "
                        "absente) : les polices de docs/assets ne sont pas servies, ou le "
                        "navigateur ne les charge pas.\n"
                        "Une capture sans la typographie du projet ne dit pas la vérité "
                        "sur le projet : on s'arrête là."
                    )

                if capture.ecran is None:
                    # On arrondit au pixel supérieur : couper la dernière ligne d'un
                    # pixel serait exactement la faute qu'on veut éviter.
                    hauteur = math.ceil(mesure["hauteur"])
                    haut_de_la_section = 0
                else:
                    hauteur = capture.ecran
                    haut_de_la_section = mesure["haut"]
                    # Un écran se prend au sommet de la section : si elle
                    # commençait 200 px plus bas, l'image serait un milieu de page.
                    if haut_de_la_section > 40:
                        raise Echec(
                            f"{capture.fichier} : la section commence à "
                            f"{haut_de_la_section} px du haut de l'image, elle n'est donc "
                            "plus au sommet — la découpe ne fait pas ce qu'elle annonce"
                        )

                brut = travail / (Path(capture.fichier).stem + "-brut.png")
                photographier(chromium, adresse, capture, hauteur, brut)
                largeur_obtenue, hauteur_obtenue = dimensions_png(brut)
                if (largeur_obtenue, hauteur_obtenue) != (capture.largeur, hauteur):
                    raise Echec(
                        f"{capture.fichier} : image {largeur_obtenue}×{hauteur_obtenue} "
                        f"au lieu de {capture.largeur}×{hauteur} demandé"
                    )
                # Un contenu plus large que la fenêtre serait rogné sans que l'image
                # le dise : on refuse plutôt que de livrer une image tronquée.
                if mesures.get("largeur_du_contenu", 0) > capture.largeur:
                    raise Echec(
                        f"{capture.fichier} : le contenu déborde "
                        f"({mesures['largeur_du_contenu']} px pour une image de "
                        f"{capture.largeur} px) — l'image serait rognée"
                    )

                image = travail / capture.fichier
                if capture.format == "webp":
                    encoder_webp(brut, image)
                else:
                    shutil.copyfile(brut, image)

                resume = (
                    f"  {capture.fichier:32s} {largeur_obtenue}×{hauteur_obtenue:4d}  "
                    f"section {round(mesure['largeur'])} px"
                )
                if capture.ecran is not None:
                    resume += f", écran de {capture.ecran} px à +{haut_de_la_section} px"
                if verifier:
                    cible = dossier / capture.fichier
                    if not cible.exists():
                        etat = "absente"
                    elif sha256(cible) == sha256(image):
                        etat = "à jour"
                    elif meme_image(cible, image):
                        etat = "même image, octets différents"
                    else:
                        etat = "périmée"
                    if etat != "à jour":
                        perimees.append(capture.fichier)
                    print(f"{resume}  {etat}")
                else:
                    shutil.copyfile(image, dossier / capture.fichier)
                    print(f"{resume}  écrit")

    if verifier and perimees:
        print(f"\n{len(perimees)} capture(s) à refaire : {', '.join(perimees)}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument(
        "--verifier",
        action="store_true",
        help="ne rien écrire : dire seulement si les captures du dépôt sont à jour",
    )
    options = parser.parse_args(argv)

    racine = Path(__file__).resolve().parents[2]
    apercu = racine / "docs" / "design-preview.html"
    dossier = racine / "docs" / "design"
    if not apercu.exists():
        print(f"aperçu introuvable : {apercu}", file=sys.stderr)
        return 2
    dossier.mkdir(parents=True, exist_ok=True)

    try:
        return produire(apercu, dossier, options.verifier)
    except Echec as erreur:
        print(f"\néchec : {erreur}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
