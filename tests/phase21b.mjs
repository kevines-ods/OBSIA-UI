// Phase 21, tranche B, dans un vrai Chromium : le choix d'effort d'une version,
// ses niveaux inactifs avec leur raison, l'enregistrement au changement.
// Ne juge rien : une ligne JSON par état, `test_effort_de_reflexion.py` compare.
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

  // Tranche E2 (US-66) : le réglage d'effort vit dans le formulaire
  // d'édition — un clic sur le nom de la version l'ouvre, pré-rempli.
  const ouvrirEdition = async (id) => {
    await evaluer(`document.querySelector('[data-ouvrir-version="${id}"]').click()`);
    // L'ouverture sonde les modèles de l'outil avant de pré-remplir le
    // formulaire, et celui-ci peut déjà être ouvert sur une autre version :
    // on attend le marqueur de fin posé sur l'édition visée, pas un délai.
    for (let i = 0; i < 40; i += 1) {
      if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${id}"`)) break;
      await attendre(100);
    }
    // L'attente doit échouer bruyamment : un marqueur qui n'arrive jamais est
    // un formulaire ouvert sans preuve, pas un succès (relecture #91, FAIBLE 2).
    if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${id}"`) !== true) {
      throw new Error("marqueur data-version-edition absent pour l'édition de " + id);
    }
  };
  const lire = () => evaluer(`(() => {
    const c = document.getElementById("version-effort");
    return c ? { valeur: c.value, options: [...c.options].map((o) => ({ valeur: o.value, inactif: o.disabled, titre: o.title })) } : null;
  })()`);
  await ouvrirEdition(a);
  const luA = await lire();
  await ouvrirEdition(b);
  emettre({ scenario: "agents", a: luA, b: await lire() });

  await ouvrirEdition(a);
  await evaluer(`(() => { const c = document.getElementById("version-effort"); c.value = "faible"; c.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await attendre(1500);
  emettre({ scenario: "change", ...(await lire()) });
  emettre({ scenario: "fin" });
}

main()
  .catch((e) => { console.error(e); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer());
