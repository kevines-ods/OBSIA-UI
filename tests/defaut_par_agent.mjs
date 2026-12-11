// Défaut par agent (2026-12-10) : l'étoile du panneau Agents fixe la version
// de départ d'un agent, et « Nouvelle session » part sur elle.
// Usage : node tests/defaut_par_agent.mjs <url> <id de batisseur (b)>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idB] = process.argv.slice(2);
const MESURE = `(async () => {
  const etoiles = [...document.querySelectorAll("#liste-versions [data-depart-agent]")];
  const pressee = etoiles.find((b) => b.getAttribute("aria-pressed") === "true");
  const boites = etoiles.map((e) => e.getBoundingClientRect());
  const ligneB = etoiles.find((e) => e.dataset.departLigne === ${JSON.stringify(idB)});
  const panneau = document.getElementById("agents");
  const r = await appel("GET", "/versions");
  return { etoiles: etoiles.length,
    // L'id de la ligne, pas celui que l'appui enverrait (relecture 2026-12-10).
    pressees: etoiles.filter((e) => e.getAttribute("aria-pressed") === "true").map((e) => e.dataset.departLigne),
    texte: pressee ? pressee.textContent : null,
    taillesMin: boites.length ? [Math.min(...boites.map((b) => b.width)), Math.min(...boites.map((b) => b.height))] : [0, 0],
    libelle: ligneB ? ligneB.getAttribute("aria-label") : null,
    focus: document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.departLigne || null : null,
    deplies: [...document.querySelectorAll("#liste-versions [data-groupe-agent]")]
      .filter((g) => g.getAttribute("aria-expanded") === "true").map((g) => g.dataset.groupeAgent).sort(),
    deborde: panneau ? panneau.scrollWidth > panneau.clientWidth + 1 : null,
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
const APPUYER = `(() => { [...document.querySelectorAll("#liste-versions [data-depart-ligne]")]
  .find((b) => b.dataset.departLigne === ${JSON.stringify(idB)}).click(); })()`;
const DEPLIER = `(() => { for (const nom of ["batisseur", "visionnaire"]) {
  const g = [...document.querySelectorAll("#liste-versions [data-groupe-agent]")].find((x) => x.dataset.groupeAgent === nom);
  if (g && g.getAttribute("aria-expanded") !== "true") g.click(); } })()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`window.__rejets = []; window.addEventListener("unhandledrejection", (e) => window.__rejets.push(String(e.reason)))`);
  await n.evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(800);
  await n.evaluer(DEPLIER);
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
  // Au téléphone : le panneau Agents dans son tiroir.
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(800);
  await n.evaluer(DEPLIER);
  await attendre(400);
  emettre({ scenario: "telephone", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
