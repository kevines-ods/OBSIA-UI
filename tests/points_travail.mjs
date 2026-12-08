// Le signal « travail en cours » (DESIGN §5, 2026-12-08) : trois points qui
// ondulent dans la bulle d'un tour pas encore fini — avant la réponse, puis à
// sa suite —, aucun sur un tour fini ou arrêté ; immobiles si l'appareil
// demande moins de mouvement.
// Usage : node tests/points_travail.mjs <url> <id de conversation>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
const etat = JSON.stringify({
  id: idSession, agent: "assistant", tours: [
    { agent: "assistant", instruction: "fini", reponse: "réponse complète", termine: true },
    { agent: "assistant", instruction: "arrêté", reponse: "", termine: true, arrete: true },
    { agent: "assistant", instruction: "écrit", reponse: "début de réponse", termine: false },
    { agent: "assistant", instruction: "réfléchit", reponse: "", raisonnement: "je cherche", termine: false },
  ],
});
const MESURE = `(() => {
  const bulles = [...document.querySelectorAll("#tache .bulle-agent")];
  return {
    parBulle: bulles.map((b) => {
      const p = b.querySelector(".points-travail");
      return p ? { dit: p.getAttribute("aria-label"), role: p.getAttribute("role"), texte: p.textContent.trim(),
        anime: getComputedStyle(p.querySelector("i")).animationName,
        duree: getComputedStyle(p.querySelector("i")).animationDuration } : null;
    }),
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const reduit of [false, true]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: reduit ? "reduce" : "no-preference" }] });
    await n.s("Page.navigate", { url });
    await attendre(1800);
    await n.evaluer(`dernierEtat = ${etat}; rendreTache(dernierEtat)`);
    await attendre(200);
    emettre({ scenario: reduit ? "reduit" : "normal", ...(await n.evaluer(MESURE)) });
  }
} finally {
  n.fermer();
}
