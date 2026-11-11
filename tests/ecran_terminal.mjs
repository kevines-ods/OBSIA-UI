// L'émulateur d'écran de la page, éprouvé sans navigateur.
//
// Il vit dans `obsia_ui/static/app.html`, entre deux bornes écrites pour ce
// test. On ne le recopie pas ici : on lit le fichier de la page et on exécute
// le bloc tel quel. Une copie testerait une copie, et divergerait au premier
// changement. Si les bornes disparaissent, ce test doit tomber — pas passer à
// vide.

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const ICI = path.dirname(fileURLToPath(import.meta.url));
const PAGE = path.join(ICI, "..", "obsia_ui", "static", "app.html");
const DEBUT = "// >>> moteur d'écran — pur, sans DOM ni réseau";
const FIN = "// <<< moteur d'écran";

const ECHECS = [];
let essais = 0;

function verifier(nom, condition, detail) {
  essais += 1;
  if (condition) {
    console.log(`ok    ${nom}`);
  } else {
    console.log(`ÉCHEC ${nom}${detail ? ` — ${detail}` : ""}`);
    ECHECS.push(nom);
  }
}

function preciser(condition, detail) {
  return condition ? "" : detail;
}

// --------------------------------------------------------------------------

// Le moteur vit dans les scripts que la page charge — tous, dans l'ordre des
// balises : depuis le découpage de app.js (tranche T0) la page en charge douze, et
// n'en lire qu'un ferait croire que le moteur a disparu (ou le trouverait amputé).
const dossierStatique = path.dirname(PAGE);
const scriptsDeLaPage = [...fs.readFileSync(PAGE, "utf8").matchAll(/<script[^>]*\bsrc=["']\.?\/?([^"']+\.js)["']/g)]
  .map((m) => fs.readFileSync(path.join(dossierStatique, m[1]), "utf8"));
const page = [fs.readFileSync(PAGE, "utf8"), ...scriptsDeLaPage].join("\n");

const debuts = page.split(DEBUT).length - 1;
const fins = page.split(FIN).length - 1;
verifier(
  "les bornes du moteur sont là, une fois chacune",
  debuts === 1 && fins === 1,
  preciser(debuts === 1 && fins === 1, `début ×${debuts}, fin ×${fins}`),
);

if (debuts !== 1 || fins !== 1) {
  console.log(`\n${essais} vérifications, ${ECHECS.length} échec(s) — sans les bornes, rien n'est éprouvable`);
  process.exit(1);
}

const depuis = page.indexOf(DEBUT);
const jusqua = page.indexOf(FIN);
verifier(
  "la fin vient après le début",
  jusqua > depuis,
  preciser(jusqua > depuis, `début à ${depuis}, fin à ${jusqua}`),
);

const bloc = page.slice(depuis, jusqua);
verifier(
  "le moteur ne touche pas au document",
  !bloc.includes("document."),
  preciser(!bloc.includes("document."), "le bloc parle de `document`, il n'est plus pur"),
);

const bac = vm.createContext({ TextDecoder, TextEncoder, console });
const moteur = vm.runInContext(
  `${bloc}\n;({ ECRAN_TERMINAL, terminalEcrire, terminalRaz, frappeDeTouche })`,
  bac,
);
const { ECRAN_TERMINAL, terminalEcrire, terminalRaz, frappeDeTouche } = moteur;

// Le texte d'une ligne : les cellules sont posées par colonne, les trous le sont
// aussi (des espaces), donc une jointure suffit.
function texte(ligne) {
  return (ECRAN_TERMINAL.lignes[ligne] || []).map((cellule) => cellule.c).join("");
}

function styleDe(ligne, colonne) {
  const cellule = (ECRAN_TERMINAL.lignes[ligne] || [])[colonne];
  return cellule ? cellule.s : undefined;
}

// --- ce qui s'écrit -------------------------------------------------------

terminalRaz();
terminalEcrire("abc");
verifier("trois caractères se posent à la file", texte(0) === "abc" && ECRAN_TERMINAL.colonne === 3, texte(0));

terminalRaz();
terminalEcrire("ab\rX");
verifier("un retour chariot revient au début et écrase", texte(0) === "Xb", texte(0));

terminalRaz();
terminalEcrire("ab\bX");
verifier("le retour arrière recule sans effacer", texte(0) === "aX", texte(0));

terminalRaz();
terminalEcrire("a\tb");
verifier(
  "une tabulation avance au multiple de huit",
  ECRAN_TERMINAL.colonne === 9 && styleDe(0, 8) === "" && texte(0)[8] === "b",
  `colonne ${ECRAN_TERMINAL.colonne}, ligne « ${texte(0)} »`,
);

terminalRaz();
terminalEcrire("avant\naprès");
verifier("un saut de ligne passe à la suivante", texte(0) === "avant" && texte(1) === "après", `${texte(0)} / ${texte(1)}`);

// --- les couleurs ---------------------------------------------------------

terminalRaz();
terminalEcrire("\u001b[01;34mX");
verifier("01;34 pose gras **et** bleu", styleDe(0, 0) === "s-gras s-34", String(styleDe(0, 0)));

