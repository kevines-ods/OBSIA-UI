// Phase 24, tranche E4 — le module Conversations est rétractable et
// obligatoire (US-69, US-70), dans un vrai Chromium. Ne juge rien : une
// ligne JSON par mesure, `test_phase24e4_page.py` compare.
//
// Usage : node tests/phase24e4.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase24e4.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // 1. Le bouton de rétraction existe dans l'en-tête du module Conversations.
  const bouton = await evaluer(`(() => {
    const b = document.getElementById("bouton-retracter-conversations");
    return {
      existe: !!b,
      visible: b ? getComputedStyle(b).display !== "none" && b.getBoundingClientRect().height > 0 : false,
      ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
    };
  })()`);
  emettre({ scenario: "bouton-retraction", ...bouton });

  // 2. Le bouton « + » (nouvelle session) est visible avant rétraction.
  const plusAvant = await evaluer(`(() => {
    const b = document.getElementById("bouton-plus-session");
    return {
      existe: !!b,
      visible: b ? getComputedStyle(b).display !== "none" && b.getBoundingClientRect().height > 0 : false,
    };
  })()`);
  emettre({ scenario: "plus-avant", ...plusAvant });

  // 3. Le contenu du module (liste des sessions) est visible avant rétraction.
  const contenuAvant = await evaluer(`(() => {
    const c = document.querySelector("#panneau-gauche .contenu-gauche");
    return {
      visible: c ? getComputedStyle(c).display !== "none" && c.getBoundingClientRect().height > 0 : false,
    };
  })()`);
  emettre({ scenario: "contenu-avant", ...contenuAvant });

  // 4. Cliquer le bouton de rétraction : le contenu se cache, le « + » disparaît.
  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await attendre(300);
  const apresRetraction = await evaluer(`(() => {
    const b = document.getElementById("bouton-retracter-conversations");
    const plus = document.getElementById("bouton-plus-session");
    const contenu = document.querySelector("#panneau-gauche .contenu-gauche");
    const panneau = document.getElementById("panneau-gauche");
    return {
      ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
      contenuVisible: contenu ? getComputedStyle(contenu).display !== "none" && contenu.getBoundingClientRect().height > 0 : false,
      plusVisible: plus ? getComputedStyle(plus).display !== "none" && plus.getBoundingClientRect().height > 0 : false,
      panneauVisible: panneau ? getComputedStyle(panneau).display !== "none" : false,
    };
  })()`);
  emettre({ scenario: "apres-retraction", ...apresRetraction });

  // 5. Le fil prend la première colonne quand Conversations est rétracté.
  //    On mesure la position du fil par rapport au panneau de gauche.
  const filApresRetraction = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const panneau = document.getElementById("panneau-gauche");
    const rf = fil.getBoundingClientRect();
    const rp = panneau.getBoundingClientRect();
    // Le fil est-il dans la première colonne ? Sa position gauche doit être
    // proche de celle du panneau (ou le panneau est-il réduit à sa barre ?).
    return {
      filGauche: Math.round(rf.left),
      filLargeur: Math.round(rf.width),
      panneauGauche: Math.round(rp.left),
      panneauLargeur: Math.round(rp.width),
      // Le fil occupe-t-il toute la largeur disponible (moins les marges) ?
      filPrendTout: rf.width > 1000,
    };
  })()`);
  emettre({ scenario: "fil-apres-retraction", ...filApresRetraction });

  // 6. Cliquer à nouveau : le contenu réapparaît, le « + » revient.
  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await attendre(300);
  const apresDeretraction = await evaluer(`(() => {
    const b = document.getElementById("bouton-retracter-conversations");
    const plus = document.getElementById("bouton-plus-session");
    const contenu = document.querySelector("#panneau-gauche .contenu-gauche");
    return {
      ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
      contenuVisible: contenu ? getComputedStyle(contenu).display !== "none" && contenu.getBoundingClientRect().height > 0 : false,
      plusVisible: plus ? getComputedStyle(plus).display !== "none" && plus.getBoundingClientRect().height > 0 : false,
    };
  })()`);
  emettre({ scenario: "apres-deretraction", ...apresDeretraction });

  // 7. Le module Conversations n'apparaît pas dans le menu Apparence comme
  //    retirable (pas de ✕) ni comme plaçable (pas dans « Au tiroir »).
  //    Le menu Apparence est dans Configuration : ouvrir d'abord Configuration.
  await evaluer(`(() => {
    const mc = document.getElementById("menu-configuration");
    if (mc.hidden) document.getElementById("bouton-configuration").click();
  })()`);
  await attendre(150);
  await evaluer(`(() => {
    document.getElementById("bouton-apparence").click();
  })()`);
  await attendre(300);
  const menuApparence = await evaluer(`(() => {
    const menu = document.getElementById("menu-apparence");
    if (!menu) return { ouvert: false };
    // Cherche les jetons du module "conversations" dans la liste de placement.
    const jetons = [...menu.querySelectorAll(".jeton-module")].filter((j) => j.dataset.module === "conversations");
    const avecRetirer = jetons.filter((j) => j.querySelector('button[data-geste="retirer"]')).length;
    // Le module est-il listé dans « Au tiroir » ?
    const auTiroir = [...menu.querySelectorAll('.ligne-placement[data-colonne="tiroir"] .jeton-module')]
      .filter((j) => j.dataset.module === "conversations").length;
    return {
      ouvert: !menu.hidden,
      jetonsPlaces: jetons.length,
      avecBoutonRetirer: avecRetirer,
      dansTiroir: auTiroir,
    };
  })()`);
  emettre({ scenario: "menu-apparence", ...menuApparence });
  // Fermer le menu.
  await evaluer(`(() => {
    document.getElementById("bouton-apparence").click();
  })()`);

  // 8. Retirer le module Conversations de la disposition est refusé, avec
  //    un message qui le dit (côté page : appeler retirerModule directement).
  const refusRetrait = await evaluer(`(async () => {
    try {
      await retirerModule("conversations");
      return { refuse: false, raison: "retiré sans erreur" };
    } catch (e) {
      return { refuse: true, raison: e.message || String(e) };
    }
  })()`);
  emettre({ scenario: "refus-retrait", ...refusRetrait });

  // 9. Quand le module est rétracté et qu'un autre module est placé en
  //    colonne 1, le fil ne prend pas la première colonne.
  //    On place le module MCP en colonne 1, on rétracte Conversations, on
  //    mesure la position du fil.
  await evaluer(`(async () => {
    // Placer MCP en colonne 1 (colonne 0).
    await placerModule("mcp", 0, 0);
  })()`);
  await attendre(300);
  // Rétracter Conversations.
  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await attendre(300);
  const filAvecMcp = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const mcp = document.getElementById("mcp");
    const rf = fil.getBoundingClientRect();
    const rm = mcp.getBoundingClientRect();
    return {
      filGauche: Math.round(rf.left),
      filLargeur: Math.round(rf.width),
      mcpGauche: Math.round(rm.left),
      mcpLargeur: Math.round(rm.width),
      // Le fil est-il à droite du module MCP (colonne 1 non prise par le fil) ?
      filApresMcp: rf.left > rm.left + rm.width - 10,
    };
  })()`);
  emettre({ scenario: "fil-avec-mcp-colonne1", ...filAvecMcp });

  // Restaurer : dérétracter et retirer MCP de la colonne 1.
  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await evaluer(`(async () => {
    try { await retirerModule("mcp"); } catch (e) {}
  })()`);
  await attendre(300);

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
