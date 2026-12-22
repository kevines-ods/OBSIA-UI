// La navigation attend la page chargée (tranche « la CI en parallèle »).
// Ne juge rien : une ligne JSON, `test_chromium_attend_la_page.py` compare.
//
// Usage : node tests/chromium_attend_la_page.mjs <url d'une page au script lent>

import { emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/chromium_attend_la_page.mjs <url>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  const debut = Date.now();
  await s("Page.navigate", { url });
  // Aucune attente ici, exprès : c'est `s` qui doit avoir attendu.
  emettre({ scenario: "apres-navigation", pret: await evaluer("window.pret ?? null"),
    etat: await evaluer("document.readyState"), ms: Date.now() - debut });
}

main()
  .catch((e) => { console.error(String(e && e.stack || e)); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer());
