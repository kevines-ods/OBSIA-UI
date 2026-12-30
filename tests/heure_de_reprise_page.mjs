// Quotas et relais, tranche R2 (US-97) — l'heure de reprise sous un tour en
// erreur, dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_heure_de_reprise_page.py` compare.
//
// Usage : node tests/heure_de_reprise_page.mjs <url avec jeton> <session,…> [captures]

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, sessions, captures] = process.argv.slice(2);
if (!url || !sessions) {
  console.error("usage : node tests/heure_de_reprise_page.mjs <url> <session,…> [captures]");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer, surEvenement } = navigateur;
  const erreurs = [];
  surEvenement((m) => {
    if (m.method === "Runtime.exceptionThrown") erreurs.push(m.params.exceptionDetails.text);
  });
  await s("Runtime.enable", {});
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);
  for (const id of sessions.split(",")) {
    await evaluer(`choisirSession(${JSON.stringify(id)})`);
    await attendre(1500);
    emettre({ scenario: id, ...(await evaluer(`(() => {
      const limites = [...document.querySelectorAll("#tache .limite-tour")];
      const relais = document.querySelector("#tache .relayer-tour");
      const repli = document.querySelector("#tache details.pli-info");
      return {
        limites: limites.map((e) => e.textContent.trim()),
        horsDuPli: limites.every((e) => !e.closest("details")),
        relais: !!(relais && relais.querySelector('[data-relayer="meme"]')),
        images: document.querySelectorAll("#tache img").length,
      };
    })()`)) });
    if (captures) {
      const { data } = await s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(`${captures}/2026-12-17-heure-de-reprise-${id.slice(0, 6)}-1280.png`, Buffer.from(data, "base64"));
    }
  }
  emettre({ scenario: "console", erreurs });
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
