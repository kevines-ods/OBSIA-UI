// Phase 24, tranche E3 — le module Conversations liste le réel (US-68),
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_phase24e3_page.py` compare.
//
// Usage : node tests/phase24e3.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase24e3.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Créer trois sessions via l'API :
  //   - s1 : sans chantier (session simple)
  //   - s2 : depuis le chantier alpha (première session du chantier)
  //   - s3 : depuis le chantier alpha aussi (deuxième, plus récente)
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const carnet = "0-PROJETS/alpha/carnets/2026-10-25-alpha.md";
    const s1 = await appel("POST", "/sessions", {
      agent: "assistant", fournisseur: "openai_compat", modele: "test-model", nom: "session-simple",
    });
    // Laisser un écart de temps pour que "cree" distingue s2 de s3.
    await new Promise((r) => setTimeout(r, 1100));
    const s2 = await appel("POST", "/sessions", {
      chantier: carnet, fournisseur: "openai_compat", modele: "test-model", nom: "chantier-v1",
    });
    await new Promise((r) => setTimeout(r, 1100));
    const s3 = await appel("POST", "/sessions", {
      chantier: carnet, fournisseur: "openai_compat", modele: "test-model", nom: "chantier-v2",
    });
    return { s1: s1.id, s2: s2.id, s3: s3.id, carnet };
  })()`);
  emettre({ scenario: "sessions-creees", ...cree });

  // Recharger la liste des sessions et les chantiers dans la page.
  await evaluer(`chargerSessions()`);
  await evaluer(`chargerChantiersGauche()`);
  await attendre(800);

  // 1. La section « Sessions » ne liste que les sessions sans chantier.
  const listeSessions = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-sessions li")];
    return {
      nombre: items.length,
      textes: items.map((li) => li.textContent.trim()),
      ids: items.map((li) => {
        const b = li.querySelector("button[data-ouvrir-session]");
        return b ? b.dataset.ouvrirSession : null;
      }),
    };
  })()`);
  emettre({ scenario: "liste-sessions", ...listeSessions });

  // 2. La section « Chantiers en cours » liste la dernière session de chaque
  //    chantier (s3, pas s2), avec un bouton qui ouvre la session.
  const listeChantiers = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche li")];
    return {
      nombre: items.length,
      textes: items.map((li) => li.textContent.trim()),
      // Le bouton porte data-ouvrir-session (ouvre la session) — pas
      // data-chantier (qui ouvrirait un nouveau chantier).
      idsSession: items.map((li) => {
        const b = li.querySelector("button[data-ouvrir-session]");
        return b ? b.dataset.ouvrirSession : null;
      }),
      idsChantier: items.map((li) => {
        const b = li.querySelector("button[data-chantier]");
        return b ? b.dataset.chantier : null;
      }),
    };
  })()`);
  emettre({ scenario: "liste-chantiers", ...listeChantiers });

  // 3. Un clic sur une ligne de « Chantiers en cours » ouvre la session
  //    correspondante dans le fil.
  const avant = await evaluer(`idSessionCourante`);
  await evaluer(`(() => {
    const b = document.querySelector("#liste-chantiers-gauche button[data-ouvrir-session]");
    if (b) b.click();
  })()`);
  await attendre(800);
  const apres = await evaluer(`idSessionCourante`);
  emettre({ scenario: "clic-chantier", avant, apres });

  // 4. Une session sous chantier n'apparaît plus dans « Sessions ».
  const encoreLa = await evaluer(`(() => {
    const ids = [...document.querySelectorAll("#liste-sessions button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    return { ids };
  })()`);
  emettre({ scenario: "sessions-apres", ...encoreLa });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
