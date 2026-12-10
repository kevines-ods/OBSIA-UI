// La barre d'onglets du téléphone (DESIGN §1 bis, 2026-12-08) : sous 900 px,
// trois onglets en bas, chacun ouvre son écran plein, l'onglet actif suit
// l'écran ouvert, et le geste « retour » rend le fil. Au bureau, pas de barre.
// Usage : node tests/barre_onglets.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const barre = document.getElementById("barre-onglets");
  const r = (e) => e.getBoundingClientRect();
  const boutons = [...barre.querySelectorAll("button[data-onglet]")];
  const plein = (id) => { const e = document.getElementById(id); if (!e) return false;
    const s = getComputedStyle(e); if (s.display === "none" || e.hidden) return false;
    const b = r(e); return b.width >= innerWidth - 1 && b.top <= 1; };
  return {
    affichee: getComputedStyle(barre).display !== "none",
    onglets: boutons.map((b) => b.dataset.onglet),
    libelles: boutons.map((b) => b.textContent.trim()),
    cibles: boutons.map((b) => [Math.round(r(b).width), Math.round(r(b).height)]),
    actif: boutons.filter((b) => b.getAttribute("aria-current") === "page").map((b) => b.dataset.onglet),
    enBas: Math.round(innerHeight - r(barre).bottom),
    conversationsPlein: plein("panneau-gauche"), reglagesPlein: plein("menu-configuration"),
    tiroirPlein: document.getElementById("tiroirs").classList.contains("ouvert"),
    // L'écran plein s'arrête au-dessus de la barre : elle reste touchable.
    barreTouchable: (() => { const b = r(barre); const e = document.elementFromPoint(b.left + 10, b.top + 10); return !!(e && barre.contains(e)); })(),
    largeurPage: document.documentElement.scrollWidth,
    focus: document.activeElement ? document.activeElement.id : null,
    deplie: Object.fromEntries(boutons.filter((b) => b.hasAttribute("aria-controls"))
      .map((b) => [b.dataset.onglet, b.getAttribute("aria-expanded")])),
    titre: { role: document.getElementById("titre-app").getAttribute("role"),
      tabindex: document.getElementById("titre-app").getAttribute("tabindex") },
    options: !document.getElementById("menu-options").hidden,
    restee: window.__restee === 1,
    // Le fil vide dit où créer une version : le mot de l'écran (2026-12-10).
    vide: (document.querySelector("#module-fil .etat-vide") || {}).textContent || "",
  };
})()`;
const geste = (o) => `document.getElementById("onglet-${o}").click()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  emettre({ scenario: "bureau", ...(await n.evaluer(MESURE)) });

  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(geste("fil"));
  await attendre(300);
  emettre({ scenario: "fil", ...(await n.evaluer(MESURE)) });
  // Le titre de la barre du haut ouvre la liste des conversations.
  await n.evaluer(`document.getElementById("titre-app").click()`);
  await attendre(500);
  emettre({ scenario: "titre", ...(await n.evaluer(MESURE)) });
  // Le module Chantiers (page d'arrivée, liste complète) se range sous
  // Conversations : c'est cet onglet qui s'allume.
  await n.evaluer(geste("fil"));
  await attendre(300);
  await n.evaluer(`basculerModule("chantiers")`);
  await attendre(500);
  emettre({ scenario: "chantiers", ...(await n.evaluer(MESURE)) });
  await n.evaluer(geste("fil"));
  await attendre(300);
  for (const o of ["conversations", "reglages"]) {
    await n.evaluer(geste(o));
    await attendre(500);
    emettre({ scenario: o, ...(await n.evaluer(MESURE)) });
  }
  // Une entrée des réglages ouvre son module : l'onglet Réglages reste actif.
  await n.evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(600);
  emettre({ scenario: "module", ...(await n.evaluer(MESURE)) });
  // Le geste « retour » du téléphone referme l'écran et rend le fil.
  await n.evaluer(`history.back()`);
  await attendre(600);
  emettre({ scenario: "retour", ...(await n.evaluer(MESURE)) });
  // « Avancer » rejoue l'entrée de l'écran refermé ; « retour » ensuite ne doit
  // pas rebondir dessus en boucle et faire quitter la page (relecture 2026-12-09).
  await n.evaluer(`window.__restee = 1; history.forward()`);
  await attendre(600);
  await n.evaluer(`history.back()`);
  await attendre(900);
  emettre({ scenario: "avancer-retour", ...(await n.evaluer(MESURE)) });
  // Chantiers, ouvert sans geste puis refermé par ‹ : le focus revient à
  // l'onglet Conversations, d'où l'on atteint Chantiers, et non à Réglages.
  await n.evaluer(`document.activeElement.blur(); basculerModule("chantiers")`);
  await attendre(500);
  await n.evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(500);
  emettre({ scenario: "chantiers-ferme", ...(await n.evaluer(MESURE)) });
  // Chantiers puis l'onglet Fil : le focus est sur l'onglet Fil.
  await n.evaluer(`document.getElementById("onglet-conversations").focus(); basculerModule("chantiers")`);
  await attendre(500);
  await n.evaluer(geste("fil"));
  await attendre(400);
  emettre({ scenario: "chantiers-fil", ...(await n.evaluer(MESURE)) });
  // « + » de la liste des conversations : Nouvelle session s'ouvre, l'onglet
  // Conversations reste allumé (et non Réglages, vu le 2026-12-10) ; refermée
  // par ‹, le focus revient à l'onglet Conversations. Un module des réglages
  // ouvert juste avant : le retour du focus ne doit pas en dépendre.
  await n.evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(500);
  await n.evaluer(geste("fil"));
  await attendre(300);
  await n.evaluer(geste("conversations"));
  await attendre(400);
  await n.evaluer(`(() => { const b = document.getElementById("bouton-plus-session"); b.focus(); b.click(); })()`);
  await attendre(900);
  emettre({ scenario: "nouvelle", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(500);
  emettre({ scenario: "nouvelle-fermee", ...(await n.evaluer(MESURE)) });
  await n.evaluer(geste("fil"));
  await attendre(300);
  // Le menu ⋯ de la saisie ouvert, un onglet le referme.
  await n.evaluer(`document.getElementById("bouton-options").click()`);
  await attendre(300);
  const ouvert = await n.evaluer(`!document.getElementById("menu-options").hidden`);
  await n.evaluer(geste("reglages"));
  await attendre(400);
  emettre({ scenario: "options", avant: ouvert, ...(await n.evaluer(MESURE)) });
  await n.evaluer(geste("fil"));
  await attendre(300);
  // Pendant la saisie, la barre s'efface.
  await n.evaluer(`const t = document.getElementById("instruction"); t.disabled = false; t.focus()`);
  await attendre(200);
  emettre({ scenario: "saisie", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
