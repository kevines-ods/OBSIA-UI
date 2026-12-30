// M2 du chantier « le menu Conversations » (US-101 à US-103) : les symboles
// d'état du module, relevés dans un vrai Chromium, au bureau puis au
// téléphone. Ce script ne juge rien : il imprime une ligne JSON par étape ;
// `test_etats_du_menu_page.py` compare. Il attend sur son entrée la ligne
// « pose » : le test vient de poser une attente sur la conversation « tardive ».
//
// Usage : node tests/etats_du_menu.mjs <url avec jeton>

import { createInterface } from "node:readline";
import { attendre, emettre, ouvrirNavigateur, toutDeplier } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/etats_du_menu.mjs <url avec jeton>");
  process.exit(2);
}

const lignes = createInterface({ input: process.stdin });
const signal = (mot) => new Promise((r) => lignes.on("line", (l) => { if (l.trim() === mot) r(); }));

// Pour chaque nom de conversation ou de chantier : le symbole qui le précède
// dans sa ligne, sa forme, son nom accessible, sa place et son mouvement.
const RELEVE = `(() => {
  const panneau = document.getElementById("panneau-gauche");
  const releve = {};
  for (const nom of panneau.querySelectorAll(".nom-conv, .nom-projet")) {
    // M3 : la ligne d'un projet est un titre, son symbole dans \`.ligne-projet\`.
    const li = nom.closest(".ligne-projet") || nom.closest("li");
    const sym = li && li.querySelector(":scope > .etat");
    const texte = nom.textContent.trim();
    if (!sym) { releve[texte] = null; continue; }
    const svg = sym.querySelector("svg");
    const r = sym.getBoundingClientRect();
    // La première ligne du texte du nom : le symbole s'y aligne.
    const plage = document.createRange();
    plage.selectNodeContents(nom);
    const ligne = [...plage.getClientRects()][0];
    releve[texte] = {
      etat: [...sym.classList].find((c) => c !== "etat") || "repos",
      role: sym.getAttribute("role"), label: sym.getAttribute("aria-label"), titre: sym.getAttribute("title"),
      cache: sym.getAttribute("aria-hidden"), largeur: Math.round(r.width), forme: svg ? svg.dataset.etat || "?" : "",
      couleur: getComputedStyle(sym).color, animation: svg ? getComputedStyle(svg).animationName : "",
      centre: r.top + r.height / 2, ligneHaut: ligne ? ligne.top : null, ligneBas: ligne ? ligne.bottom : null,
      lignes: new Set([...plage.getClientRects()].map((x) => Math.round(x.top))).size,
      // Les gestes de la ligne restent à hauteur du nom, pas rejetés dessous.
      gestesSousLeNom: [...li.querySelectorAll(":scope > .geste")].some((g) => g.getBoundingClientRect().top >= nom.getBoundingClientRect().bottom),
      avant: !!(sym.compareDocumentPosition(nom) & Node.DOCUMENT_POSITION_FOLLOWING),
    };
  }
  const temoin = document.createElement("span");
  panneau.appendChild(temoin);
  const couleurs = {};
  for (const v of ["warn", "error", "accent"]) { temoin.style.color = "var(--" + v + ")"; couleurs[v] = getComputedStyle(temoin).color; }
  temoin.remove();
  return { releve, couleurs };
})()`;

const etatDe = (nom) => `(() => {
  const b = [...document.querySelectorAll("#panneau-gauche .nom-conv")].find((x) => x.textContent.trim() === ${JSON.stringify(nom)});
  const sym = b && b.closest("li").querySelector(":scope > .etat");
  return sym ? ([...sym.classList].find((c) => c !== "etat") || "repos") : null;
})()`;

const etatServeur = (nom) => `(async () => {
  const rep = await fetch("/sessions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
  const s = (await rep.json()).sessions.find((x) => x.nom === ${JSON.stringify(nom)});
  return s ? s.etat : null;
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(2000);
  await toutDeplier(evaluer);
  emettre({ scenario: "bureau", ...(await evaluer(RELEVE)) });

  // US-102 : ouvrir la conversation « nouvelle » la marque lue — au menu, et
  // au serveur pour les autres appareils.
  await evaluer(`[...document.querySelectorAll("#panneau-gauche .nom-conv")].find((x) => x.textContent.trim() === "nouvelle").click()`);
  let apres = null;
  for (let i = 0; i < 50 && apres !== "repos"; i++) { await attendre(100); apres = await evaluer(etatDe("nouvelle")); }
  emettre({ scenario: "ouverte", menu: apres, serveur: await evaluer(etatServeur("nouvelle")) });

  // Une attente posée ailleurs se voit sans geste, à la relecture de fond.
  emettre({ scenario: "pret" });
  await signal("pose");
  const t0 = Date.now();
  let tardive = null;
  while (Date.now() - t0 < 30000 && tardive !== "attend") { await attendre(250); tardive = await evaluer(etatDe("tardive")); }
  emettre({ scenario: "tardive", etat: tardive, delai: Date.now() - t0 });

  // Au téléphone, page rechargée : le « lu » vient du serveur. Mouvement réduit.
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await s("Page.navigate", { url });
  await attendre(2000);
  await evaluer(`document.getElementById("onglet-conversations").click()`);
  await attendre(600);
  emettre({ scenario: "telephone", ...(await evaluer(RELEVE)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => { lignes.close(); navigateur?.fermer(); });
