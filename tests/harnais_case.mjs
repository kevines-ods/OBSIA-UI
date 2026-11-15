// Harnais d'outils, H1 — la case « outils du harnais » à l'écran (Chromium).
// Ne juge rien : une ligne JSON par mesure, test_harnais_case_page.py compare.
//
// Usage : node tests/harnais_case.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Agents").click()`);
  await attendre(1200);
  await evaluer(`document.getElementById("bouton-creer-version-deplier").click()`);
  await attendre(800);
  const choisir = (outil) => evaluer(`(() => {
    const select = document.getElementById("version-outil");
    select.value = ${JSON.stringify(outil)};
    select.dispatchEvent(new Event("change"));
    return [...select.options].map((o) => o.value);
  })()`);
  const options = await choisir("openai_compat");
  emettre({ scenario: "direct", options,
            visible: await evaluer(`!document.getElementById("bloc-version-outils").hidden`),
            cochee: await evaluer(`document.getElementById("version-outils-harnais").checked`) });
  const acp = options.find((o) => o.startsWith("acp:"));
  if (acp) {
    await choisir(acp);
    emettre({ scenario: "acp", outil: acp, visible: await evaluer(`!document.getElementById("bloc-version-outils").hidden`) });
    await choisir("openai_compat");
  }
  await evaluer(`(() => {
    document.getElementById("version-nom").value = "avec outils";
    document.getElementById("version-outils-harnais").checked = true;
    document.getElementById("bouton-creer-version").click();
  })()`);
  await attendre(1500);
  emettre({
    scenario: "creee",
    versions: await evaluer(`(async () => {
      const rep = await fetch("/versions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
      return (await rep.json()).versions.map((v) => ({ nom: v.nom, outils_harnais: v.outils_harnais }));
    })()`),
    etiquettes: await evaluer(`[...document.querySelectorAll("#liste-versions .niveau-version")].map((e) => e.textContent.trim())`),
  });
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
