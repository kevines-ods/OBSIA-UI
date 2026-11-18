// Tranche S5 — la vue du relevé du relais, sur la page Sous-agents (Chromium).
// Ne juge rien : une ligne JSON par mesure, test_releve_relais_page.py compare.
//
// Usage : node tests/releve_relais.mjs <url avec jeton> <id de session> <chemin du journal>

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, cheminJournal] = process.argv.slice(2);
let navigateur;

async function mesurer() {
  const { s, evaluer } = navigateur;
  return evaluer(`(() => {
    const panneau = document.getElementById("releve-relais");
    return {
      visible: !!panneau && panneau.getBoundingClientRect().height > 0,
      texte: panneau ? panneau.textContent.replace(/\\s+/g, " ").trim() : "",
      lignes: panneau ? [...panneau.querySelectorAll("[data-cible]")].map((li) => ({
        cible: li.dataset.cible,
        enEvidence: li.className.includes("refus-relais"),
      })) : [],
      refusEnEvidence: panneau ? panneau.querySelectorAll(".refus-relais").length : 0,
      note: document.querySelector(".releve-relais-note")
        ? document.querySelector(".releve-relais-note").textContent.trim()
        : "",
    };
  })()`);
}

async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Sous-agents").click()`);
  await attendre(1500);
  emettre({ scenario: "panneau", ...(await mesurer()) });

  // La conversation existante : son flux SSE vit dans `source` — c'est lui
  // qu'un tour de sous-agent finit par réveiller.
  await evaluer(`document.querySelector('[data-ouvrir-session="${idSession}"]').click()`);
  await attendre(1500);

  // Une connexion de plus dans le journal **après** le premier rendu : la vue
  // doit la montrer à la fin du tour, sans rechargé la page à la main.
  fs.appendFileSync(cheminJournal, JSON.stringify({
    horodatage: "2026-11-17T12:40:00+0100", sous_agent: "semainiere",
    hote: "api.mistral.ai", port: 443, octets_montants: 777, octets_descendants: 888,
    duree_ms: 4000,
  }) + "\n");
  const avant = await mesurer();
  await evaluer(`(() => {
    source.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ type: "tour_termine" }) }));
  })()`);
  await attendre(1200);
  const apres = await mesurer();
  emettre({ scenario: "apres-tour", avant, apres });
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
