// Le « + » d'Envoyer en lignes (2026-12-13) : chaque réglage est une ligne de
// même charpente — libellé à gauche, valeur à droite, chevron —, même bord
// gauche, même hauteur, au téléphone comme au bureau ; le niveau se choisit
// depuis sa ligne. Usage : node tests/plus_en_lignes.mjs <url avec jeton> <id session>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
const LIGNES = ["titre-agents-session", "titre-modeles-session", "titre-niveau", "titre-joindre", "ligne-contexte"];
const SOUS = ["liste-agents-session", "liste-modeles-session", "liste-niveau", "liste-joindre"];
const MESURE = `(() => {
  const visible = (x) => !!x && x.getClientRects().length > 0;
  const lignes = ${JSON.stringify(LIGNES)}.map((id) => {
    const e = document.getElementById(id); if (!visible(e)) return { id, visible: false };
    const r = e.getBoundingClientRect();
    const t = (sel) => { const x = e.querySelector(sel); return x ? x.textContent.trim() : null; };
    return { id, visible: true, gauche: Math.round(r.left), hauteur: Math.round(r.height),
             libelle: t(".ligne-libelle"), valeur: t(".ligne-valeur"), chevron: !!e.querySelector(".ligne-chevron") || !!e.querySelector("button") };
  });
  // Le retrait des sous-listes dépliées : le premier choix commence à droite
  // du libellé de sa ligne, de la même valeur pour toutes.
  const retraits = ${JSON.stringify(SOUS)}.map((id) => { const u = document.getElementById(id); if (!visible(u)) return null;
    const premier = [...u.querySelectorAll(".nom-version, .ou")].find(visible); const ligne = document.getElementById(id.replace("liste-", "titre-"));
    const libelle = ligne && ligne.querySelector(".ligne-libelle");
    return premier && libelle ? Math.round(premier.getBoundingClientRect().left - libelle.getBoundingClientRect().left) : null; });
  const niveau = document.getElementById("choix-niveau");
  return { lignes, retraits, selectVisible: visible(niveau), selectValeur: niveau.value,
           choixNiveau: [...document.querySelectorAll("#liste-niveau [data-niveau]")].filter(visible)
             .map((b) => ({ niveau: b.dataset.niveau, texte: b.textContent.trim(), presse: b.getAttribute("aria-pressed") })) };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [format, w, h, mobile] of [["telephone", 390, 844, true], ["bureau", 1280, 900, false]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: w, height: h, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(1800);
    await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
    await attendre(1200);
    await n.evaluer(`document.getElementById("bouton-options").click()`);
    await attendre(400);
    emettre({ scenario: `${format}-ouvert`, ...(await n.evaluer(MESURE)) });
    if (format === "telephone") {
      await n.evaluer(`["titre-agents-session","titre-modeles-session","titre-niveau","titre-joindre"].forEach((i) => document.getElementById(i).click())`);
      await attendre(300);
      emettre({ scenario: "tout-deplie", ...(await n.evaluer(MESURE)) });
      await n.evaluer(`["titre-agents-session","titre-modeles-session","titre-niveau","titre-joindre"].forEach((i) => document.getElementById(i).click())`);
      await attendre(200);
      await n.evaluer(`document.getElementById("titre-niveau").click()`);
      await attendre(200);
      emettre({ scenario: "niveau-deplie", ...(await n.evaluer(MESURE)) });
      await n.evaluer(`document.querySelector('#liste-niveau [data-niveau="confiance"]').click()`);
      await attendre(800);
      emettre({ scenario: "niveau-choisi", ...(await n.evaluer(MESURE)) });
    }
  }
} finally {
  n.fermer();
}
