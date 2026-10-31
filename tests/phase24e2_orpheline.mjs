// Phase 24, tranche E2 — un défaut orphelin reste listé et coché dans le
// sous-menu « Version par défaut » (relecture #91, R4), dans un vrai
// Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_version_par_defaut_orpheline_page.py` compare.
//
// Usage : node tests/phase24e2_orpheline.mjs <url avec jeton> <id version orpheline>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idOrpheline] = process.argv.slice(2);
if (!url || !idOrpheline) {
  console.error("usage : node tests/phase24e2_orpheline.mjs <url> <id version orpheline>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Ouvrir le panneau Agents (menu Configuration → entrée Agents).
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1500);

  const visible = (sel) => `(() => {
    const e = document.querySelector(${JSON.stringify(sel)});
    return !!e && getComputedStyle(e).display !== "none" && e.getBoundingClientRect().height > 0;
  })()`;

  // 1. La liste montre la version orpheline, avec son badge et sa raison.
  emettre({
    scenario: "liste",
    badge: await evaluer(`(() => {
      const b = document.querySelector('#liste-versions [data-ouvrir-version="${idOrpheline}"] .statut-orpheline');
      return b ? { texte: b.textContent.trim(), titre: b.getAttribute("title") } : null;
    })()`),
  });

  // 2. Le sous-menu liste la version orpheline — elle est le défaut — et la
  //    coche (aria-pressed="true"), avec le badge « orpheline ».
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  emettre({
    scenario: "menu",
    entrees: await evaluer(`[...document.querySelectorAll("#menu-version-defaut button")].map((b) => ({ texte: b.textContent.trim(), valeur: b.dataset.versionDefaut ?? null, coche: b.getAttribute("aria-pressed"), badge: !!b.querySelector(".statut-orpheline") }))`),
  });
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);

  // 3. L'édition de la version orpheline dit pourquoi dans le formulaire ;
  //    « Annuler » referme et cache la raison.
  await evaluer(`document.querySelector('[data-ouvrir-version="${idOrpheline}"]').click()`);
  // L'ouverture sonde les modèles de l'outil avant de pré-remplir le
  // formulaire : on attend le marqueur de fin, et l'attente échoue bruyamment
  // s'il n'arrive pas (relecture #91, FAIBLE 2).
  for (let i = 0; i < 40; i += 1) {
    if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${idOrpheline}"`)) break;
    await attendre(100);
  }
  if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${idOrpheline}"`) !== true) {
    throw new Error("marqueur data-version-edition absent pour l'édition de " + idOrpheline);
  }
  emettre({
    scenario: "edition",
    raisonVisible: await evaluer(visible("#version-raison-orpheline")),
    raisonTexte: await evaluer(`document.getElementById("version-raison-orpheline").textContent.trim()`),
    // Le badge de la liste reste dans le DOM pendant l'édition : son title
    // doit dire exactement la même chose que la raison du formulaire
    // (relecture #91, U1 — une seule copie de la phrase, partagée).
    titreBadge: await evaluer(`(() => {
      const b = document.querySelector('#liste-versions [data-ouvrir-version="${idOrpheline}"] .statut-orpheline');
      return b ? b.getAttribute("title") : null;
    })()`),
    agentVide: await evaluer(`document.getElementById("version-agent").value === ""`),
  });
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  await attendre(300);
  emettre({
    scenario: "ferme",
    raisonVisible: await evaluer(visible("#version-raison-orpheline")),
    marqueurEfface: await evaluer(`!("versionEdition" in document.getElementById("formulaire-version").dataset)`),
  });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
