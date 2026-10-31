// Phase 20, tranche B — le socle des modules et la disposition par défaut, dans
// un vrai Chromium. Ne juge rien : une ligne JSON par état, `test_modules_et_disposition.py`
// compare.
//
// Constats de la relecture, éprouvés ici : Échap referme le menu Configuration
// sans emporter le tiroir ; le ✕ range le terminal quand il est seul ouvert ;
// Échap tapé dans la saisie du terminal reste au shell ; le module MCP dit
// son absence dans son cadre.
//
// Usage : node tests/phase20b.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/phase20b.mjs <url>");
  process.exit(2);
}

// Ce que la disposition montre : les colonnes visibles, leurs bords, et les
// modules qu'elles portent, dans l'ordre.
const DISPOSITION = `(() => {
  const colonnes = [...document.querySelectorAll("#disposition > .colonne")].filter((c) => c.getBoundingClientRect().width > 0);
  return {
    colonnes: colonnes.map((c) => {
      const r = c.getBoundingClientRect();
      return { g: Math.round(r.left), d: Math.round(r.right), modules: [...c.children].filter((m) => m.getBoundingClientRect().height > 0).map((m) => m.dataset.module || m.id) };
    }),
    largeurVue: innerWidth,
    debordement: document.documentElement.scrollWidth - innerWidth,
  };
})()`;

