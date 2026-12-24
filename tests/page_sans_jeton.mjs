// Rafraîchir la page ne redemande pas le jeton.
// Et un script qui n'est pas un fichier de l'interface ne s'y exécute pas :
// le jeton vit dans le navigateur, un script injecté le lirait.
// Usage : node tests/page_sans_jeton.mjs <url avec jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const ETAT = `({ adresse: location.href, conversations: typeof derniereListeSessions === "undefined" ? -1 : derniereListeSessions.length,
  refus: (document.body.innerText.match(/jeton manquant/i) || []).length })`;
// Attendre un état, pas une durée : un runner chargé ne fait pas tomber l'épreuve.
const sonder = async (delai = 15000) => {
  const fin = Date.now() + delai;
  let e = { conversations: -1 };
  while (Date.now() < fin) {
    try { e = await n.evaluer(ETAT); } catch { /* page en cours de chargement */ }
    if (e.conversations > 0 || e.refus > 0) break;
    await attendre(200);
  }
  return e;
};
const n = await ouvrirNavigateur();
try {
  // Posé avant tout script de la page : ce que la politique refuse, dès l'amorce.
  await n.s("Page.enable", {});
  await n.s("Page.addScriptToEvaluateOnNewDocument", { source: `window.__refus = [];
    document.addEventListener("securitypolicyviolation", (e) => window.__refus.push(e.effectiveDirective + " " + e.blockedURI));` });
  await n.s("Page.navigate", { url });
  emettre({ scenario: "premier", ...(await sonder()) });
  await n.s("Page.reload", {});
  await attendre(300);
  emettre({ scenario: "rafraichi", ...(await sonder()) });
  const amorce = await n.evaluer("window.__refus");
  // Chaque voie d'injection, dans la vraie page servie. Un script de
  // l'interface, chargé de la même façon, sert de témoin.
  await n.evaluer(`(() => {
    window.__execute = [];
    const poser = (balise, attributs, texte) => {
      const e = document.createElement(balise);
      for (const [nom, valeur] of Object.entries(attributs)) e.setAttribute(nom, valeur);
      if (texte) e.textContent = texte;
      document.body.append(e);
      return e;
    };
    poser("script", {}, "window.__execute.push('en-ligne')");
    poser("script", { src: "data:text/javascript,window.__execute.push('data')" });
    poser("script", { src: URL.createObjectURL(new Blob(["window.__execute.push('blob')"], { type: "text/javascript" })) });
    document.body.insertAdjacentHTML("beforeend", '<img src="data:," onerror="window.__execute.push(&quot;gestionnaire&quot;)">');
    poser("a", { href: "javascript:void window.__execute.push('lien')" }, "x").click();
    poser("object", { data: "data:text/html,x" });
    poser("base", { href: "https://exemple.invalid/" });
    poser("script", { src: "/jauge.js?temoin" }).onload = () => window.__execute.push("temoin");
  })()`);
  await attendre(1500);
  emettre({ scenario: "injection", amorce, ...(await n.evaluer(
    "({ execute: window.__execute, refus: window.__refus, base: document.baseURI })")) });
} finally {
  n.fermer();
}
