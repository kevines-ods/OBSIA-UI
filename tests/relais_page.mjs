// Quotas et relais, tranche R1 (US-95) — les boutons de relais d'un tour en
// erreur, dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_relais_page.py` compare.
//
// Usage : node tests/relais_page.mjs <url avec jeton> <session> <url de panne du faux service> [captures]

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, panne, captures] = process.argv.slice(2);
if (!url || !idSession || !panne) {
  console.error("usage : node tests/relais_page.mjs <url> <session> <url de panne> [captures]");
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
  await evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(1500);

  const mesurer = `(() => {
    const blocs = [...document.querySelectorAll("#tache .relayer-tour")];
    const dernier = blocs[blocs.length - 1];
    const choix = dernier && dernier.querySelector("[data-relayer-version]");
    return {
      blocs: blocs.length,
      autre: !!(dernier && dernier.querySelector('[data-relayer="autre"]')),
      meme: !!(dernier && dernier.querySelector('[data-relayer="meme"]')),
      options: choix ? [...choix.options].map((o) => o.textContent) : [],
      tours: (dernierEtat && dernierEtat.tours || []).length,
    };
  })()`;
  emettre({ scenario: "affiche", ...(await evaluer(mesurer)) });
  if (captures) {
    const { data } = await s("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(`${captures}/2026-12-16-relais-r1-1280.png`, Buffer.from(data, "base64"));
  }

  // « Continuer avec cette version », deux clics rapides : un seul relais.
  const avant = await evaluer(`(dernierEtat.tours || []).length`);
  await evaluer(`(() => { const b = document.querySelector('#tache .relayer-tour [data-relayer="autre"]'); b.click(); b.click(); })()`);
  await attendre(2500);
  emettre({ scenario: "autre", avant, ...(await evaluer(`(() => {
    const t = dernierEtat.tours || [];
    const d = t[t.length - 1] || {};
    return { tours: t.length, instruction: d.instruction || "", erreur: d.erreur || "", avis: (d.avis || []).join(" "),
             version: dernierEtat.version, blocs: document.querySelectorAll("#tache .relayer-tour").length };
  })()`)) });

  // Une seconde erreur, puis « Repartir à neuf, même version ».
  await fetch(panne + "/on");
  await evaluer(`appel("POST", "/sessions/" + idSessionCourante + "/tours", { instruction: "Seconde coupure." })`);
  await attendre(2000);
  await fetch(panne + "/off");
  await evaluer(`rafraichir()`);
  await attendre(800);
  const avantMeme = await evaluer(`(dernierEtat.tours || []).length`);
  const versionAvant = await evaluer(`dernierEtat.version`);
  await evaluer(`document.querySelector('#tache .relayer-tour [data-relayer="meme"]').click()`);
  await attendre(2500);
  emettre({ scenario: "meme", avant: avantMeme, versionAvant, ...(await evaluer(`(() => {
    const t = dernierEtat.tours || [];
    const d = t[t.length - 1] || {};
    return { tours: t.length, instruction: d.instruction || "", erreur: d.erreur || "", avis: (d.avis || []).join(" "),
             version: dernierEtat.version };
  })()`)) });
  emettre({ scenario: "console", erreurs });
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
