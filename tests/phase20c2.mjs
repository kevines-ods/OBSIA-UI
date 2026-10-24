// Phase 20, tranche C2 — le menu Apparence, dans un vrai Chromium. Ne juge
// rien : une ligne JSON par état, `test_phase20c2_page.py` compare.
//
// Usage : node tests/phase20c2.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/phase20c2.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  const ouvrirMenu = async () => {
    if (await evaluer(`document.getElementById("menu-configuration").hidden`)) {
      await evaluer(`document.getElementById("bouton-configuration").click()`);
      await attendre(150);
    }
  };

  // 1. Le menu Apparence existe dans Configuration, avec les cinq dispositions.
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  emettre({ scenario: "apparence-existe", ...(await evaluer(`(() => {
    const entree = document.getElementById("bouton-apparence");
    const menu = document.getElementById("menu-apparence");
    return {
      entreeExiste: !!entree,
      entreeDansMenu: !!entree && !!entree.closest("#menu-configuration"),
      menuExiste: !!menu,
      presets: menu ? [...menu.querySelectorAll("[data-preset]")].map((b) => b.dataset.preset) : [],
    };
  })()`)) });

  // 2. Chaque disposition toute faite donne ses largeurs à l'écran — mesuré à 1280 px.
  const largeurs1280 = {};
  for (const preset of ["deux-fil-large", "trois-fil-centre", "trois-egales", "quatre-egales", "une-colonne-fil-seul"]) {
    await evaluer(`obsiaModules.appliquerPreset(${JSON.stringify(preset)})`);
    await attendre(300);
    largeurs1280[preset] = await evaluer(`(() => {
      const cols = [...document.querySelectorAll("#disposition > .colonne")];
      return cols.map((c) => Math.round(c.getBoundingClientRect().width));
    })()`);
  }
  emettre({ scenario: "largeurs-1280", largeurs: largeurs1280 });

  // 3. Même mesure à 2560 px.
  await s("Emulation.setDeviceMetricsOverride", { width: 2560, height: 1000, deviceScaleFactor: 1, mobile: false });
  await attendre(300);
  const largeurs2560 = {};
  for (const preset of ["deux-fil-large", "trois-fil-centre", "trois-egales", "quatre-egales", "une-colonne-fil-seul"]) {
    await evaluer(`obsiaModules.appliquerPreset(${JSON.stringify(preset)})`);
    await attendre(300);
    largeurs2560[preset] = await evaluer(`(() => {
      const cols = [...document.querySelectorAll("#disposition > .colonne")];
      return cols.map((c) => Math.round(c.getBoundingClientRect().width));
    })()`);
  }
  emettre({ scenario: "largeurs-2560", largeurs: largeurs2560 });

  // 4. Placer un module depuis Apparence : le déplacer dans une autre colonne.
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await attendre(300);
  await evaluer(`obsiaModules.appliquerPreset("trois-egales")`);
  await attendre(300);
  // Placer MCP dans la colonne 3 (index 2), après le fil.
  emettre({ scenario: "placer-module", ...(await evaluer(`(async () => {
    const r = await obsiaModules.placer("mcp", 2, 1);
    await new Promise((res) => setTimeout(res, 300));
    const el = document.getElementById("mcp");
    const colonne = el && el.parentElement;
    return {
      ok: r,
      dansColonne: colonne ? colonne.dataset.colonne : null,
      visible: !!el && getComputedStyle(el).display !== "none",
    };
  })()`)) });

  // 5. Retirer un module de la disposition : il part au tiroir.
  emettre({ scenario: "retirer-module", ...(await evaluer(`(async () => {
    const r = await obsiaModules.retirer("mcp");
    await new Promise((res) => setTimeout(res, 300));
    const el = document.getElementById("mcp");
    return {
      ok: r,
      dansTiroir: !!el && !!el.closest("#tiroirs"),
      visible: !!el && getComputedStyle(el).display !== "none",
    };
  })()`)) });

  // 6. Une disposition sans le fil est refusée ou signalée.
  emettre({ scenario: "sans-fil", ...(await evaluer(`(async () => {
    try {
      await obsiaModules.enregistrer({ preset: "deux-fil-large", colonnes: [["conversations"], ["mcp"]] });
      return { refuse: false, raison: "" };
    } catch (e) {
      return { refuse: true, raison: String(e.message || e) };
    }
  })()`)) });

  // 7. Le réglage survit à un rechargement.
  await evaluer(`obsiaModules.appliquerPreset("trois-fil-centre")`);
  await attendre(300);
  await evaluer(`obsiaModules.placer("equipes", 2, 0)`);
  await attendre(300);
  const avantRechargement = await evaluer(`(() => {
    const cols = [...document.querySelectorAll("#disposition > .colonne")];
    return {
      preset: obsiaModules.presetCourant(),
      colonnes: cols.map((c) => [...c.children].map((m) => m.dataset.module)),
    };
  })()`);
  await s("Page.navigate", { url });
  await attendre(1500);
  const apresRechargement = await evaluer(`(() => {
    const cols = [...document.querySelectorAll("#disposition > .colonne")];
    return {
      preset: obsiaModules.presetCourant(),
      colonnes: cols.map((c) => [...c.children].map((m) => m.dataset.module)),
    };
  })()`);
  emettre({ scenario: "persistance", avant: avantRechargement, apres: apresRechargement });

  // 8. « Une colonne, le fil seul » rend l'écran épuré.
  await evaluer(`obsiaModules.appliquerPreset("une-colonne-fil-seul")`);
  await attendre(300);
  emettre({ scenario: "fil-seul", ...(await evaluer(`(() => {
    const cols = [...document.querySelectorAll("#disposition > .colonne")];
    const fil = document.getElementById("module-fil");
    const gauche = document.getElementById("panneau-gauche");
    return {
      uneSeuleColonne: cols.length === 1,
      filDansLaColonne: !!fil && !!fil.closest(".colonne"),
      // Les conversations ne sont pas dans une colonne : l'écran est épuré.
      conversationsHorsColonne: !!gauche && !gauche.closest(".colonne"),
      filVisible: !!fil && getComputedStyle(fil).display !== "none" && fil.getBoundingClientRect().height > 0,
    };
  })()`)) });

  // 9. Au clavier aussi : placer un module sans glisser-déposer.
  await evaluer(`obsiaModules.appliquerPreset("trois-egales")`);
  await attendre(300);
  // Ouvrir le menu Configuration pour que l'entrée Apparence soit visible.
  await ouvrirMenu();
  emettre({ scenario: "clavier", ...(await evaluer(`(() => {
    // Le menu Apparence doit être navigable au clavier : focus sur l'entrée.
    const entree = document.getElementById("bouton-apparence");
    entree.focus();
    const menuCache = document.getElementById("menu-apparence").hidden;
    return { focusable: document.activeElement === entree, menuCache };
  })()`)) });

  // 10. Un module inconnu est refusé par la page.
  emettre({ scenario: "module-inconnu", ...(await evaluer(`(async () => {
    try {
      await obsiaModules.placer("module-inconnu", 0, 0);
      return { refuse: false };
    } catch (e) {
      return { refuse: true, raison: String(e.message || e) };
    }
  })()`)) });
}

main().then(() => navigateur.fermer()).catch((e) => { console.error(e); navigateur?.fermer(); process.exit(1); });
