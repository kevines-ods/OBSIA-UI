// Le fil garde sa place quand la disposition change (2026-11-20), dans un vrai
// Chromium. Ne juge rien : une ligne JSON par mesure, test_fil_garde_sa_place.py
// compare.
//
// Usage : node tests/fil_garde_sa_place.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1600, height: 900, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);
  // Un fil assez long pour défiler, comme le rendu d'une longue conversation.
  await evaluer(`document.getElementById("tache").innerHTML =
    Array.from({ length: 80 }, (_, i) => '<div class="panel"><p>tour ' + i + '</p></div>').join("")`);
  await attendre(300);
  const mesure = () => evaluer(`(() => {
    const z = document.getElementById("zone-fil");
    return { haut: Math.round(z.scrollTop), max: Math.round(z.scrollHeight - z.clientHeight) };
  })()`);
  const dispositions = [
    `{ preset: "trois-fil-centre", colonnes: [["conversations"], ["fil"], ["agents"]] }`,
    `{ preset: "trois-fil-centre", colonnes: PLACEMENT_PAR_DEFAUT["trois-fil-centre"] }`,
  ];
  // En bas : la disposition d'un chantier s'applique après le rendu du fil.
  emettre({ scenario: "en-bas-avant", ...(await mesure()) });
  await evaluer(`appliquerDisposition(${dispositions[0]})`);
  await attendre(300);
  emettre({ scenario: "en-bas-apres", ...(await mesure()) });
  // Remonté pour relire : on ne l'arrache pas à la lecture.
  await evaluer(`document.getElementById("zone-fil").scrollTop = 200`);
  await attendre(300);
  await evaluer(`appliquerDisposition(${dispositions[1]})`);
  await attendre(300);
  emettre({ scenario: "remonte-apres", ...(await mesure()) });
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
