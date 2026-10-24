// Phase 20, tranche D — une disposition par chantier (US-53), dans un vrai
// Chromium. Ne juge rien : une ligne JSON par état, `test_phase20d_page.py`
// compare.
//
// Usage : node tests/phase20d.mjs <url avec jeton> <carnet-alpha> <carnet-delta>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, carnetAlpha, carnetDelta] = process.argv.slice(2);
if (!url || !carnetAlpha || !carnetDelta) {
  console.error("usage : node tests/phase20d.mjs <url avec jeton> <carnet-alpha> <carnet-delta>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Les sessions sont créées par l'API réelle, depuis la page (le jeton est
  // celui de l'URL) : une par chantier, une sans chantier.
  const creees = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const alpha = await appel("POST", "/sessions", { chantier: ${JSON.stringify(carnetAlpha)} });
    const delta = await appel("POST", "/sessions", { chantier: ${JSON.stringify(carnetDelta)} });
    const sansChantier = await appel("POST", "/sessions", { agent: "assistant" });
    return { alpha: alpha.id, delta: delta.id, sansChantier: sansChantier.id,
             chantierAlpha: alpha.chantier, chantierDelta: delta.chantier,
             chantierSans: sansChantier.chantier };
  })()`);
  emettre({ scenario: "sessions-creees", ...creees });

  // 1. Au chargement, la session courante (la première) a le défaut global.
  emettre({ scenario: "chargement-defaut", ...(await evaluer(`(() => ({
    preset: presetCourant(),
    propre: typeof dispositionPropre !== "undefined" ? dispositionPropre : null,
  }))()`)) });

  // 2. Enregistrer une copie pour le chantier alpha, puis rouvrir la session
  //    alpha : la disposition du chantier s'applique.
  await evaluer(`(async () => {
    await fetch("/disposition", {
      method: "POST",
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
      body: JSON.stringify({ cible: "chantier:" + ${JSON.stringify(carnetAlpha)},
        preset: "trois-egales", colonnes: [["conversations"], ["fil"], ["mcp"]] }),
    });
  })()`);
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  emettre({ scenario: "chantier-alpha-regle", ...(await evaluer(`(() => ({
    preset: presetCourant(),
    propre: dispositionPropre,
    colonnes: JSON.stringify(dispositionCourante.colonnes),
  }))()`)) });

  // 3. Ouvrir la session delta (pas de copie) : le défaut global s'applique.
  await evaluer(`choisirSession(${JSON.stringify(creees.delta)})`);
  await attendre(800);
  emettre({ scenario: "chantier-delta-defaut", ...(await evaluer(`(() => ({
    preset: presetCourant(),
    propre: dispositionPropre,
  }))()`)) });

  // 4. Deux chantiers réglés différemment : régler delta aussi, rouvrir alpha,
  //    la disposition d'alpha revient.
  await evaluer(`(async () => {
    await fetch("/disposition", {
      method: "POST",
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
      body: JSON.stringify({ cible: "chantier:" + ${JSON.stringify(carnetDelta)},
        preset: "une-colonne-fil-seul", colonnes: [["fil"]] }),
    });
  })()`);
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  emettre({ scenario: "alpha-revient", ...(await evaluer(`(() => ({
    preset: presetCourant(),
    propre: dispositionPropre,
  }))()`)) });
  await evaluer(`choisirSession(${JSON.stringify(creees.delta)})`);
  await attendre(800);
  emettre({ scenario: "delta-sa-copie", ...(await evaluer(`(() => ({
    preset: presetCourant(),
    propre: dispositionPropre,
  }))()`)) });

  // 5. Modifier l'apparence dans alpha enregistre la copie du chantier :
  //    appliquerPreset poste avec la cible courante.
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  await evaluer(`obsiaModules.appliquerPreset("quatre-egales")`);
  await attendre(800);
  const apresPreset = await evaluer(`(async () => {
    const rep = await fetch("/disposition?cible=" + encodeURIComponent("chantier:" + ${JSON.stringify(carnetAlpha)}), {
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") },
    });
    return rep.json();
  })()`);
  emettre({ scenario: "preset-enregistre-par-chantier", preset: apresPreset.preset, propre: apresPreset.propre });

  // 6. Le bouton « Revenir au défaut » n'est visible qu'avec une copie propre.
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  emettre({ scenario: "bouton-defaut-visible", ...(await evaluer(`(() => {
    const b = document.getElementById("bouton-defaut-disposition");
    return { existe: !!b, visible: !!b && b.style.display !== "none" };
  })()`)) });
  await evaluer(`choisirSession(${JSON.stringify(creees.sansChantier)})`);
  await attendre(800);
  emettre({ scenario: "bouton-defaut-cache-sans-copie", ...(await evaluer(`(() => {
    const b = document.getElementById("bouton-defaut-disposition");
    return { existe: !!b, visible: !!b && b.style.display !== "none" };
  })()`)) });

  // 7. « Revenir au défaut » efface la copie et applique le défaut global.
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  await evaluer(`document.getElementById("bouton-defaut-disposition").click()`);
  await attendre(800);
  emettre({ scenario: "defaut-restauré", ...(await evaluer(`(async () => {
    const rep = await fetch("/disposition?cible=" + encodeURIComponent("chantier:" + ${JSON.stringify(carnetAlpha)}), {
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") },
    });
    const corps = await rep.json();
    return { preset: presetCourant(), propre: dispositionPropre,
             serveurPreset: corps.preset, serveurPropre: corps.propre };
  })()`)) });

  // 8. Une session sans chantier a sa copie keyed par la session.
  await evaluer(`choisirSession(${JSON.stringify(creees.sansChantier)})`);
  await attendre(800);
  await evaluer(`obsiaModules.appliquerPreset("trois-fil-centre")`);
  await attendre(800);
  const apresSansChantier = await evaluer(`(async () => {
    const rep = await fetch("/disposition?cible=" + encodeURIComponent("session:" + ${JSON.stringify(creees.sansChantier)}), {
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") },
    });
    return rep.json();
  })()`);
  emettre({ scenario: "session-sans-chantier", preset: apresSansChantier.preset, propre: apresSansChantier.propre });

  // 9. Au téléphone (390 px), l'ordre des modules suit la disposition du
  //    chantier ouvert (US-54) : delta est réglé en « une colonne, le fil
  //    seul » ; rouvrir delta et mesurer. Au téléphone il n'y a pas de
  //    `.colonne` : le fil est directement dans `#disposition`, les
  //    conversations repliées derrière ☰ (sans la classe `ouvert-mobile`).
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await attendre(400);
  await evaluer(`choisirSession(${JSON.stringify(creees.delta)})`);
  await attendre(800);
  emettre({ scenario: "telephone-ordre-chantier", ...(await evaluer(`(() => {
    const conteneur = document.getElementById("disposition");
    const fil = document.getElementById("module-fil");
    const gauche = document.getElementById("panneau-gauche");
    return {
      preset: presetCourant(),
      filDansDisposition: !!fil && fil.parentElement === conteneur,
      filVisible: !!fil && getComputedStyle(fil).display !== "none" && fil.getBoundingClientRect().height > 0,
      conversationsRepliees: !!gauche && !gauche.classList.contains("ouvert-mobile"),
    };
  })()`)) });

  // 10. Une alerte de copie corrompue est dite à l'ouverture du chantier.
  //     `chargerDispositionPourSession` garde la dernière cible : on change de
  //     session d'abord (alpha), on installe le mock, puis on rouvre delta.
  await evaluer(`choisirSession(${JSON.stringify(creees.alpha)})`);
  await attendre(800);
  emettre({ scenario: "alerte-dite", ...(await evaluer(`(async () => {
    const fetchReel = window.fetch;
    window.fetch = async (chemin, opts) => {
      if (String(chemin).startsWith("/disposition") && (!opts || !opts.method || opts.method === "GET")) {
        return new Response(JSON.stringify({
          preset: "deux-fil-large", colonnes: [["conversations"], ["fil"]],
          presets: ["deux-fil-large"], propre: false,
          alerte: "La disposition enregistrée pour « chantier:x » n'a pas la forme attendue. La disposition par défaut est affichée.",
        }), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      return fetchReel(chemin, opts);
    };
    await choisirSession(${JSON.stringify(creees.delta)});
    await new Promise((res) => setTimeout(res, 800));
    window.fetch = fetchReel;
    const message = document.getElementById("refus").textContent;
    return { message, annonce: message.includes("forme attendue") };
  })()`)) });
}

main().then(() => navigateur.fermer()).catch((e) => { console.error(e); navigateur?.fermer(); process.exit(1); });
