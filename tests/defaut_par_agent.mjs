// Défaut par agent (2026-12-10) : l'étoile du panneau Agents fixe la version
// de départ d'un agent, et « Nouvelle session » part sur elle.
// Usage : node tests/defaut_par_agent.mjs <url> <id de batisseur (b)>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idB] = process.argv.slice(2);
const MESURE = `(async () => {
  const etoiles = [...document.querySelectorAll("#liste-versions [data-depart-agent]")];
  const pressee = etoiles.find((b) => b.getAttribute("aria-pressed") === "true");
  const b = etoiles[0] ? etoiles[0].getBoundingClientRect() : { width: 0, height: 0 };
  const r = await appel("GET", "/versions");
  return { etoiles: etoiles.length,
    pressees: etoiles.filter((e) => e.getAttribute("aria-pressed") === "true").map((e) => e.dataset.departVersion || ${JSON.stringify(idB)}),
    texte: pressee ? pressee.textContent : null, taille: [b.width, b.height],
    focusEtoile: !!(document.activeElement && document.activeElement.dataset && document.activeElement.dataset.departAgent),
    serveur: r.defauts_agents };
})()`;
const FORMULAIRE = `(async () => {
  const bloc = document.getElementById("nouvelle-session");
  if (bloc.style.display === "block") document.getElementById("bouton-nouvelle").click();
  document.getElementById("bouton-nouvelle").click();
  await new Promise((r) => setTimeout(r, 1200));
  const a = document.getElementById("nouveau-agent"); a.value = "batisseur"; a.dispatchEvent(new Event("change"));
  return { version: document.getElementById("nouveau-version").value,
    resume: document.getElementById("resume-options").textContent.trim() };
})()`;
const APPUYER = `(() => { const e = [...document.querySelectorAll("#liste-versions [data-depart-agent]")]
  .find((b) => b.getAttribute("aria-pressed") === "true" || b.dataset.departVersion === ${JSON.stringify(idB)});
  e.click(); })()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`window.__rejets = []; window.addEventListener("unhandledrejection", (e) => window.__rejets.push(String(e.reason)))`);
  await n.evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(800);
  await n.evaluer(`(() => { const g = [...document.querySelectorAll("#liste-versions [data-groupe-agent]")].find((x) => x.dataset.groupeAgent === "batisseur");
    if (g) g.click(); })()`);
  await attendre(400);
  emettre({ scenario: "avant", ...(await n.evaluer(MESURE)) });
  await n.evaluer(APPUYER);
  await attendre(800);
  emettre({ scenario: "apres", ...(await n.evaluer(MESURE)) });
  emettre({ scenario: "formulaire", ...(await n.evaluer(FORMULAIRE)) });
  await n.evaluer(APPUYER);
  await attendre(800);
  emettre({ scenario: "retrait", ...(await n.evaluer(MESURE)) });
  emettre({ scenario: "formulaire-retrait", ...(await n.evaluer(FORMULAIRE)) });
  emettre({ scenario: "erreurs", liste: await n.evaluer(`window.__rejets`) });
} finally {
  n.fermer();
}
