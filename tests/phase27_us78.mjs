// US-78 (phase 27) : le choix de version dans la conversation, dans Chromium.
// Usage : node tests/phase27_us78.mjs <url avec jeton> <id session> <id version cible> <id session d'équipe>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, idCible, idEquipe] = process.argv.slice(2);
const ETAT = `(() => {
  const c = document.getElementById("choix-version");
  const r = c.getBoundingClientRect();
  return {
    vu: !c.hidden && r.width > 0,
    options: [...c.options].map((o) => [o.value, o.textContent, o.selected, o.disabled]),
    modele: document.getElementById("modele-courant").textContent,
    nom: c.getAttribute("aria-label"),
  };
})()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1500);
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idSession)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(1000);
  emettre({ scenario: "avant", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`(() => { const c = document.getElementById("choix-version"); c.value = ${JSON.stringify(idCible)}; c.dispatchEvent(new Event("change")); })()`);
  await attendre(1200);
  emettre({ scenario: "apres", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idEquipe)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(1000);
  emettre({ scenario: "equipe", ...(await n.evaluer(ETAT)) });
} finally {
  n.fermer();
}
