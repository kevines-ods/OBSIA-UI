// US-78 (phase 27) : le choix de version dans la conversation, dans Chromium.
// Usage : node tests/phase27_us78.mjs <url> <id session> <id version cible> <id session d'équipe> <id session à fil> <id version pour ce fil>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, idCible, idEquipe, idFil, idVersionFil, idSansVersion] = process.argv.slice(2);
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
  // US-81 : une conversation sans version dit comment en créer une.
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idSansVersion)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(1000);
  emettre({ scenario: "sans-version", texte: await n.evaluer(`document.getElementById("tache").textContent`) });
  // US-83 : sur un fil non vide, le changement demande « continuer ou vierge ».
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idFil)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(1000);
  await n.evaluer(`(() => { const c = document.getElementById("choix-version"); c.value = ${JSON.stringify(idVersionFil)}; c.dispatchEvent(new Event("change")); })()`);
  await attendre(300);
  emettre({ scenario: "reprise-demandee", panneau: await n.evaluer(`(() => { const p = document.getElementById("reprise-version"); return { vu: !p.hidden && p.getBoundingClientRect().height > 0, question: document.getElementById("reprise-version-question").textContent, focus: document.activeElement.id }; })()`) });
  await n.evaluer(`document.getElementById("reprise-continuer").click()`);
  await attendre(1200);
  emettre({ scenario: "reprise-continuee", panneau: await n.evaluer(`!document.getElementById("reprise-version").hidden`) });
  // Relecture PR #101 : « Annuler » rend le focus au sélecteur ; changer de
  // conversation referme la question.
  const choisir = async (v) => {
    await n.evaluer(`(() => { const c = document.getElementById("choix-version"); c.value = ${JSON.stringify(v)}; c.dispatchEvent(new Event("change")); })()`);
    await attendre(400);
  };
  await choisir(idCible);
  await n.evaluer(`document.getElementById("reprise-annuler").click()`);
  await attendre(400);
  emettre({ scenario: "reprise-annulee", ...(await n.evaluer(`({ panneau: !document.getElementById("reprise-version").hidden, focus: document.activeElement.id })`)) });
  // Échap vaut « Annuler » et ne remonte pas au document.
  await choisir(idCible);
  await n.evaluer(`(() => { window.__echap = 0; document.addEventListener("keydown", (e) => { if (e.key === "Escape") window.__echap += 1; }); document.getElementById("reprise-version").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); })()`);
  await attendre(300);
  emettre({ scenario: "reprise-echap", ...(await n.evaluer(`({ panneau: !document.getElementById("reprise-version").hidden, focus: document.activeElement.id, remonte: window.__echap })`)) });
  await choisir(idCible);
  const ouvert = await n.evaluer(`!document.getElementById("reprise-version").hidden`);
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idSession)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(800);
  emettre({ scenario: "reprise-quittee", ouvert, panneau: await n.evaluer(`!document.getElementById("reprise-version").hidden`) });
} finally {
  n.fermer();
}
