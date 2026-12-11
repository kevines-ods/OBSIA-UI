// La ligne « Modèle » du « + » (cadrage des versions d'agent, 2026-12-09, M2b) :
// les favoris, dépliables ; choisir change le seul modèle (question de reprise
// sur un fil non vide) ; ce qui ouvrirait un terminal à un MCP réservé est
// grisé, avec sa raison ; sans favori, un lien vers Fournisseurs ; caché pour
// une équipe. Téléphone, 390 px.
// Usage : node tests/modele_plus.mjs <url> <session> <session-gmail> <session-equipe> <session-vide> <session-mêlée> <id-version-gmail>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, sid, sidGmail, sidEquipe, sidVide, sidMelee, idVersionGmail] = process.argv.slice(2);
const MESURE = `(() => {
  const menu = document.getElementById("menu-modeles-session");
  const titre = document.getElementById("titre-modeles-session");
  const liste = document.getElementById("liste-modeles-session");
  const reprise = document.getElementById("reprise-version");
  return {
    cache: menu.hidden,
    titre: titre ? titre.textContent.trim() : null,
    deplie: titre ? titre.getAttribute("aria-expanded") : null,
    listeCachee: liste ? liste.hidden : null,
    libre: menu.textContent.includes("la version garde ses réglages"),
    items: [...menu.querySelectorAll("[data-choisir-modele]")].map((b) => ({
      outil: b.dataset.outil, modele: b.dataset.modele, choisi: b.getAttribute("aria-pressed"),
      grise: b.getAttribute("aria-disabled") === "true",
      raison: b.getAttribute("aria-describedby") ? (document.getElementById(b.getAttribute("aria-describedby")) || {}).textContent : "",
      haut: Math.round(b.getBoundingClientRect().height) })),
    sansFavori: !!menu.querySelector("[data-ouvrir-favoris]"),
    hautTitre: titre ? Math.round(titre.getBoundingClientRect().height) : 0,
    hautLien: menu.querySelector("[data-ouvrir-favoris]") ? Math.round(menu.querySelector("[data-ouvrir-favoris]").getBoundingClientRect().height) : 0,
    question: reprise.hidden ? null : document.getElementById("reprise-version-question").textContent,
    focus: document.activeElement ? document.activeElement.id : "",
    fournisseursVu: document.getElementById("fournisseurs").style.display === "block",
    refus: (document.getElementById("refus") || {}).textContent || "",
  };
})()`;
const n = await ouvrirNavigateur();
const ouvrirMenu = () => n.evaluer(`(() => { const m = document.getElementById("menu-options"); if (m.hidden) document.getElementById("bouton-options").click(); })()`);
const deplier = () => n.evaluer(`(() => { const t = document.getElementById("titre-modeles-session"); if (t && t.getAttribute("aria-expanded") !== "true") t.click(); })()`);
const aller = async (id) => { await n.evaluer(`fermerTiroir(); choisirSession(${JSON.stringify(id)})`); await attendre(1200); };
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  // Fil vide : le changement part sans question.
  await aller(sidVide);
  await ouvrirMenu(); await attendre(300);
  emettre({ scenario: "replie", ...(await n.evaluer(MESURE)) });
  await deplier(); await attendre(200);
  emettre({ scenario: "deplie", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.querySelector('[data-choisir-modele][data-modele="modele-b"]').click()`);
  await attendre(1200);
  emettre({ scenario: "vide-change", ...(await n.evaluer(MESURE)) });
  // Fil non vide : la question, puis Continuer.
  await aller(sid);
  await ouvrirMenu(); await attendre(300); await deplier(); await attendre(200);
  await n.evaluer(`document.querySelector('[data-choisir-modele][data-modele="modele-b"]').click()`);
  await attendre(800);
  emettre({ scenario: "question", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.getElementById("reprise-continuer").click()`);
  await attendre(1200);
  emettre({ scenario: "continue", ...(await n.evaluer(MESURE)) });
  // Relecture M2, n° 1 : un modèle choisi, puis une version, puis Continuer —
  // c'est la version annoncée qui part, pas le modèle resté en attente.
  await aller(sidMelee);
  await ouvrirMenu(); await attendre(300); await deplier(); await attendre(200);
  await n.evaluer(`document.querySelector('[data-choisir-modele][data-modele="modele-b"]').click()`);
  await attendre(600);
  await n.evaluer(`(() => { const g = [...document.querySelectorAll("#menu-versions-session [data-groupe-agent]")].find((b) => b.dataset.groupeAgent === "assistant");
    if (g && g.getAttribute("aria-expanded") !== "true") g.click();
    document.querySelector('[data-choisir-version="${idVersionGmail}"]').click(); })()`);
  await attendre(800);
  emettre({ scenario: "melee-question", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.getElementById("reprise-continuer").click()`);
  await attendre(1200);
  emettre({ scenario: "melee", ...(await n.evaluer(MESURE)) });
  // Le MCP réservé : le pont est grisé, et le toucher ne fait rien.
  await aller(sidGmail);
  await ouvrirMenu(); await attendre(300); await deplier(); await attendre(200);
  await n.evaluer(`document.querySelector('[data-choisir-modele][data-outil="acp:opencode"]').click()`);
  await attendre(800);
  emettre({ scenario: "gmail", ...(await n.evaluer(MESURE)) });
  // Une équipe : pas de ligne.
  await aller(sidEquipe);
  emettre({ scenario: "equipe", ...(await n.evaluer(MESURE)) });
  // Sans favori : le lien vers Fournisseurs.
  await n.evaluer(`(async () => { for (const f of (await appel("GET", "/favoris")).favoris)
    await appel("POST", "/favoris/retrait", { outil: f.outil, modele: f.modele }); favorisConnus = null; })()`);
  await attendre(500);
  await aller(sid);
  await ouvrirMenu(); await attendre(300); await deplier(); await attendre(200);
  emettre({ scenario: "sans-favori", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.querySelector("[data-ouvrir-favoris]").click()`);
  await attendre(1000);
  emettre({ scenario: "vers-fournisseurs", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
