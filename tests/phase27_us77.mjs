// US-77 (phase 27) : l'étiquette « Projet : … » d'une conversation ouverte,
// mesurée dans un vrai Chromium à 390 et 1280 px.
// Usage : node tests/phase27_us77.mjs <url avec jeton> <id session> <id session ancienne>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, idAncienne] = process.argv.slice(2);
const ETAT = `(() => {
  const e = document.getElementById("projet-courant");
  const r = e.getBoundingClientRect();
  const barre = document.querySelector(".topbar-actions");
  const centres = [...barre.children].filter((x) => x.getBoundingClientRect().height > 0)
    .map((x) => { const b = x.getBoundingClientRect(); return b.top + b.height / 2; }).sort((a, b) => a - b);
  return {
    vu: !e.hidden && r.width > 0 && r.height > 0,
    texte: e.textContent,
    nom: e.getAttribute("aria-label"),
    tronque: e.scrollWidth > e.clientWidth,
    lignesBarre: centres.filter((c, i) => i === 0 || c - centres[i - 1] > 12).length,
    largeurPage: document.documentElement.scrollWidth,
    fil: document.getElementById("tache").textContent.length > 0,
  };
})()`;

const n = await ouvrirNavigateur();
try {
  for (const [largeur, hauteur, mobile] of [[1280, 800, false], [390, 844, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(1500);
    for (const [nom, id] of [["courante", idSession], ["ancienne", idAncienne]]) {
      await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(id)}; s.dispatchEvent(new Event("change")); })()`);
      await attendre(800);
      emettre({ scenario: `${largeur}:${nom}`, ...(await n.evaluer(ETAT)) });
    }
  }
} finally {
  n.fermer();
}
