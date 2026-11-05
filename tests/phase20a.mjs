// Phase 20, tranche A — le mode simple retiré, dans un vrai Chromium.
// Ne juge rien : une ligne JSON par état, `test_mode_simple_retire.py` compare.
//
// Le cas qui compte : un appareil qui avait retenu « simple » avant la tranche
// doit s'ouvrir normalement — rien de caché, aucune erreur.
//
// Usage : node tests/phase20a.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/phase20a.mjs <url>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });

  // Un appareil qui avait retenu « simple » : on pose la clé avant le chargement.
  await s("Page.navigate", { url });
  await attendre(1200);
  await evaluer(`localStorage.setItem("obsia.mode", "simple")`);
  // Rechargée par l'adresse **avec** son jeton : la page retire le jeton de la
  // barre d'adresse, et un simple « recharger » la redemanderait sans lui (401).
  // Les erreurs sont relevées dès le premier script, avant tout rendu.
  await s("Page.addScriptToEvaluateOnNewDocument", { source: `window.__erreurs = []; window.addEventListener("error", (e) => window.__erreurs.push(String(e.message)));` });
  await s("Page.navigate", { url });
  await attendre(1500);

  const visible = (id) => `(() => { const e = document.getElementById(${JSON.stringify(id)}); return !!e && e.getBoundingClientRect().height > 0 && getComputedStyle(e).display !== "none"; })()`;
  emettre({ scenario: "ouverture-apres-simple",
    bascule: await evaluer(`!!document.getElementById("mode-simple") || !!document.getElementById("mode-complet")`),
    modeSurLeDocument: await evaluer(`document.body.hasAttribute("data-mode")`),
    panneauGauche: await evaluer(visible("panneau-gauche")),
    // US-85 : le menu des conversations est parti ; le renommage, lui, ne se
    // fait plus que par le crayon d'une ligne (tranche UX du 2026-11-05) — la
    // barre du haut n'en porte plus.
    selecteur: await evaluer(visible("bouton-renommer")),
    jauge: await evaluer(visible("jauge")),
    raz: await evaluer(visible("bouton-reinitialiser")),
    erreurs: await evaluer(`window.__erreurs || []`),
    texte: await evaluer(`document.body.innerText.includes("Simple")`),
  });

  // La section Contexte garde le seuil, et lui seul.
  await evaluer(`document.getElementById("bouton-contexte").click()`);
  await attendre(400);
  emettre({ scenario: "contexte",
    ouvert: await evaluer(`document.getElementById("contexte").offsetHeight > 0`),
    seuil: await evaluer(`document.getElementById("contexte").contains(document.getElementById("seuil"))`),
    boutons: await evaluer(`[...document.querySelectorAll("#contexte button")].map((b) => b.id)`),
  });

  // Le menu Configuration montre toutes ses entrées : rien n'y est plus masqué.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  emettre({ scenario: "menu",
    entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.textContent.trim())`) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