terminalRaz();
terminalEcrire("\u001b[31;41mX");
verifier("31;41 pose rouge sur fond rouge", styleDe(0, 0) === "s-31 s-41", String(styleDe(0, 0)));

terminalRaz();
terminalEcrire("\u001b[1;31mA\u001b[22mB");
verifier(
  "22 ôte le gras sans toucher la couleur",
  styleDe(0, 0) === "s-gras s-31" && styleDe(0, 1) === "s-31",
  `${styleDe(0, 0)} puis ${styleDe(0, 1)}`,
);

terminalRaz();
terminalEcrire("\u001b[1;31mA\u001b[39mB");
verifier("39 rend la couleur par défaut", styleDe(0, 0) === "s-gras s-31" && styleDe(0, 1) === "s-gras", String(styleDe(0, 1)));

terminalRaz();
terminalEcrire("\u001b[0mA");
verifier("zéro efface tout style", styleDe(0, 0) === "", String(styleDe(0, 0)));

// --- les séquences abîmées par le découpage --------------------------------

// Un ESC peut tomber seul en fin d'événement : le serveur coupe où il veut, pas
// où la séquence se termine. S'il est consommé au lieu d'être gardé, la suite
// arrive sans son introducteur et s'affiche en clair : « [31m » dans le texte,
// et aucune couleur. C'est exactement le défaut qu'a trouvé la relecture.
terminalRaz();
terminalEcrire("\u001b");
terminalEcrire("[31mX");
verifier(
  "un ESC seul en fin de flux n'est pas perdu",
  texte(0) === "X" && styleDe(0, 0) === "s-31",
  `« ${texte(0)} » de style « ${styleDe(0, 0)} »`,
);

terminalRaz();
terminalEcrire("\u001b[3");
terminalEcrire("1mrouge");
verifier(
  "une séquence coupée en deux se recolle",
  texte(0) === "rouge" && styleDe(0, 0) === "s-31",
  `« ${texte(0)} » style ${styleDe(0, 0)}`,
);

terminalRaz();
terminalEcrire("av\u001b]0;titre\u0007ant");
verifier("un titre de fenêtre est avalé", texte(0) === "avant", texte(0));

terminalRaz();
terminalEcrire("abcdef\u001b[3G\u001b[K");
verifier("K efface jusqu'au bout de la ligne", texte(0) === "ab", texte(0));

terminalRaz();
terminalEcrire("abc\u001b[2J");
verifier("J 2 efface l'écran", ECRAN_TERMINAL.lignes.length === 1 && texte(0) === "", `lignes ${ECRAN_TERMINAL.lignes.length}, « ${texte(0)} »`);

// --- le cap de l'écran ----------------------------------------------------

terminalRaz();
for (let i = 0; i < 500; i += 1) terminalEcrire("\n");
verifier(
  "l'écran ne garde que les 400 dernières lignes",
  ECRAN_TERMINAL.lignes.length === 400 && ECRAN_TERMINAL.ligne === 399,
  `${ECRAN_TERMINAL.lignes.length} lignes, curseur ${ECRAN_TERMINAL.ligne}`,
);

// --- les touches ----------------------------------------------------------

verifier("Entrée vaut un retour chariot", frappeDeTouche({ key: "Enter" }) === "\r", JSON.stringify(frappeDeTouche({ key: "Enter" })));
verifier("Retour arrière vaut DEL", frappeDeTouche({ key: "Backspace" }) === "\u007f", JSON.stringify(frappeDeTouche({ key: "Backspace" })));
verifier("la flèche haut vaut ESC [ A", frappeDeTouche({ key: "ArrowUp" }) === "\u001b[A", JSON.stringify(frappeDeTouche({ key: "ArrowUp" })));
verifier("Ctrl+C vaut 3", frappeDeTouche({ key: "c", ctrlKey: true }) === "\u0003", JSON.stringify(frappeDeTouche({ key: "c", ctrlKey: true })));
verifier("Ctrl+D vaut 4", frappeDeTouche({ key: "D", ctrlKey: true }) === "\u0004", JSON.stringify(frappeDeTouche({ key: "D", ctrlKey: true })));
verifier("une lettre vaut sa lettre", frappeDeTouche({ key: "a" }) === "a", JSON.stringify(frappeDeTouche({ key: "a" })));
verifier("un accent vaut son accent", frappeDeTouche({ key: "é" }) === "é", JSON.stringify(frappeDeTouche({ key: "é" })));
verifier("une touche inconnue ne tape rien", frappeDeTouche({ key: "F5" }) === "", JSON.stringify(frappeDeTouche({ key: "F5" })));
verifier("Ctrl+Espace ne tape rien", frappeDeTouche({ key: " ", ctrlKey: true }) === "", JSON.stringify(frappeDeTouche({ key: " ", ctrlKey: true })));

// --------------------------------------------------------------------------

console.log(`\n${essais} vérifications, ${ECHECS.length} échec(s)`);
process.exit(ECHECS.length === 0 ? 0 : 1);
