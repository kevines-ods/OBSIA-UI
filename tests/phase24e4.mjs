// Phase 24, tranche E4 — le module Conversations est rétractable et
// obligatoire (US-69, US-70), dans un vrai Chromium. Ne juge rien : une
// ligne JSON par mesure, `test_conversations_retractable_page.py` compare.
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

  // 3b. Mesure AVANT rétraction : largeur du fil et du panneau (référence
  //     pour le test 4 — comparaison avant/après, pas seuil absolu).
  const filAvantRetraction = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const panneau = document.getElementById("panneau-gauche");
    const rf = fil.getBoundingClientRect();
    const rp = panneau.getBoundingClientRect();
    return {
      filGauche: Math.round(rf.left),
      filLargeur: Math.round(rf.width),
      panneauGauche: Math.round(rp.left),
      panneauLargeur: Math.round(rp.width),
    };
  })()`);
  emettre({ scenario: "fil-avant-retraction", ...filAvantRetraction });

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
    const titre = panneau ? panneau.querySelector(".titre") : null;
    const rp = panneau ? panneau.getBoundingClientRect() : null;
    const rb = b ? b.getBoundingClientRect() : null;
    return {
      ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
      contenuVisible: contenu ? getComputedStyle(contenu).display !== "none" && contenu.getBoundingClientRect().height > 0 : false,
      plusVisible: plus ? getComputedStyle(plus).display !== "none" && plus.getBoundingClientRect().height > 0 : false,
      panneauVisible: panneau ? getComputedStyle(panneau).display !== "none" : false,
      // MOYEN 2 (relecture PR #90) : le titre doit être caché, et le bouton ▾
      // doit rester dans la colonne (pas de débordement sur le fil).
      titreVisible: titre ? getComputedStyle(titre).display !== "none" && titre.getBoundingClientRect().height > 0 : false,
      panneauLargeur: rp ? Math.round(rp.width) : null,
      boutonDedans: rb && rp ? rb.right <= rp.right + 1 : null,
    };
  })()`);
  emettre({ scenario: "apres-retraction", ...apresRetraction });

  // 5. Le fil prend la première colonne quand Conversations est rétracté.
  //    MOYEN 4 (relecture #90) : on mesure la largeur du fil AVANT rétraction
  //    (scénario fil-avant-retraction, émis plus haut) et APRÈS — le test
  //    compare les deux, pas un seuil absolu.
  const filApresRetraction = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const panneau = document.getElementById("panneau-gauche");
    const rf = fil.getBoundingClientRect();
    const rp = panneau.getBoundingClientRect();
    return {
      filGauche: Math.round(rf.left),
      filLargeur: Math.round(rf.width),
      panneauGauche: Math.round(rp.left),
      panneauLargeur: Math.round(rp.width),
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
    // Menu Apparence lisible, tranche 2 (2026-12-10) : le jeton est devenu un
    // choix « Où l'afficher ». Mêmes mesures : le choix existe, il n'offre pas
    // « Masqué » (l'ancien ✕), et Conversations n'est pas masqué (l'ancien tiroir).
    // Relecture 2026-12-10 : « le choix existe » était toujours vrai, et
    // « masque » impossible pour Conversations. On mesure donc le panneau à
    // l'écran (l'ancien jeton placé) et un choix qui ne désigne aucune colonne
    // (l'ancien tiroir).
    const choix = document.getElementById("placement-conversations");
    const jetons = choix && document.querySelector('#disposition [data-module="conversations"]') ? [choix] : [];
    const avecRetirer = choix && [...choix.options].some((o) => o.value === "masque") ? 1 : 0;
    const auTiroir = !choix || choix.selectedIndex < 0 || !(Number(choix.value) >= 0) || choix.value === "" ? 1 : 0;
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
  // MOYEN 3 (relecture #90) : mesurer la largeur de MCP avant rétraction
  // (colonne 0 avec MCP + conversations, largeur normale ~300 px) pour
  // comparer après. La colonne ne doit PAS être réduite à 48 px.
  const mcpAvantRetraction = await evaluer(`(() => {
    const mcp = document.getElementById("mcp");
    const rm = mcp.getBoundingClientRect();
    return { mcpLargeur: Math.round(rm.width) };
  })()`);
  emettre({ scenario: "mcp-avant-retraction", ...mcpAvantRetraction });

  // Rétracter Conversations (un seul clic — la mesure mcp-avant-retraction
  // a été faite avant, pas après).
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

  // 10. FAIBLE 4 (relecture #90) : dans le preset « une colonne, le fil seul »,
  //     rétracter Conversations doit rendre la hauteur au fil (la ligne du
  //     panneau passe à 48 px, le fil récupère le reste).
  await evaluer(`(async () => {
    await appliquerPreset("une-colonne-fil-seul");
  })()`);
  await attendre(300);
  const filHauteurAvant = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const panneau = document.getElementById("panneau-gauche");
    return {
      filHauteur: Math.round(fil.getBoundingClientRect().height),
      panneauHauteur: Math.round(panneau.getBoundingClientRect().height),
    };
  })()`);
  emettre({ scenario: "hauteur-avant-retraction", ...filHauteurAvant });

  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await attendre(300);
  const filHauteurApres = await evaluer(`(() => {
    const fil = document.getElementById("module-fil");
    const panneau = document.getElementById("panneau-gauche");
    return {
      filHauteur: Math.round(fil.getBoundingClientRect().height),
      panneauHauteur: Math.round(panneau.getBoundingClientRect().height),
    };
  })()`);
  emettre({ scenario: "hauteur-apres-retraction", ...filHauteurApres });

  // Restaurer le preset par défaut.
  await evaluer(`(() => {
    document.getElementById("bouton-retracter-conversations").click();
  })()`);
  await evaluer(`(async () => {
    await appliquerPreset("deux-fil-large");
  })()`);
  await attendre(300);

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
