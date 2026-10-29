// Phase 29 (US-86) : le bouton « Arrêter », un carré à côté d'« Envoyer ».
// Usage : node tests/phase29_stop.mjs <url> <id de conversation>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
const MESURE = `(() => {
  const envoyer = document.getElementById("bouton-lancer").getBoundingClientRect();
  const arreter = document.getElementById("bouton-arreter");
  const r = arreter.getBoundingClientRect();
  const tours = (dernierEtat && dernierEtat.tours) || [];
  return {
    actif: !arreter.disabled, carre: !!arreter.querySelector("rect") && Math.abs(r.width - r.height) < 2 && r.width >= 44, nom: arreter.getAttribute("aria-label"),
    memeLigne: Math.abs(r.top - envoyer.top) < 2, aDroite: r.left >= envoyer.right - 1, dansEcran: r.right <= innerWidth,
    largeurPage: document.documentElement.scrollWidth,
    termine: tours.length ? !!tours[tours.length - 1].termine : null,
    mention: !!document.querySelector("#tache .tour-arrete"),
    raisonnement: tours.length ? (tours[tours.length - 1].raisonnement || "").length : 0,
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [largeur, mobile] of [[1280, false], [390, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: 800, deviceScaleFactor: 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(2000);
    await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
    await attendre(800);
    emettre({ scenario: `${largeur}:repos`, ...(await n.evaluer(MESURE)) });
  }
  await n.evaluer(`document.getElementById("instruction").value = "Réfléchis."; document.getElementById("bouton-lancer").click()`);
  await attendre(1500);
  emettre({ scenario: "en-cours", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.getElementById("bouton-arreter").click()`);
  await attendre(1500);
  emettre({ scenario: "arrete", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
