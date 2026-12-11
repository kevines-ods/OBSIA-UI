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
    barreVue: getComputedStyle(document.getElementById("barre-onglets")).display !== "none",
    largeurPage: document.documentElement.scrollWidth,
    // Sous « Options » ouvert, les champs suivent la ligne sans vide (2026-12-10 :
    // l'indentation du HTML, gardée par pre-wrap, faisait ~54 px de lignes vides).
    ecartOptions: document.getElementById("nouvelle-options").open
      ? Math.round(document.querySelector(".nouvelle-options-champs").getBoundingClientRect().top
        - document.querySelector("#nouvelle-options summary").getBoundingClientRect().bottom) : null,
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
    // Une valeur posée sans événement : rouvrir le volet la fait lire.
    await n.evaluer(`(() => { document.getElementById("nouveau-fournisseur").value = "acp";
      const d = document.getElementById("nouvelle-options"); d.open = false; d.open = true; })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:sans-evenement`, ...(await n.evaluer(MESURE)) });
    // Une version choisie : la ligne la nomme, seule.
    await n.evaluer(`(() => { const v = document.getElementById("nouveau-version");
      v.insertAdjacentHTML("beforeend", '<option value="essai-v">Version essai</option>');
      v.value = "essai-v"; v.dispatchEvent(new Event("change")); })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:version`, ...(await n.evaluer(MESURE)) });
    await n.evaluer(`(() => { const v = document.getElementById("nouveau-version"); v.value = "";
      v.querySelector("[value='essai-v']").remove(); v.dispatchEvent(new Event("change"));
      const f = document.getElementById("nouveau-fournisseur"); f.value = "openai_compat"; f.dispatchEvent(new Event("change")); })()`);
    await attendre(200);
    await n.evaluer(`document.getElementById("bouton-creer").click()`);
    await attendre(1500);
    emettre({ scenario: `${nom}:cree`, ...(await n.evaluer(MESURE)) });
  }
  // M3 : la version de départ de chaque agent, et le modèle dans la ligne.
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`document.getElementById("bouton-nouvelle").click()`);
  await attendre(1200);
  for (const agent of ["batisseur", "visionnaire"]) {
    const r = await n.evaluer(`(() => { const a = document.getElementById("nouveau-agent"); a.value = ${JSON.stringify(agent)};
      a.dispatchEvent(new Event("change"));
      return { version: document.getElementById("nouveau-version").value,
        resume: document.getElementById("resume-options").textContent.trim() }; })()`);
    emettre({ scenario: `depart-${agent}`, ...r });
  }
  // Un groupe inconnu est refusé, et le module n'est pas enregistré.
  const refus = await n.evaluer(`(() => { try { obsiaModules.declarer({ id: "mal-range", titre: "Mal rangé",
      element: "nulle-part", entree: true, groupe: "Travail", charger: () => undefined }); return "accepté"; }
    catch (e) { return e.message; } })()`);
  const enregistre = await n.evaluer(`obsiaModules.liste().some((m) => m.id === "mal-range")`);
  emettre({ scenario: "groupe-inconnu", refus, enregistre });
} finally {
  n.fermer();
}
