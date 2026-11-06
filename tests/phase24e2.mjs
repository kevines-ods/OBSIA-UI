// Phase 24, tranche E2 — le panneau Agents se restructure (US-66, US-67),
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_panneau_agents_page.py` compare.
//
// Usage : node tests/phase24e2.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase24e2.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Créer deux versions via l'API (outil openai_compat : toujours connu, aucun
  // serveur externe à simuler).
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const v1 = await appel("POST", "/versions", {
      nom: "assistant (un)", agent: "assistant", outil: "openai_compat", modele: "", ecrire: false,
    });
    const v2 = await appel("POST", "/versions", {
      nom: "assistant (deux)", agent: "assistant", outil: "openai_compat", modele: "", ecrire: false,
    });
    return { v1: v1.id, v2: v2.id };
  })()`);
  emettre({ scenario: "versions-creees", ...cree });

  // Ouvrir le panneau Agents (menu Configuration → entrée Agents).
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1500);

  const visible = (sel) => `(() => {
    const e = document.querySelector(${JSON.stringify(sel)});
    return !!e && getComputedStyle(e).display !== "none" && e.getBoundingClientRect().height > 0;
  })()`;

  // 1. État initial : le bouton « Créer une version d'agent » est là, le
  //    formulaire est replié, la liste montre les versions, le bouton
  //    « Version par défaut ▾ » est là.
  emettre({
    scenario: "initial",
    boutonDeplier: await evaluer(`(() => {
      const b = document.getElementById("bouton-creer-version-deplier");
      return {
        existe: !!b,
        visible: !!b && getComputedStyle(b).display !== "none" && b.getBoundingClientRect().height > 0,
        texte: b ? b.textContent.trim() : null,
        ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
      };
    })()`),
    formulaireVisible: await evaluer(visible("#formulaire-version")),
    listeNoms: await evaluer(`[...document.querySelectorAll("#liste-versions [data-ouvrir-version]")].map((b) => b.textContent.trim())`),
    listeTexte: await evaluer(`document.getElementById("liste-versions").innerText`),
    // La liste ne montre que les noms : aucun détail (agent · outil · modèle),
    // aucun réglage (effort, MCP) dans la liste.
    listeSelects: await evaluer(`document.querySelectorAll("#liste-versions select").length`),
    listeCases: await evaluer(`document.querySelectorAll("#liste-versions input[type=checkbox]").length`),
    listeBoutonsGeste: await evaluer(`[...document.querySelectorAll("#liste-versions button")].filter((b) => !b.dataset.ouvrirVersion && !b.dataset.groupeAgent).map((b) => b.textContent.trim())`),
    boutonDefaut: await evaluer(`(() => {
      const b = document.getElementById("bouton-version-defaut");
      return {
        existe: !!b,
        visible: !!b && getComputedStyle(b).display !== "none" && b.getBoundingClientRect().height > 0,
        texte: b ? b.textContent.trim() : null,
        ariaExpanded: b ? b.getAttribute("aria-expanded") : null,
      };
    })()`),
    menuDefautVisible: await evaluer(visible("#menu-version-defaut")),
    // L'ancien sélecteur <select id="version-defaut"> ne doit plus exister.
    selectDefautReste: await evaluer(`!!document.getElementById("version-defaut")`),
  });

  // 2. Le bouton déplie le formulaire de création.
  await evaluer(`document.getElementById("bouton-creer-version-deplier").click()`);
  await attendre(300);
  emettre({
    scenario: "deplie",
    formulaireVisible: await evaluer(visible("#formulaire-version")),
    ariaExpanded: await evaluer(`document.getElementById("bouton-creer-version-deplier").getAttribute("aria-expanded")`),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
    boutonTexte: await evaluer(`document.getElementById("bouton-creer-version").textContent.trim()`),
    supprimerVisible: await evaluer(visible("#bouton-supprimer-version")),
    annulerVisible: await evaluer(visible("#bouton-annuler-version")),
    // En création : pas de réglage effort ni MCP (ils se règlent en édition).
    effortVisible: await evaluer(visible("#bloc-version-effort")),
    mcpVisible: await evaluer(visible("#bloc-version-mcp")),
  });

  // 3. Un second clic replie le formulaire.
  await evaluer(`document.getElementById("bouton-creer-version-deplier").click()`);
  await attendre(300);
  emettre({
    scenario: "replie",
    formulaireVisible: await evaluer(visible("#formulaire-version")),
    ariaExpanded: await evaluer(`document.getElementById("bouton-creer-version-deplier").getAttribute("aria-expanded")`),
  });

  // 4. Un clic sur un nom de la liste ouvre son édition, pré-remplie.
  await evaluer(`document.querySelector('#liste-versions [data-ouvrir-version="${cree.v1}"]').click()`);
  // L'ouverture d'édition sonde les modèles de l'outil (requête réseau) avant
  // de déplier le formulaire : on attend qu'il soit visible, pas un délai fixe.
  for (let i = 0; i < 40; i += 1) {
    if (await evaluer(`!document.getElementById("formulaire-version").hidden`)) break;
    await attendre(100);
  }
  emettre({
    scenario: "edition",
    formulaireVisible: await evaluer(visible("#formulaire-version")),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
    nom: await evaluer(`document.getElementById("version-nom").value`),
    agent: await evaluer(`document.getElementById("version-agent").value`),
    outil: await evaluer(`document.getElementById("version-outil").value`),
    boutonTexte: await evaluer(`document.getElementById("bouton-creer-version").textContent.trim()`),
    supprimerVisible: await evaluer(visible("#bouton-supprimer-version")),
    annulerVisible: await evaluer(visible("#bouton-annuler-version")),
    effortVisible: await evaluer(visible("#bloc-version-effort")),
    effortValeur: await evaluer(`document.getElementById("version-effort").value`),
    mcpVisible: await evaluer(visible("#bloc-version-mcp")),
    // Le bouton « Créer une version d'agent » garde son rôle : replié, le
    // formulaire d'édition ouvert ne le ré-affiche pas comme « créer ».
    deplierAria: await evaluer(`document.getElementById("bouton-creer-version-deplier").getAttribute("aria-expanded")`),
  });

  // 5. « Annuler » referme le formulaire d'édition.
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  await attendre(300);
  emettre({
    scenario: "annule",
    formulaireVisible: await evaluer(visible("#formulaire-version")),
    // Le marqueur d'édition ne survit pas à la fermeture : rouvrir montre une
    // création, pas l'édition d'une version encore marquée (relecture #91, R3).
    marqueurEfface: await evaluer(`!("versionEdition" in document.getElementById("formulaire-version").dataset)`),
  });

  // 6. Le bouton « Version par défaut ▾ » ouvre le sous-menu, qui liste les
  //    versions (et « aucune »).
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  emettre({
    scenario: "menu-ouvert",
    menuVisible: await evaluer(visible("#menu-version-defaut")),
    ariaExpanded: await evaluer(`document.getElementById("bouton-version-defaut").getAttribute("aria-expanded")`),
    entrees: await evaluer(`[...document.querySelectorAll("#menu-version-defaut button")].map((b) => ({ texte: b.textContent.trim(), valeur: b.dataset.versionDefaut ?? null, coche: b.getAttribute("aria-pressed") }))`),
  });

  // 7. Choisir la seconde version : le sous-menu se ferme, la version est
  //    cochée. Le défaut part au serveur (vérifié côté Python).
  await evaluer(`document.querySelector('#menu-version-defaut [data-version-defaut="${cree.v2}"]').click()`);
  // Le choix part au serveur puis revient (POST /versions/defaut, re-rendu du
  // menu) : on attend que la coche soit posée, pas un délai fixe — un délai
  // fixe rougirait sans régression sur une machine lente (relecture #91, FAIBLE 5).
  let coche = null;
  for (let i = 0; i < 40; i += 1) {
    coche = await evaluer(`(() => {
      const b = document.querySelector('#menu-version-defaut [data-version-defaut="${cree.v2}"]');
      return b ? b.getAttribute("aria-pressed") : null;
    })()`);
    if (coche === "true") break;
    await attendre(100);
  }
  if (coche !== "true") throw new Error("la coche n'est jamais arrivée sur la version choisie");
  emettre({
    scenario: "menu-choix",
    menuVisible: await evaluer(visible("#menu-version-defaut")),
    coche,
  });

  // 8. Le sous-menu se rouvre : la coche est restée (l'état vient du serveur).
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  emettre({
    scenario: "menu-reouvert",
    entrees: await evaluer(`[...document.querySelectorAll("#menu-version-defaut button")].map((b) => ({ texte: b.textContent.trim(), valeur: b.dataset.versionDefaut ?? null, coche: b.getAttribute("aria-pressed") }))`),
  });
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);

  // 9. Le clavier du sous-menu : les flèches déplacent le focus entre les
  //    entrées, avec rebouclage dans les deux sens ; Échap referme
  //    (relecture #91, R2 — les branches ArrowDown/ArrowUp n'étaient exercées
  //    par personne).
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  const focusApres = [];
  const focus = () => evaluer(`document.activeElement ? document.activeElement.textContent.trim() : null`);
  await evaluer(`document.querySelector("#menu-version-defaut button").focus()`);
  for (const touche of ["ArrowDown", "ArrowDown", "ArrowDown", "ArrowUp"]) {
    await evaluer(`document.getElementById("menu-version-defaut").dispatchEvent(new KeyboardEvent("keydown", { key: ${JSON.stringify(touche)} }))`);
    focusApres.push(await focus());
  }
  await evaluer(`document.getElementById("menu-version-defaut").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }))`);
  await attendre(100);
  emettre({
    scenario: "menu-clavier",
    focus: focusApres,
    menuVisible: await evaluer(visible("#menu-version-defaut")),
  });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
