// Quotas et relais, tranche R3 (US-98) — la carte d'un sous-agent à sa limite,
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_sous_agent_a_sa_limite_page.py` compare.
//
// Usage : node tests/sous_agent_a_sa_limite_page.mjs <url avec jeton> <session à relancer> <session déjà relancée> <session refusée> [captures]

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, aRelancer, dejaRelancee, refusee, captures] = process.argv.slice(2);
if (!url || !aRelancer || !dejaRelancee || !refusee) {
  console.error("usage : node tests/sous_agent_a_sa_limite_page.mjs <url> <session> <session> <session> [captures]");
  process.exit(2);
}

const mesurer = `(() => {
  const resumes = [...document.querySelectorAll("#tache details.sous-agent-fini > summary")].map((e) => e.textContent.trim());
  const blocs = [...document.querySelectorAll("#tache [data-relancer-sous-agent]")];
  const choix = document.querySelector("#tache [data-relancer-version]");
  return {
    resumes,
    boutons: blocs.length,
    horsDuPli: blocs.every((b) => !b.closest("details")),
    options: choix ? [...choix.options].map((o) => o.textContent.trim()) : [],
    relancee: [...document.querySelectorAll("#tache [data-sous-agent-relancee]")].length,
    droit: ((document.querySelector("#tache [data-relancer-droit]") || {}).textContent || "").trim(),
    bac: ((document.querySelector("#tache [data-relancer-bac]") || {}).textContent || "").trim(),
    grises: blocs.filter((b) => b.disabled).length,
    tours: (dernierEtat && dernierEtat.tours || []).length,
  };
})()`;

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

  await evaluer(`choisirSession(${JSON.stringify(dejaRelancee)})`);
  await attendre(1500);
  emettre({ scenario: "deja", ...(await evaluer(mesurer)) });

  await evaluer(`choisirSession(${JSON.stringify(aRelancer)})`);
  await attendre(1500);
  emettre({ scenario: "avant", ...(await evaluer(mesurer)) });
  // Relecture de R3 (MOYEN) : changer de version redit ce qu'elle peut faire.
  const choisir = (v) => `(() => { const c = document.querySelector("#tache [data-relancer-version]");
    c.value = ${JSON.stringify(v)}; c.dispatchEvent(new Event("change", { bubbles: true })); })()`;
  await evaluer(choisir("v-prudent"));
  await attendre(500);
  emettre({ scenario: "autre", ...(await evaluer(mesurer)) });
  await evaluer(choisir(await evaluer(`[...document.querySelector("#tache [data-relancer-version]").options][0].value`)));
  await attendre(500);
  if (captures) {
    const { data } = await s("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(`${captures}/2026-12-17-sous-agent-a-sa-limite-1280.png`, Buffer.from(data, "base64"));
  }
  // Deux clics rapides : une seule relance.
  await evaluer(`(() => { const b = document.querySelector("#tache [data-relancer-sous-agent]"); b.click(); b.click(); })()`);
  await attendre(2500);
  await evaluer(`rafraichir()`);
  await attendre(1000);
  emettre({ scenario: "apres", ...(await evaluer(mesurer)), ...(await evaluer(`(() => {
    const t = dernierEtat.tours || [];
    const relances = t.filter((x) => x.affichage && /^Relancer le sous-agent/.test(x.affichage.texte || ""));
    const d = relances[relances.length - 1] || {};
    return { relances: relances.length, texte: (d.affichage || {}).texte || "",
             carte: d.sous_agent ? { tache: d.sous_agent.tache, version_id: d.sous_agent.version_id } : null };
  })()`)) });
  // Relecture de R3 (F5) : un refus qui ne publie rien rend la main.
  await evaluer(`choisirSession(${JSON.stringify(refusee)})`);
  await attendre(1500);
  await evaluer(`document.querySelector("#tache [data-relancer-sous-agent]").click()`);
  await attendre(2500);
  emettre({ scenario: "refus", ...(await evaluer(mesurer)) });
  emettre({ scenario: "console", erreurs });
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
