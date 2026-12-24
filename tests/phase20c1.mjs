// Phase 20, tranche C1 — le registre complété, dans un vrai Chromium. Ne juge
// rien : une ligne JSON par état, `test_registre_des_modules_page.py` compare.
//
// Usage : node tests/phase20c1.mjs <url avec jeton> <plein|vide>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, coffre] = process.argv.slice(2);
if (!url || !coffre) {
  console.error("usage : node tests/phase20c1.mjs <url> <plein|vide>");
  process.exit(2);
}

// L'état d'un panneau et de son entrée dans Configuration.
const ETAT = (element, entree) => `(() => {
  const p = document.getElementById(${JSON.stringify(element)});
  const e = document.getElementById(${JSON.stringify(entree)});
  const r = p ? p.getBoundingClientRect() : { height: 0 };
  return {
    visible: !!p && r.height > 0 && getComputedStyle(p).display !== "none",
    dansLeTiroir: !!p && !!p.closest("#tiroirs"),
    dansUneColonne: !!p && !!p.parentElement && p.parentElement.classList.contains("colonne"),
    texte: p ? p.textContent.trim().slice(0, 600) : "",
    entree: e ? { pressed: e.getAttribute("aria-pressed"), etat: e.dataset.etat || "", texte: e.textContent.trim(), dansLeMenu: !!e.closest("#menu-configuration") } : null,
    menuOuvert: !document.getElementById("menu-configuration").hidden,
  };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  const touche = async (key, code, keyCode) => {
    await s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode });
    await s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
  };
  const ouvrirMenu = async () => {
    if (await evaluer(`document.getElementById("menu-configuration").hidden`)) {
      await evaluer(`document.getElementById("bouton-configuration").click()`);
      await attendre(150);
    }
  };
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  if (coffre === "vide") {
    await ouvrirMenu();
    await evaluer(`document.getElementById("bouton-agents").click()`);
    await attendre(800);
    emettre({ scenario: "creer-version", ...(await evaluer(`(() => {
      // Tranche E2 (US-66) : c'est le bouton « Créer une version d'agent »
      // qui déplie le formulaire, et c'est lui qui porte l'inactivité.
      const b = document.getElementById("bouton-creer-version-deplier");
      const raison = document.getElementById("version-raison");
      return { desactive: b.disabled === true, raison: raison ? raison.textContent.trim() : "", raisonVisible: !!raison && !raison.hidden && raison.getBoundingClientRect().height > 0 };
    })()`)) });
    return;
  }

  // 1. Le registre refuse une déclaration sans chargeur, et chaque module
  // existant en déclare un.
  emettre({ scenario: "registre", ...(await evaluer(`(() => {
    let refus = "";
    try { obsiaModules.declarer({ id: "sans-chargeur", titre: "Sans chargeur", element: "nulle-part", entree: true }); }
    catch (e) { refus = String(e.message); }
    const entrees = [...document.querySelectorAll("#menu-configuration button")].map((b) => b.textContent.trim());
    return { refus, entreeCreee: entrees.some((t) => t.startsWith("Sans chargeur")), modules: obsiaModules.liste() };
  })()`)) });

  // 2. Le terminal est un module : son entrée est dans Configuration, il s'ouvre
  // en tiroir, son shell répond, et l'écran se rejoue à la réouverture.
  await ouvrirMenu();
  await evaluer(`document.getElementById("bouton-terminal").click()`);
  await attendre(1200);
  const ouvert = await evaluer(ETAT("terminal", "bouton-terminal"));
  await evaluer(`fetch("/terminal/frappe", { method: "POST", headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" }, body: JSON.stringify({ octets: btoa("echo c1-$((20+1))\\r") }) })`);
  await attendre(1500);
  const shell = await evaluer(ETAT("terminal", "bouton-terminal"));
  // Échap tapé dans la saisie du terminal appartient au shell.
  await evaluer(`document.getElementById("terminal-saisie").focus()`);
  await touche("Escape", "Escape", 27);
  await attendre(200);
  const echap = await evaluer(ETAT("terminal", "bouton-terminal"));
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(300);
  const range = await evaluer(ETAT("terminal", "bouton-terminal"));
  // Relecture #74, constat 2 : le ✕ range le terminal **et** coupe son flux,
  // comme l'entrée — trois gestes qui rangent, un seul état.
  const fluxApresCroix = await evaluer(`sourceTerminal === null`);
  await ouvrirMenu();
  await evaluer(`document.getElementById("bouton-terminal").click()`);
  await attendre(1500);
  const rejeu = await evaluer(ETAT("terminal", "bouton-terminal"));
  emettre({ scenario: "terminal", ouvert, shell, echap, range, rejeu, fluxApresCroix,
    barreDuHaut: await evaluer(`!!document.querySelector(".topbar-actions > #bouton-terminal")`) });
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(300);

  // Relecture #74, constat 1 : refermer pendant le chargement — le module ne
  // se rouvre pas quand la réponse arrive, et son flux ne reste pas ouvert.
  await ouvrirMenu();
  await evaluer(`(document.getElementById("bouton-terminal").click(), document.getElementById("bouton-terminal").click())`);
  await attendre(1500);
  emettre({ scenario: "course", ...(await evaluer(ETAT("terminal", "bouton-terminal"))),
    flux: await evaluer(`sourceTerminal === null ? "coupé" : "ouvert"`),
    tiroirOuvert: await evaluer(`document.getElementById("tiroirs").classList.contains("ouvert")`) });

  // Contre-relecture #74, constat A : ouvrir, ranger, rouvrir pendant que le
  // premier chargement est en vol — le dernier geste, une ouverture, l'emporte.
  // Un module d'épreuve dont **le test** décide quand le chargement répond —
  // ni réseau ni horloge (recette du contradicteur, passe finale #74 : sur un
  // vrai module, la première réponse n'arrivait jamais et la course n'existait
  // pas).
  await evaluer(`(() => {
    const d = document.createElement("div");
    d.id = "module-attente"; d.className = "panel"; d.style.display = "none";
    document.getElementById("tiroirs").appendChild(d);
    window.__libere = []; window.__fermes = 0;
    obsiaModules.declarer({
      id: "attente", titre: "Attente", element: "module-attente", entree: true,
      charger: () => new Promise((r) => window.__libere.push(r)),
      fermer: () => { window.__fermes += 1; },
    });
  })()`);
  for (let i = 0; i < 3; i += 1) {  // ouvrir, ranger, rouvrir
    await evaluer(`document.getElementById("bouton-attente").click()`);
    await attendre(100);
  }
  await evaluer(`window.__libere.forEach((r) => r())`);
  await attendre(300);
  emettre({ scenario: "reouverture", ...(await evaluer(`(() => {
    const p = document.getElementById("module-attente");
    return { visible: getComputedStyle(p).display !== "none", fermes: window.__fermes };
  })()`)) });
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(300);

  // Contre-relecture #74, constat B : la disposition place le terminal (et le
  // charge), puis le retire pendant ce chargement — il reste rangé, flux coupé.
  await evaluer(`(() => {
    obsiaModules.appliquer({ preset: "deux-fil-large", colonnes: [["conversations", "terminal"], ["fil"]] });
    // Deux microtâches plus loin : le chargeur est parti, sa réponse pas encore.
    Promise.resolve().then(() => Promise.resolve()).then(() => obsiaModules.appliquer({ preset: "deux-fil-large", colonnes: [["conversations"], ["fil"]] }));
  })()`);
  await attendre(1500);
  emettre({ scenario: "retrait", ...(await evaluer(ETAT("terminal", "bouton-terminal"))),
    flux: await evaluer(`sourceTerminal === null ? "coupé" : "ouvert"`),
    tiroirOuvert: await evaluer(`document.getElementById("tiroirs").classList.contains("ouvert")`) });

  // 3. Un module placé : son contenu est chargé à son arrivée à l'écran, et son
  // entrée dit vrai — ni ouvrir ni fermer.
  await evaluer(`obsiaModules.appliquer({ preset: "deux-fil-large", colonnes: [["conversations", "mcp"], ["fil"]] })`);
  await attendre(1200);
  const place = await evaluer(ETAT("mcp", "bouton-mcp"));
  await ouvrirMenu();
  const placeMenu = await evaluer(ETAT("mcp", "bouton-mcp"));
  await evaluer(`document.getElementById("bouton-mcp").click()`);
  await attendre(400);
  const placeApresClic = await evaluer(ETAT("mcp", "bouton-mcp"));
  // Un module en tiroir, à côté : son entrée bascule, état lisible.
  await ouvrirMenu();
  const tiroirAvant = await evaluer(ETAT("fournisseurs", "bouton-fournisseurs"));
  await evaluer(`document.getElementById("bouton-fournisseurs").click()`);
  await attendre(800);
  await ouvrirMenu();
  const tiroirOuvert = await evaluer(ETAT("fournisseurs", "bouton-fournisseurs"));
  emettre({ scenario: "place", place, placeMenu, placeApresClic, tiroirAvant, tiroirOuvert });
}
main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
