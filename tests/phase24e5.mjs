// Phase 24, tranche E5 — un fichier ouvert prend toute la largeur de sa
// colonne (US-71), dans un vrai Chromium. Ne juge rien : une ligne JSON par
// mesure, `test_phase24e5_page.py` compare.
//
// Usage : node tests/phase24e5.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase24e5.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Décor : preset « trois colonnes égales » (conversations | fil | vide),
  // puis Fichiers et Agents placés dans la colonne 2 (index 2).
  await evaluer(`(async () => { await appliquerPreset("trois-egales"); })()`);
  await attendre(300);
  await evaluer(`(async () => { await placerModule("fichiers", 2, 0); })()`);
  await attendre(300);
  await evaluer(`(async () => { await placerModule("agents", 2, 1); })()`);
  // Le module Fichiers charge la racine du coffre à son arrivée à l'écran :
  // on attend que la liste des entrées soit rendue (scrutation, pas délai).
  for (let i = 0; i < 40; i += 1) {
    if (await evaluer(`!!document.querySelector("#fichiers .entrees-coffre")`)) break;
    await attendre(100);
  }
  if (await evaluer(`!document.querySelector("#fichiers .entrees-coffre")`)) {
    throw new Error("le module Fichiers n'a pas rendu la racine du coffre");
  }

  // 1. Avant ouverture : Fichiers et Agents sont visibles dans la colonne 2.
  const avant = await evaluer(`(() => {
    const vis = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
    const fichiers = document.getElementById("fichiers");
    const agents = document.getElementById("agents");
    const colonne = fichiers.closest(".colonne");
    return {
      fichiersVisible: vis(fichiers),
      agentsVisible: vis(agents),
      colonneHauteur: Math.round(colonne.getBoundingClientRect().height),
      colonneLargeur: Math.round(colonne.getBoundingClientRect().width),
      fichiersHauteur: Math.round(fichiers.getBoundingClientRect().height),
      agentsHauteur: Math.round(agents.getBoundingClientRect().height),
      modulesDansColonne: colonne.querySelectorAll(":scope > .module").length,
      // Snapshot de la disposition en mémoire : la vérification 5 compare
      // avant/après — l'ouverture d'un fichier ne doit rien y changer.
      disposition: JSON.parse(JSON.stringify(dispositionCourante)),
    };
  })()`);
  emettre({ scenario: "avant", ...avant });

  // 2. Ouvrir un fichier : clic sur l'entrée « lire » du module Fichiers.
  await evaluer(`document.querySelector('#fichiers button[data-coffre="lire"]').click()`);
  // Le contenu du fichier arrive par un aller-retour serveur : on attend le
  // <pre class="coffre-texte">, et l'attente échoue bruyamment s'il n'arrive pas.
  for (let i = 0; i < 40; i += 1) {
    if (await evaluer(`!!document.querySelector("#fichiers pre.coffre-texte")`)) break;
    await attendre(100);
  }
  if (await evaluer(`!document.querySelector("#fichiers pre.coffre-texte")`)) {
    throw new Error("le contenu du fichier ne s'est pas affiché");
  }

  // 3. Après ouverture : Agents est masqué, Fichiers occupe la colonne.
  const ouvert = await evaluer(`(() => {
    const vis = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
    const fichiers = document.getElementById("fichiers");
    const agents = document.getElementById("agents");
    const colonne = fichiers.closest(".colonne");
    return {
      fichierOuvert: !!document.querySelector("#fichiers pre.coffre-texte"),
      fichiersVisible: vis(fichiers),
      agentsVisible: vis(agents),
      colonneHauteur: Math.round(colonne.getBoundingClientRect().height),
      colonneLargeur: Math.round(colonne.getBoundingClientRect().width),
      fichiersHauteur: Math.round(fichiers.getBoundingClientRect().height),
      // Masqué, pas déplacé : Agents est toujours enfant direct de la colonne.
      agentsParentEstColonne: agents.parentElement === colonne,
      modulesDansColonne: colonne.querySelectorAll(":scope > .module").length,
    };
  })()`);
  emettre({ scenario: "ouvert", ...ouvert });

  // 4. Fermer le fichier : clic sur « Revenir au dossier ».
  await evaluer(`document.querySelector('#fichiers button[data-coffre="fermer"]').click()`);
  for (let i = 0; i < 40; i += 1) {
    if (await evaluer(`!!document.querySelector("#fichiers .entrees-coffre")`)) break;
    await attendre(100);
  }
  if (await evaluer(`!document.querySelector("#fichiers .entrees-coffre")`)) {
    throw new Error("la liste du dossier n'est pas revenue après fermeture");
  }

  // 5. Après fermeture : Agents est revenu, Fichiers a retrouvé sa taille.
  const ferme = await evaluer(`(() => {
    const vis = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
    const fichiers = document.getElementById("fichiers");
    const agents = document.getElementById("agents");
    return {
      fichiersVisible: vis(fichiers),
      agentsVisible: vis(agents),
      fichiersHauteur: Math.round(fichiers.getBoundingClientRect().height),
      agentsHauteur: Math.round(agents.getBoundingClientRect().height),
      disposition: JSON.parse(JSON.stringify(dispositionCourante)),
    };
  })()`);
  emettre({ scenario: "ferme", ...ferme });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
