// La nouvelle session en deux temps (DESIGN §1 bis, étape 3, 2026-12-09) :
// d'abord l'agent et Créer, sur une ligne ; version, fournisseur et modèle
// repliés sous « Options », dont la ligne dit le choix en cours. Créée, la
// session donne le focus à la saisie.
// Usage : node tests/nouvelle_session.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const r = (id) => document.getElementById(id).getBoundingClientRect();
  // Un volet fermé cache son contenu par « content-visibility » : la boîte
  // garde sa taille, seul checkVisibility() dit qu'on ne la voit pas.
  const vu = (id) => { const e = document.getElementById(id); const b = r(id);
    return b.width > 0 && b.height > 0 && (typeof e.checkVisibility !== "function" || e.checkVisibility()); };
  return {
    formulaire: getComputedStyle(document.getElementById("nouvelle-session")).display !== "none",
    agentVu: vu("nouveau-agent"), creerVu: vu("bouton-creer"),
    memeLigne: Math.abs(r("nouveau-agent").top - r("bouton-creer").top) < 8,
    optionsOuvertes: document.getElementById("nouvelle-options").open,
    champsVus: ["nouveau-version", "nouveau-fournisseur", "nouveau-modele"].filter(vu),
    resume: document.getElementById("resume-options").textContent.trim(),
    focus: document.activeElement ? document.activeElement.id : null,
    largeurPage: document.documentElement.scrollWidth,
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [nom, largeur] of [["bureau", 1280], ["telephone", 390]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: 844, deviceScaleFactor: 1, mobile: largeur < 900 });
    await n.s("Page.navigate", { url });
    await attendre(1800);
    if (largeur < 900) {
      await n.evaluer(`document.getElementById("onglet-conversations").click()`);
      await attendre(400);
    }
    await n.evaluer(`document.getElementById("bouton-nouvelle").click()`);
    await attendre(1200);
    emettre({ scenario: `${nom}:ouvert`, ...(await n.evaluer(MESURE)) });
    await n.evaluer(`document.querySelector("#nouvelle-options summary").click()`);
    await attendre(200);
    await n.evaluer(`(() => { const m = document.getElementById("nouveau-modele"); m.value = "m1"; m.dispatchEvent(new Event("input", { bubbles: true })); })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:options`, ...(await n.evaluer(MESURE)) });
    await n.evaluer(`document.getElementById("bouton-creer").click()`);
    await attendre(1500);
    emettre({ scenario: `${nom}:cree`, ...(await n.evaluer(MESURE)) });
  }
} finally {
  n.fermer();
}
