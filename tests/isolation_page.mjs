// Isolation des agents (2026-12-25) — ce que l'écran dit de l'utilisateur Linux,
// dans un vrai Chromium. Ne juge rien : `test_isolation.py` compare.
//
// Usage : node tests/isolation_page.mjs <url avec jeton> <session,…>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, sessions] = process.argv.slice(2);
let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Page.navigate", { url });
  await attendre(1500);
  for (const id of sessions.split(",")) {
    await evaluer(`choisirSession(${JSON.stringify(id)})`);
    await attendre(1200);
    emettre(await evaluer(`(() => {
      const ligne = document.getElementById("ligne-utilisateur");
      return {
        visible: ligne.getClientRects().length > 0, texte: ligne.textContent,
        deborde: document.documentElement.scrollWidth > window.innerWidth,
        bac: situationDuBac({ bac: true, utilisateur_linux: "obsia-lecture" }),
        ordinaire: situationDuBac({ bac: false, utilisateur_linux: "" }),
      };
    })()`));
  }
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
