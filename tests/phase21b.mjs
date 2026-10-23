// Phase 21, tranche B, dans un vrai Chromium : le choix d'effort d'une version,
// ses niveaux inactifs avec leur raison, l'enregistrement au changement.
// Ne juge rien : une ligne JSON par état, `test_phase21b.py` compare.
//
// Usage : node tests/phase21b.mjs <url avec jeton> <version a> <version b>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, a, b] = process.argv.slice(2);
if (!url || !a || !b) {
  console.error("usage : node tests/phase21b.mjs <url> <version a> <version b>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1500);

  const lire = (id) => evaluer(`(() => {
    const c = document.querySelector('[data-version-effort="${id}"]');
    return c ? { valeur: c.value, options: [...c.options].map((o) => ({ valeur: o.value, inactif: o.disabled, titre: o.title })) } : null;
  })()`);
  emettre({ scenario: "agents", a: await lire(a), b: await lire(b) });

  await evaluer(`(() => { const c = document.querySelector('[data-version-effort="${a}"]'); c.value = "faible"; c.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await attendre(1500);
  emettre({ scenario: "change", ...(await lire(a)) });
  emettre({ scenario: "fin" });
}

main()
  .catch((e) => { console.error(e); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer());
