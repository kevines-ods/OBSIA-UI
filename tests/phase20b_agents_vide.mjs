// Phase 20, tranche B — le cas « coffre sans agents » du critère : le module
// Agents doit le dire dans son cadre, et la page reste utilisable. Ne juge
// rien : une ligne JSON, `test_modules_et_disposition.py` compare.
//
// Usage : node tests/phase20b_agents_vide.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/phase20b_agents_vide.mjs <url>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(150);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(800);
  const etat = await evaluer(`(() => {
    const p = document.getElementById("agents");
    const r = p.getBoundingClientRect();
    return {
      vu: r.height > 0 && getComputedStyle(p).display !== "none",
      dansLeTiroir: !!p.closest("#tiroirs"),
      texte: p.textContent.trim().slice(0, 400),
      pageDebout: !!document.getElementById("disposition"),
    };
  })()`);
  emettre({ scenario: "agents-vide", ...etat });
}
main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
