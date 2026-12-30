// Phase 20, tranche C2 — le menu Apparence, dans un vrai Chromium. Ne juge
// rien : une ligne JSON par état, `test_menu_apparence_page.py` compare.
//
// Usage : node tests/phase20c2.mjs <url avec jeton>

import fs from "node:fs";
import path from "node:path";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
// Le source de coque.js, à réécrire au vol dans le scénario 11c.
const coqueRetarde = () => path.resolve(import.meta.dirname, "..", "obsia_ui", "static", "coque.js");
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
  // Le fil doit atterrir dans la colonne la plus large du preset (relecture #84,
  // F1 : avant, aucune assertion ne regardait dans quelle colonne le fil posait).
  const largeurs1280 = {};
  const colonneDuFil = {};
  for (const preset of ["deux-fil-large", "trois-fil-centre", "trois-egales", "quatre-egales", "une-colonne-fil-seul"]) {
    await evaluer(`obsiaModules.appliquerPreset(${JSON.stringify(preset)})`);
    await attendre(300);
    const mesure = await evaluer(`(() => {
      const cols = [...document.querySelectorAll("#disposition > .colonne")];
      const fil = document.getElementById("module-fil");
      const colonneFil = fil && fil.closest(".colonne");
      return {
        largeurs: cols.map((c) => Math.round(c.getBoundingClientRect().width)),
        colonneFil: colonneFil ? colonneFil.dataset.colonne : null,
      };
    })()`);
    largeurs1280[preset] = mesure.largeurs;
    colonneDuFil[preset] = mesure.colonneFil;
  }
  emettre({ scenario: "largeurs-1280", largeurs: largeurs1280, colonneDuFil });

  // 2b. Transition « une colonne, le fil seul » → « deux colonnes, fil large » :
  // le fil doit atterrir dans la colonne large (3fr), pas dans l'étroite (1fr)
  // (relecture #84, S1 : c'est exactement ce que la troncature cassait).
  await evaluer(`obsiaModules.appliquerPreset("une-colonne-fil-seul")`);
  await attendre(300);
  await evaluer(`obsiaModules.appliquerPreset("deux-fil-large")`);
  await attendre(300);
  emettre({ scenario: "transition-s1", ...(await evaluer(`(() => {
    const cols = [...document.querySelectorAll("#disposition > .colonne")];
    const fil = document.getElementById("module-fil");
    const colonneFil = fil && fil.closest(".colonne");
    return {
      colonneFil: colonneFil ? colonneFil.dataset.colonne : null,
      largeurColonneFil: colonneFil ? Math.round(colonneFil.getBoundingClientRect().width) : null,
      largeurs: cols.map((c) => Math.round(c.getBoundingClientRect().width)),
    };
  })()`)) });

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
  await evaluer(`obsiaModules.placer("fournisseurs", 2, 0)`);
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
      // US-70 (phase 24, tranche E4) : le module Conversations est obligatoire —
      // il reste dans la colonne avec le fil (il peut être rétracté avec ▾).
      conversationsDansColonne: !!gauche && !!(gauche.parentElement && gauche.parentElement.classList.contains("colonne")),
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

  // 11. Le panneau Apparence porte les contrôles de placement (relecture #84, M2) :
  // par colonne, les modules placés avec ◀ ▶ ✕, et les modules au tiroir avec
  // un bouton « Placer » par colonne. Échap ferme le panneau (F10).
  await evaluer(`obsiaModules.appliquerPreset("trois-egales")`);
  await attendre(300);
  // MCP au tiroir pour éprouver les boutons « Placer » : le retirer s'il est
  // placé, ignorer le refus s'il ne l'est pas (relecture #84, F8).
  await evaluer(`obsiaModules.retirer("mcp").catch(() => {})`);
  await attendre(300);
  await ouvrirMenu();
  await evaluer(`document.getElementById("bouton-apparence").click()`);
  await attendre(300);
  // Menu Apparence lisible, tranche 2 (2026-12-10) : les jetons « Colonne N »,
  // ◀ ▶ ✕ et « → N » du tiroir sont remplacés par un choix « Où l'afficher »
  // par panneau. Ce scénario mesure la même chose sur la nouvelle forme : la
  // liste, le fil non masquable, un panneau placé déplaçable, un panneau
  // masqué plaçable dans chaque colonne.
  emettre({ scenario: "controles-placement", ...(await evaluer(`(() => {
    const menu = document.getElementById("menu-apparence");
    const liste = document.getElementById("liste-placement");
    const lignes = liste ? [...liste.querySelectorAll(".ligne-placement")] : [];
    const choix = (id) => document.getElementById("placement-" + id);
    const valeurs = (id) => choix(id) ? [...choix(id).options].map((o) => o.value) : [];
    return {
      menuOuvert: !menu.hidden,
      listePresente: !!liste,
      nbLignes: lignes.length,
      // Le fil a son choix, sans « Masqué » (il ne se retire jamais).
      choixFil: !!choix("fil"),
      filSansMasque: !!choix("fil") && !valeurs("fil").includes("masque"),
      // Un panneau placé se déplace : son choix offre les autres colonnes.
      placeDeplacable: valeurs("conversations").filter((v) => v !== "masque").length === 3,
      // MCP, retiré, est « Masqué », et plaçable dans chacune des 3 colonnes.
      mcpMasque: !!choix("mcp") && choix("mcp").value === "masque",
      colonnesPourMcp: valeurs("mcp").filter((v) => v !== "masque").length,
      // Les colonnes se nomment par leur place, pas par un numéro.
      nomsColonnes: choix("mcp") ? [...choix("mcp").options].map((o) => o.textContent) : [],
    };
  })()`)) });

  // 11b. Échap ferme le panneau Apparence (relecture #84, F10).
  emettre({ scenario: "echap-ferme", ...(await evaluer(`(() => {
    const menu = document.getElementById("menu-apparence");
    const entree = document.getElementById("bouton-apparence");
    const avant = !menu.hidden;
    entree.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    const apresBouton = !menu.hidden;
    // Le panneau étant fermé, on le rouvre et on essaie Échap depuis l'intérieur.
    if (!avant) return { ouvertAvant: avant, fermeParEchap: null };
    return { ouvertAvant: avant, fermeParEchap: !apresBouton };
  })()`)) });
  // Échap depuis l'intérieur du panneau.
  await evaluer(`document.getElementById("bouton-apparence").click()`);
  await attendre(200);
  emettre({ scenario: "echap-interieur", ...(await evaluer(`(() => {
    const menu = document.getElementById("menu-apparence");
    const ouvertAvant = !menu.hidden;
    const premier = menu.querySelector("button");
    premier.focus();
    premier.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    // fermeParEchap = le panneau est fermé (hidden), pas l'inverse.
    return { ouvertAvant, fermeParEchap: menu.hidden };
  })()`)) });

  // 11c. Le preset courant est coché au chargement (relecture #84, F9), et la
  // preuve est déterministe (enquête du filet, 2026-11-13) : la ligne de
  // coque.js qui applique la disposition par défaut au démarrage est réécrite
  // au vol en une fonction retardée, appelée APRÈS que la disposition de la
  // conversation a été relue et affichée — l'ordre inversé que la charge fait
  // apparaître en passe complète. Sans garde dans coque.js, la coche (posée
  // par la relecture de session) et la disposition affichée divergent : c'est
  // le rouge attendu. Retarder n'est pas espérer : le harnais guette
  // l'application de session, aucun chronomètre ne décide.
  await evaluer(`obsiaModules.appliquerPreset("quatre-egales")`);
  await attendre(300);
  const sourceCoque = fs.readFileSync(coqueRetarde(), "utf8");
  const lignes = sourceCoque.split("\n");
  const iLigne = lignes.findIndex((l) => l.includes("appliquerDisposition(DISPOSITION_PAR_DEFAUT);"));
  let retardPose = iLigne !== -1;
  if (retardPose) {
    lignes[iLigne] = "window.__coqueDemarrageRetarde = () => {" + lignes[iLigne].trim() + "};";
  }
  let requeteCoque = null;
  navigateur.surEvenement((m) => {
    if (m.method === "Fetch.requestPaused" && m.params && /\/coque\.js(\?|$)/.test(m.params.request.url)) {
      requeteCoque = m.params.requestId;
    }
  });
  await s("Fetch.enable", { patterns: [{ urlPattern: "*coque.js", requestStage: "Request" }] });
  await s("Page.navigate", { url });
  for (let i = 0; i < 100 && !requeteCoque; i++) await attendre(50); // jamais vu plus d'une seconde
  if (requeteCoque) {
    await s("Fetch.fulfillRequest", {
      requestId: requeteCoque, responseCode: 200,
      responseHeaders: [{ name: "Content-Type", value: "application/javascript" }],
      body: Buffer.from(lignes.join("\n")).toString("base64"),
    });
  } else {
    // Le harnais n'a pas vu coque.js : aucune inversion possible, dit-le au lieu
    // de laisser le scénario mesurer une page ordinaire sous une étiquette qui mentirait.
    retardPose = false;
    await s("Fetch.disable");
    await s("Page.navigate", { url });
    await attendre(1500);
  }
  if (retardPose) {
    // Guette la session appliquée (quatre-egales) : condition, pas chronomètre.
    for (let i = 0; i < 200; i++) {
      const lu = await evaluer(`(() => ({
        retard: typeof window.__coqueDemarrageRetarde,
        preset: (typeof obsiaModules !== "undefined" && obsiaModules.presetCourant) ? obsiaModules.presetCourant() : null,
      }))()`).catch(() => null);
      if (lu && lu.retard === "function" && lu.preset === "quatre-egales") break;
      await attendre(100);
    }
    await evaluer(`window.__coqueDemarrageRetarde()`);
    await attendre(200);
    await s("Fetch.disable");
  }
  emettre({ scenario: "coche-au-chargement", retardPose, ...(await evaluer(`(() => {
    const menu = document.getElementById("menu-apparence");
    const coche = menu ? [...menu.querySelectorAll("[data-preset]")].find((b) => b.getAttribute("aria-pressed") === "true") : null;
    return {
      presetCoche: coche ? coche.dataset.preset : null,
      presetCourant: obsiaModules.presetCourant(),
    };
  })()`)) });

  // 11c bis. `equipes.js` arrive après la disposition enregistrée (CI de la #385,
  // 2026-12-28) : l'application s'interrompait à mi-chemin et rien ne la reprenait.
  // Le script est retenu jusqu'à ce que la disposition soit posée : une condition,
  // pas un chronomètre.
  let requeteEquipes = null;
  navigateur.surEvenement((m) => {
    if (m.method === "Fetch.requestPaused" && /\/equipes\.js(\?|$)/.test(m.params.request.url)) requeteEquipes = m.params.requestId;
  });
  await s("Fetch.enable", { patterns: [{ urlPattern: "*equipes.js", requestStage: "Request" }] });
  await s("Page.navigate", { url });
  let poseeAvant = false;
  for (let i = 0; i < 200 && !poseeAvant; i++) {
    poseeAvant = !!requeteEquipes && await evaluer(`typeof appliquerEtatFichierOuvert === "undefined"
      && typeof obsiaModules !== "undefined" && obsiaModules.presetCourant() === "quatre-egales"`).catch(() => false);
    if (!poseeAvant) await attendre(50);
  }
  if (requeteEquipes) await s("Fetch.continueRequest", { requestId: requeteEquipes });
  for (let i = 0; i < 200 && !(await evaluer(`document.readyState === "complete"`).catch(() => false)); i++) await attendre(50);
  await s("Fetch.disable");
  emettre({ scenario: "equipes-en-retard", poseeAvant, ...(await evaluer(`(() => {
    const coche = [...document.querySelectorAll("#menu-apparence [data-preset]")].find((b) => b.getAttribute("aria-pressed") === "true");
    return { presetCoche: coche ? coche.dataset.preset : null, presetCourant: obsiaModules.presetCourant() };
  })()`)) });

  // 11d. Un échec de persistance se dit (relecture #84, M3) : on fait échouer
  // le POST /disposition (fetch simulé en 500), un clic de preset change l'écran
  // mais la zone de refus porte un message — avant, le rejet était ignoré.
  emettre({ scenario: "echec-persistance", ...(await evaluer(`(async () => {
    const fetchReel = window.fetch;
    window.fetch = async (chemin, opts) => {
      if (String(chemin).startsWith("/disposition") && opts && opts.method === "POST") {
        return new Response(JSON.stringify({ erreur: "Le fichier de disposition ne se lit pas." }), { status: 500, headers: { "Content-Type": "application/json" } });
      }
      return fetchReel(chemin, opts);
    };
    const zone = document.getElementById("refus");
    zone.textContent = "";
    zone.style.display = "none";
    let annonce = false;
    await new Promise((res) => {
      const observer = new MutationObserver(() => {
        if (zone.textContent && zone.style.display === "block") { annonce = true; observer.disconnect(); res(); }
      });
      observer.observe(zone, { childList: true, characterData: true, attributes: true, subtree: true });
      // Le clic du bouton de preset passe par « tenter » : le refus est annoncé.
      const b = document.querySelector('#menu-apparence [data-preset="trois-egales"]');
      if (b) b.click();
      setTimeout(res, 1500);
    });
    window.fetch = fetchReel;
    return { annonce, message: zone.textContent };
  })()`)) });

  // 11e. Réduire le nombre de colonnes dit quels modules partent au tiroir
  // (relecture #84, M4) : quatre-egales avec fournisseurs en colonne 4, puis trois-egales.
  // Le message est annoncé après le POST (relecture #84, 2e passe, M4-bis) :
  // on le relit 300 ms après son apparition pour prouver qu'il tient.
  await evaluer(`obsiaModules.appliquerPreset("quatre-egales")`);
  await attendre(300);
  await evaluer(`obsiaModules.placer("fournisseurs", 3, 0)`);
  await attendre(300);
  emettre({ scenario: "modules-au-tiroir", ...(await evaluer(`(async () => {
    const zone = document.getElementById("refus");
    zone.textContent = "";
    zone.style.display = "none";
    let annonce = false;
    await new Promise((res) => {
      const observer = new MutationObserver(() => {
        if (zone.textContent && zone.style.display === "block") { annonce = true; observer.disconnect(); res(); }
      });
      observer.observe(zone, { childList: true, characterData: true, attributes: true, subtree: true });
      const b = document.querySelector('#menu-apparence [data-preset="trois-egales"]');
      if (b) b.click();
      setTimeout(res, 1500);
    });
    // Relit après le POST : le message doit tenir, pas être un clignotement.
    await new Promise((res) => setTimeout(res, 300));
    const fournisseurs = document.getElementById("fournisseurs");
    return {
      annonce,
      message: zone.textContent,
      messageTient: zone.textContent.length > 0 && zone.style.display === "block",
      fournisseursAuTiroir: !!fournisseurs && !!fournisseurs.closest("#tiroirs"),
    };
  })()`)) });

  // 11f. « Une colonne, le fil seul » annonce un choix, pas un manque de colonnes
  // (relecture #84, 2e passe, N2-bis : avant, le message disait « n'a pas assez
  // de colonnes », ce qui invitait à réparer un preset qui fait ce qu'il dit).
  // US-70 (phase 24, tranche E4) : « conversations » est obligatoire et reste
  // dans le preset « une-colonne-fil-seul » — pour éprouver l'annonce du tiroir,
  // on place d'abord un module retirable (MCP) en colonne 2.
  await evaluer(`obsiaModules.appliquerPreset("trois-egales")`);
  await attendre(300);
  await evaluer(`obsiaModules.placer("mcp", 2, 0).catch(() => {})`);
  await attendre(300);
  emettre({ scenario: "fil-seul-annonce", ...(await evaluer(`(async () => {
    const zone = document.getElementById("refus");
    zone.textContent = "";
    zone.style.display = "none";
    let annonce = false;
    await new Promise((res) => {
      const observer = new MutationObserver(() => {
        if (zone.textContent && zone.style.display === "block") { annonce = true; observer.disconnect(); res(); }
      });
      observer.observe(zone, { childList: true, characterData: true, attributes: true, subtree: true });
      const b = document.querySelector('#menu-apparence [data-preset="une-colonne-fil-seul"]');
      if (b) b.click();
      setTimeout(res, 1500);
    });
    await new Promise((res) => setTimeout(res, 300));
    return { annonce, message: zone.textContent, messageTient: zone.textContent.length > 0 && zone.style.display === "block" };
  })()`)) });

  // 11g. Les contrôles de placement sont cliqués pour de vrai (relecture #84,
  // 2e passe, N4-bis : avant, aucun test ne cliquait un ◀ / ▶ / ✕ — un câblage
  // inversé passait les 43 suites). On place MCP (un module retirable, pas
  // « conversations » qui ne va jamais au tiroir), on ouvre le panneau, on
  // clique ▶, on vérifie la colonne et le focus ; on clique ✕, on vérifie le
  // tiroir. Le focus doit suivre le geste (N1-bis). Les flèches ↑ ↓ sont
  // frappées pour de vrai (relecture #84, 3e passe : la navigation clavier
  // était la seule promesse non éprouvée).
  await evaluer(`obsiaModules.appliquerPreset("trois-egales")`);
  await attendre(300);
  await evaluer(`obsiaModules.placer("mcp", 0, 1)`);
  await attendre(300);
  await ouvrirMenu();
  await evaluer(`document.getElementById("bouton-apparence").click()`);
  await attendre(300);
  emettre({ scenario: "clics-placement", ...(await evaluer(`(async () => {
    const liste = document.getElementById("liste-placement");
    const menu = document.getElementById("menu-apparence");
    // Le menu Configuration est fermé quand Apparence s'ouvre (N7-bis).
    const menuConfigFerme = document.getElementById("menu-configuration").hidden;
    // --- Navigation au clavier : ArrowDown/ArrowUp déplacent le focus, avec
    // comparaison d'indices (relecture #84, 4e passe : « différent » ne prouvait
    // rien — un gestionnaire inversé passait, et ArrowUp ne pouvait pas échouer).
    // Les choix « Où l'afficher » font partie du parcours (tranche 2,
    // 2026-12-10) ; seuls comptent les contrôles rendus.
    const boutonsVisibles = () => [...menu.querySelectorAll("button, select")].filter((b) => b.getClientRects().length > 0);
    const indiceFocus = () => boutonsVisibles().indexOf(document.activeElement);
    // On part du 2e bouton : ArrowDown doit donner le 3e, ArrowUp revenir au 2e.
    const boutons = boutonsVisibles();
    if (boutons.length < 3) return { menuConfigFerme, flecheBas: false, flecheHaut: false, clicDroite: false };
    boutons[1].focus();
    menu.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    const flecheBas = indiceFocus() === 2;
    menu.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowUp", bubbles: true }));
    const flecheHaut = indiceFocus() === 1;
    // Enroulement : depuis le dernier bouton, ArrowDown boucle au premier.
    boutons[boutons.length - 1].focus();
    menu.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    const boucle = indiceFocus() === 0;
    // --- Choix réel « une colonne à droite » (tranche 2, 2026-12-10 : le
    // choix « Où l'afficher » remplace le bouton ▶ ; même mesure).
    const choixMcp = document.getElementById("placement-mcp");
    if (!choixMcp) return { menuConfigFerme, flecheBas, flecheHaut, boucle, clicDroite: false };
    const colonneAvant = choixMcp.value;
    choixMcp.focus();
    choixMcp.value = String(Number(colonneAvant) + 1);
    choixMcp.dispatchEvent(new Event("change", { bubbles: true }));
    await new Promise((res) => setTimeout(res, 500));
    // Le module a changé de colonne. On cherche dans #disposition : le menu
    // Apparence porte aussi des data-module (les lignes), il ne faut pas les
    // confondre avec les panneaux placés.
    const el = document.querySelector('#disposition [data-module="mcp"]');
    const colonneApres = el && el.closest(".colonne") ? el.closest(".colonne").dataset.colonne : null;
    // Le focus est resté dans le panneau, sur le choix du même module.
    const focusTenu = !!document.activeElement && document.activeElement.dataset.placement === "mcp";
    // Le déplacement est enregistré : GET /disposition le confirme. On passe
    // par « appel » (qui porte le jeton), pas par un fetch brut (401 sans).
    const rep = await appel("GET", "/disposition");
    const persiste = (rep.colonnes || []).some((c) => c.includes("mcp"))
      && (rep.colonnes || []).findIndex((c) => c.includes("mcp")) === Number(colonneApres);
    // Le déplacement est d'exactement une colonne (relecture #84, 3e passe :
    // un ▶ câblé sur i+2 passait toutes les assertions).
    const uneColonne = colonneApres !== null && Number(colonneApres) === Number(colonneAvant) + 1;
    // --- Choix réel « Masqué » : retirer le module, vérifier le tiroir ET la
    // persistance (remplace le clic sur ✕).
    const choixApres = document.getElementById("placement-mcp");
    let clicRetirer = false, auTiroir = false, persisteRetrait = false;
    if (choixApres) {
      choixApres.value = "masque";
      choixApres.dispatchEvent(new Event("change", { bubbles: true }));
      await new Promise((res) => setTimeout(res, 500));
      // Le module retiré est au tiroir : hors de #disposition, dans #tiroirs.
      const el2 = document.querySelector('#tiroirs [data-module="mcp"]');
      auTiroir = !!el2;
      // Le retrait est enregistré : GET /disposition ne le contient plus.
      const rep2 = await appel("GET", "/disposition");
      persisteRetrait = !(rep2.colonnes || []).some((c) => c.includes("mcp"));
      clicRetirer = true;
    }
    return {
      menuConfigFerme,
      flecheBas,
      flecheHaut,
      boucle,
      clicDroite: true,
      moduleId: "mcp",
      colonneAvant,
      colonneApres,
      deplacement: colonneApres !== colonneAvant,
      uneColonne,
      focusTenu,
      persiste,
      clicRetirer,
      auTiroir,
      persisteRetrait,
    };
  })()`)) });

  // 11h. En cas d'échec d'enregistrement, l'annonce du tiroir ne doit pas
  // écraser l'avertissement de persistance (relecture #84, 3e passe, M3-bis :
  // le correctif de M4-bis appelait annoncerTiroir dans le .then sans garde,
  // et sur POST refusé le message M3 disparaissait au profit de celui du tiroir).
  await evaluer(`obsiaModules.appliquerPreset("quatre-egales")`);
  await attendre(300);
  await evaluer(`obsiaModules.placer("fournisseurs", 3, 0)`);
  await attendre(300);
  emettre({ scenario: "echec-persistance-tiroir", ...(await evaluer(`(async () => {
    // Précondition : « fournisseurs » doit être en colonne 4 (index 3) avant le clic,
    // sinon auTiroir serait vide et le test ne prouverait rien (relecture #84,
    // 5e passe, FAIBLE-2 : tiroirAbsent était muet si rien n'était au tiroir).
    const avant = await appel("GET", "/disposition");
    const auTiroirAttendu = (avant.colonnes || []).length > 3
      && avant.colonnes[3].includes("fournisseurs");
    const fetchReel = window.fetch;
    window.fetch = async (chemin, opts) => {
      if (String(chemin).startsWith("/disposition") && opts && opts.method === "POST") {
        return new Response(JSON.stringify({ erreur: "Le fichier de disposition ne se lit pas." }), { status: 500, headers: { "Content-Type": "application/json" } });
      }
      return fetchReel(chemin, opts);
    };
    const zone = document.getElementById("refus");
    zone.textContent = "";
    zone.style.display = "none";
    // Clic sur trois-egales : équipes (colonne 4) part au tiroir, ET le POST échoue.
    const b = document.querySelector('#menu-apparence [data-preset="trois-egales"]');
    if (b) b.click();
    // Attendre que le POST ait échoué et que le .then ait tourné.
    await new Promise((res) => setTimeout(res, 800));
    window.fetch = fetchReel;
    const message = zone.textContent;
    return {
      message,
      // La précondition est vraie : le test exerce bien la conjonction.
      auTiroirAttendu,
      // Le message de persistance (M3) doit être là, pas écrasé par le tiroir.
      persistanceDite: message.includes("pas été enregistrée"),
      // Le message du tiroir ne doit PAS apparaître (la garde du .then l'empêche).
      // Il dit « masqué » depuis le 2026-12-10 (menu Apparence lisible).
      tiroirAbsent: !message.includes("masqué"),
      messageTient: message.length > 0 && zone.style.display === "block",
    };
  })()`)) });

  // 11i. Au chargement, un GET /disposition refusé avec un chemin absolu dans
  // la raison ne doit pas montrer ce chemin (relecture #84, 4e passe, N9-bis :
  // le masquage n'existait qu'à l'enregistrement, pas à la lecture).
  emettre({ scenario: "lecture-chemin-masque", ...(await evaluer(`(async () => {
    const fetchReel = window.fetch;
    window.fetch = async (chemin, opts) => {
      if (String(chemin).startsWith("/disposition") && (!opts || !opts.method || opts.method === "GET")) {
        return new Response(JSON.stringify({ erreur: "Le fichier de disposition /home/quelquun/data/disposition.json ne se lit pas (JSONDecodeError)." }), { status: 500, headers: { "Content-Type": "application/json" } });
      }
      return fetchReel(chemin, opts);
    };
    // chargerDisposition est appelé au chargement ; on le rappelle à la main.
    await chargerDisposition();
    await new Promise((res) => setTimeout(res, 300));
    window.fetch = fetchReel;
    const message = document.getElementById("refus").textContent;
    return {
      message,
      cheminMasque: !message.includes("/home/") && !message.includes("/data/"),
      nomPresent: message.includes("disposition.json"),
      annonce: message.length > 0,
    };
  })()`)) });
}

main().then(() => navigateur.fermer()).catch((e) => { console.error(e); navigateur?.fermer(); process.exit(1); });
