// Le panneau « Fournisseurs », dans un vrai Chromium (phase 18, tranche D).
// Ne juge rien : une ligne JSON par état, `test_fournisseurs_enregistres.py` compare.
//
// La clé saisie ici est une valeur de test ; la suite la cherche ensuite dans
// le DOM entier pour prouver qu'elle n'y reste pas.
//
// Usage : node tests/fournisseurs.mjs <url avec jeton> <adresse d'un fournisseur>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, adresse] = process.argv.slice(2);
const CLE = "sk-SAISIE-A-L-ECRAN-5678efgh";
if (!url || !adresse) {
  console.error("usage : node tests/fournisseurs.mjs <url> <adresse>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  emettre({ scenario: "menu", entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.id)`) });
  await evaluer(`document.getElementById("bouton-fournisseurs").click()`);
  await attendre(800);
  emettre({ scenario: "panneau",
    texte: await evaluer(`document.getElementById("fournisseurs").innerText`),
    typeCle: await evaluer(`(document.getElementById("fournisseur-cle") || {}).type || ""`) });
  await evaluer(`(() => {
    document.getElementById("fournisseur-nom").value = "Ajouté à l'écran";
    document.getElementById("fournisseur-adresse").value = ${JSON.stringify(adresse)};
    document.getElementById("fournisseur-cle").value = ${JSON.stringify(CLE)};
    document.getElementById("bouton-enregistrer-fournisseur").click();
  })()`);
  await attendre(1000);
  await evaluer(`document.getElementById("bouton-nouvelle").click()`);
  await attendre(800);
  emettre({ scenario: "ajoute",
    texte: await evaluer(`document.getElementById("fournisseurs").innerText`),
    valeurCle: await evaluer(`(document.getElementById("fournisseur-cle") || {}).value`),
    secretDansLaPage: await evaluer(`document.documentElement.outerHTML.includes(${JSON.stringify(CLE)}) || [...document.querySelectorAll("input")].some((i) => i.value === ${JSON.stringify(CLE)})`),
    optionsFournisseur: await evaluer(`[...document.querySelectorAll("#nouveau-fournisseur option")].map((o) => o.value)`) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