const ENTREES = [
  ["bouton-contexte", "contexte"], ["bouton-mcp", "mcp"], ["bouton-equipes", "equipes"],
  ["bouton-agents", "agents"], ["bouton-appairer", "appairage"], ["bouton-fournisseurs", "fournisseurs"],
];

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  const touche = async (key, code, keyCode) => {
    await s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode });
    await s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
  };

  for (const [largeur, hauteur] of [[1280, 800], [1920, 1080], [2560, 1300]]) {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: 1, mobile: false });
    await s("Page.navigate", { url });
    await attendre(1500);
    emettre({ scenario: `${largeur}:defaut`, ...(await evaluer(DISPOSITION)) });
  }

  // Chaque entrée de Configuration ouvre son module en tiroir temporaire, qui se
  // referme par Échap, sans toucher la disposition.
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);
  const avant = JSON.stringify((await evaluer(DISPOSITION)).colonnes.map((c) => c.modules));
  for (const [bouton, panneau] of ENTREES) {
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await attendre(150);
    await evaluer(`document.getElementById(${JSON.stringify(bouton)}).click()`);
    await attendre(800);
    const ouvert = await evaluer(`(() => { const p = document.getElementById(${JSON.stringify(panneau)}); const r = p.getBoundingClientRect(); return { vu: r.height > 0 && getComputedStyle(p).display !== "none", dansLeTiroir: !!p.closest("#tiroirs"), auDessus: r.left > innerWidth / 2 - 1, texte: p.textContent.trim().slice(0, 400) }; })()`);
    const pendant = JSON.stringify((await evaluer(DISPOSITION)).colonnes.map((c) => c.modules));
    await evaluer(`document.body.focus()`);
    await touche("Escape", "Escape", 27);
    await attendre(300);
    const ferme = await evaluer(`getComputedStyle(document.getElementById(${JSON.stringify(panneau)})).display === "none"`);
    const apres = JSON.stringify((await evaluer(DISPOSITION)).colonnes.map((c) => c.modules));
    emettre({ scenario: `tiroir:${panneau}`, ouvert, ferme, dispositionIntacte: pendant === avant && apres === avant });
  }

  // Constat 1 de la relecture : Échap referme le menu Configuration sans
  // emporter le tiroir. Le focus est DANS le menu — son gestionnaire agit le
  // premier — et l'événement ne doit pas remonter au document.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(150);
  await evaluer(`document.getElementById("bouton-mcp").click()`);
  await attendre(800);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(150);
  const avantEchap = await evaluer(`(() => ({ menuOuvert: !document.getElementById("menu-configuration").hidden, focus: document.activeElement ? document.activeElement.id : "", mcpVisible: getComputedStyle(document.getElementById("mcp")).display !== "none" }))()`);
  await touche("Escape", "Escape", 27);
  await attendre(300);
  const apresEchap = await evaluer(`(() => { const p = document.getElementById("mcp"); return { menuFirme: document.getElementById("menu-configuration").hidden, mcpVisible: getComputedStyle(p).display !== "none", tiroirOuvert: document.getElementById("tiroirs").classList.contains("ouvert") }; })()`);
  emettre({ scenario: "echap-menu", avant: avantEchap, apres: apresEchap });

  // Constat 2 de la relecture : le ✕ range le terminal quand il est seul
  // ouvert — sans tuer son shell — et Échap tapé dans la saisie du terminal
  // appartient au shell, pas au tiroir.
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(300);
  await evaluer(`document.getElementById("bouton-terminal").click()`);
  await attendre(1200);
  const terminalOuvert = await evaluer(`(() => { const p = document.getElementById("terminal"); return { visible: getComputedStyle(p).display !== "none", tiroirOuvert: document.getElementById("tiroirs").classList.contains("ouvert") }; })()`);
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(300);
  const apresCroix = await evaluer(`(() => { const p = document.getElementById("terminal"); return { visible: getComputedStyle(p).display !== "none", tiroirOuvert: document.getElementById("tiroirs").classList.contains("ouvert") }; })()`);
  await evaluer(`document.getElementById("bouton-terminal").click()`);
  await attendre(1200);
  await evaluer(`document.getElementById("terminal-saisie") && document.getElementById("terminal-saisie").focus()`);
  await touche("Escape", "Escape", 27);
  await attendre(300);
  const apresEchapTerminal = await evaluer(`(() => { const p = document.getElementById("terminal"); return { visible: getComputedStyle(p).display !== "none" }; })()`);
  emettre({ scenario: "terminal", ouvert: terminalOuvert, croix: apresCroix, echap: apresEchapTerminal });

  // Un module de test, déclaré **une seule fois**, et deux modules longs dans une
  // même colonne : ils se partagent la hauteur à parts égales, chacun défile.
  await evaluer(`(() => {
    const faire = (id, titre) => {
      const el = document.createElement("div");
      el.id = id; el.className = "panel";
      el.innerHTML = '<div class="panel-head">' + titre + '</div><div class="panel-body">' + "ligne<br>".repeat(200) + "</div>";
      el.style.display = "none";
      document.getElementById("tiroirs").appendChild(el);
      obsiaModules.declarer({ id, titre, element: id, entree: true, charger: () => undefined });
    };
    faire("essai", "Essai");
    faire("essai-2", "Essai 2");
  })()`);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(150);
  const entrees = await evaluer(`[...document.querySelectorAll("#menu-configuration button")].map((b) => b.textContent.trim())`);
  await touche("Escape", "Escape", 27);
  await evaluer(`obsiaModules.appliquer({ preset: "deux-fil-large", colonnes: [["conversations", "essai", "essai-2"], ["fil"]] })`);
  await attendre(500);
  const partage = await evaluer(`(() => {
    const a = document.getElementById("panneau-gauche").getBoundingClientRect();
    const e = document.getElementById("essai");
    const e2 = document.getElementById("essai-2");
    const b = e.getBoundingClientRect();
    const b2 = e2.getBoundingClientRect();
    return { hautConv: Math.round(a.height), hautEssai: Math.round(b.height), hautEssai2: Math.round(b2.height),
      essaiDefile: e.scrollHeight > e.clientHeight && getComputedStyle(e).overflowY !== "hidden",
      essai2Defile: e2.scrollHeight > e2.clientHeight && getComputedStyle(e2).overflowY !== "hidden",
      memeColonne: e.parentElement === document.getElementById("panneau-gauche").parentElement && e2.parentElement === e.parentElement };
  })()`);
  emettre({ scenario: "module-declare", entrees, ...partage, ...(await evaluer(DISPOSITION)) });

  // Téléphone : un module à la fois.
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await s("Page.navigate", { url });
  await attendre(1500);
  const telephone = await evaluer(`(() => {
    const fil = document.getElementById("module-fil").getBoundingClientRect();
    const saisie = document.getElementById("instruction").getBoundingClientRect();
    return { filLargeur: Math.round(fil.width), filVisible: fil.height > 0, saisieVisible: saisie.bottom <= innerHeight && saisie.top >= 0,
      debordement: document.documentElement.scrollWidth - innerWidth, conversationsCachees: document.getElementById("panneau-gauche").getBoundingClientRect().width === 0 };
  })()`);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(150);
  await evaluer(`document.getElementById("bouton-mcp").click()`);
  await attendre(800);
  const mcp = await evaluer(`(() => { const p = document.getElementById("mcp"); return { vu: p.getBoundingClientRect().height > 0, dansLeTiroir: !!p.closest("#tiroirs") }; })()`);
  emettre({ scenario: "390", ...telephone, mcp });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
