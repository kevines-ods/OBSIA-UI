// Gmail et « outils du harnais » ne se cochent pas ensemble (2026-11-18) —
// le formulaire de version à l'écran (Chromium). Ne juge rien : une ligne JSON
// par mesure, test_gmail_sans_shell.py compare.
//
// Usage : node tests/gmail_sans_shell.mjs <url avec jeton>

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
  const choisir = async (outil) => {
    await evaluer(`(() => {
      const select = document.getElementById("version-outil");
      select.value = ${JSON.stringify(outil)};
      select.dispatchEvent(new Event("change"));
    })()`);
    await attendre(800);
  };
  const etat = () => evaluer(`(() => {
    const gmail = document.querySelector('#bloc-version-mcp input[value="gmail"]');
    const harnais = document.getElementById("version-outils-harnais");
    return { gmail: gmail ? { coche: gmail.checked, grise: gmail.disabled } : null,
             harnais: { visible: !document.getElementById("bloc-version-outils").hidden, coche: harnais.checked, grise: harnais.disabled } };
  })()`);
  const cliquer = (selecteur) => evaluer(`document.querySelector(${JSON.stringify(selecteur)}).click()`);

  await choisir("openai_compat");
  emettre({ scenario: "depart", ...(await etat()) });
  await cliquer("#version-outils-harnais");
  emettre({ scenario: "harnais-coche", ...(await etat()) });
  await cliquer("#version-outils-harnais");
  emettre({ scenario: "harnais-decoche", ...(await etat()) });
  await cliquer('#bloc-version-mcp input[value="gmail"]');
  emettre({ scenario: "gmail-coche", ...(await etat()) });
  await cliquer('#bloc-version-mcp input[value="gmail"]');
  const acp = await evaluer(`[...document.getElementById("version-outil").options].map((o) => o.value).find((o) => o.startsWith("acp:")) || ""`);
  if (acp) {
    await choisir(acp);
    emettre({ scenario: "acp", ...(await etat()) });
  }
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
