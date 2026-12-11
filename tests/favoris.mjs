// Les modèles favoris (cadrage des versions d'agent, 2026-12-09) : au panneau
// Fournisseurs, en tête — ajouter (outil, modèle suggéré par l'outil),
// retirer d'un bouton au nom accessible ; au téléphone.
// Usage : node tests/favoris.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const liste = document.getElementById("liste-favoris");
  const panneau = document.getElementById("fournisseurs");
  const section = document.getElementById("favoris");
  return {
    vu: panneau.style.display === "block",
    enTete: section && panneau.querySelector(".panel-body").firstElementChild === section,
    noms: [...liste.querySelectorAll("li .nom")].map((e) => e.textContent),
    boutons: [...liste.querySelectorAll("[data-favori-outil]")].map((b) => b.getAttribute("aria-label")),
    vide: liste.textContent.includes("Aucun favori"),
    outils: [...document.querySelectorAll("#favori-outil option")].map((o) => o.value),
    suggestions: [...document.querySelectorAll("#favori-modeles option")].map((o) => o.value),
    etat: document.getElementById("favori-etat").textContent,
    refus: (document.getElementById("refus") || {}).textContent || "",
  };
})()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1500);
  await n.evaluer(`fermerTiroir(); basculerModule("fournisseurs")`);
  await attendre(1200);
  emettre({ scenario: "ouvert", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`(() => { const s = document.getElementById("favori-outil"); s.value = "openai_compat";
    s.dispatchEvent(new Event("change")); document.getElementById("favori-modele").value = "modele-b";
    document.getElementById("bouton-ajouter-favori").click(); })()`);
  await attendre(800);
  emettre({ scenario: "ajoute", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.querySelector("#liste-favoris [data-favori-outil]").click()`);
  await attendre(800);
  emettre({ scenario: "retire", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
