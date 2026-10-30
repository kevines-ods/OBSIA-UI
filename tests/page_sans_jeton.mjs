// Rafraîchir la page ne redemande pas le jeton.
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
  await n.s("Page.navigate", { url });
  emettre({ scenario: "premier", ...(await sonder()) });
  await n.s("Page.reload", {});
  await attendre(300);
  emettre({ scenario: "rafraichi", ...(await sonder()) });
} finally {
  n.fermer();
}
