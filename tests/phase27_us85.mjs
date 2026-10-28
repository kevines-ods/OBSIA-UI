// US-85 (phase 27) : plus de menu des conversations ; les conversations d'un
// projet se déplient sous lui dans le panneau.
// Usage : node tests/phase27_us85.mjs <url> <id à ouvrir> <id sans chantier> <id à supprimer>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idAOuvrir, idSansChantier, idASupprimer] = process.argv.slice(2);
const ETAT = `(() => {
  const r = (e) => e ? Math.round(e.getBoundingClientRect().left) : null;
  const sous = document.querySelector("#liste-chantiers-gauche .sous-conversations");
  const projet = sous ? sous.closest("li").querySelector(".bloc-nom button") : null;
  return {
    menu: !!document.getElementById("selecteur-sessions"),
    etiquette: document.getElementById("projet-courant").textContent,
    visible: !document.getElementById("projet-courant").hidden,
    courante: idSessionCourante,
    sessions: derniereListeSessions.map((s) => s.id),
    retrait: sous && projet ? r(sous.querySelector("button")) - r(projet) : null,
    largeurPage: document.documentElement.scrollWidth,
    depliees: [...document.querySelectorAll("#liste-chantiers-gauche .sous-conversations button[data-ouvrir-session]")]
      .map((b) => ({ id: b.dataset.ouvrirSession, nom: b.textContent, courant: b.getAttribute("aria-current") === "true" })),
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [largeur, mobile] of [[1280, false], [390, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: 800, deviceScaleFactor: 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(2000);
    if (mobile) { await n.evaluer(`document.getElementById("bouton-conversations").click()`); await attendre(400); }
    emettre({ scenario: `${largeur}:ouverture`, ...(await n.evaluer(ETAT)) });
  }
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(2000);
  await n.evaluer(`document.querySelector('#liste-chantiers-gauche .sous-conversations button[data-ouvrir-session="${idAOuvrir}"]').click()`);
  await attendre(1200);
  emettre({ scenario: "ouverte", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`choisirSession(${JSON.stringify(idSansChantier)})`);
  await attendre(1200);
  emettre({ scenario: "sans-chantier", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`window.confirm = () => true; document.querySelector('#liste-chantiers-gauche .sous-conversations button[data-supprimer-session="${idASupprimer}"]').click()`);
  await attendre(1500);
  emettre({ scenario: "supprimee", ...(await n.evaluer(ETAT)) });
} finally {
  n.fermer();
}
