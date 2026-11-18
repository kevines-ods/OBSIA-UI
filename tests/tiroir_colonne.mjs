// Le tiroir sur la dernière colonne (2026-11-18), dans un vrai Chromium.
// Ne juge rien : une ligne JSON par mesure, test_tiroir_derniere_colonne.py compare.
//
// Usage : node tests/tiroir_colonne.mjs <url avec jeton> [fichier de capture]

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, capture] = process.argv.slice(2);
let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1600, height: 900, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);
  const mesure = () => evaluer(`(() => {
    const r = (el) => { if (!el) return null; const b = el.getBoundingClientRect(); return { x: Math.round(b.left), l: Math.round(b.width), h: Math.round(b.height) }; };
    const colonnes = [...document.querySelectorAll("#disposition > .colonne")];
    const tiroirs = document.getElementById("tiroirs");
    return {
      fil: r(document.getElementById("tache")),
      tiroir: tiroirs.classList.contains("ouvert") ? r(tiroirs) : null,
      derniere: r(colonnes[colonnes.length - 1]),
      parent: tiroirs.parentElement.id || tiroirs.parentElement.className,
      agentsVisible: !!document.getElementById("agents") && getComputedStyle(document.getElementById("agents")).display !== "none",
    };
  })()`);
  const ouvrirAgents = async () => {
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await attendre(300);
    await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Agents").click()`);
    await attendre(1000);
  };
  const fermer = async () => { await evaluer(`fermerTiroir()`); await attendre(300); };
  for (const preset of ["trois-fil-centre", "deux-fil-large"]) {
    await evaluer(`appliquerDisposition({ preset: "${preset}", colonnes: PLACEMENT_PAR_DEFAUT["${preset}"] })`);
    await attendre(500);
    const avant = await mesure();
    await ouvrirAgents();
    const ouvert = await mesure();
    if (capture && preset === "trois-fil-centre") {
      const { data } = await s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(capture, Buffer.from(data, "base64"));
    }
    await fermer();
    emettre({ scenario: preset, avant, ouvert });
  }
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
