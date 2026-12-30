// Phase 24, tranche E3 — le module Conversations liste le réel (US-68),
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_module_conversations_page.py` compare.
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
  //   - s3 : depuis le chantier alpha aussi — depuis M3 (US-104), la même
  //     conversation que s2 : une par carnet, la demande y ramène
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const carnet = "PROJETS/alpha/carnets/2026-10-25-alpha.md";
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

  // Recharger la liste des sessions dans la page. US-68 (relecture PR #89,
  // MOYEN 1) : on n'appelle PAS chargerChantiersGauche() à la main — c'est
  // chargerSessions() qui doit appeler rendreChantiersEnCours() en interne.
  // Si cette ligne disparaissait de app.html, le test devrait tomber.
  await evaluer(`chargerSessions()`);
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

  // 2. US-73 (phase 25, tranche F1, amende US-68) : la section « Chantiers en
  //    cours » liste les chantiers du coffre — le nom du chantier en titre,
  //    la date de la dernière session en dessous. Le bouton porte
  //    data-chantier (l'identité de la ligne) et, avec une session,
  //    data-ouvrir-session (le clic rouvre la dernière session).
  const listeChantiers = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    return {
      nombre: items.length,
      textes: items.map((li) => li.textContent.trim()),
      // Le nom du chantier : depuis M3, le titre du projet.
      titres: items.map((li) => {
        const n = li.querySelector(".nom-projet");
        return n ? n.textContent.trim() : null;
      }),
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

  // 3. Un clic sur une ligne de « Chantiers en cours » rouvre la dernière
  //    session du chantier dans le fil.
  const avant = await evaluer(`idSessionCourante`);
  await evaluer(`(() => {
    const b = document.querySelector("#liste-chantiers-gauche .carnets-du-projet .bloc-nom button[data-ouvrir-session]");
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

  // 5. Les lignes « Chantiers en cours » portent les gestes renommer/supprimer
  //    (relecture PR #89, MOYEN 2 : une session sous chantier doit rester
  //    renommable et supprimable depuis l'interface).
  const gestes = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    return {
      nombre: items.length,
      avecRenommer: items.filter((li) => li.querySelector("button[data-renommer-session]")).length,
      avecSupprimer: items.filter((li) => li.querySelector("button[data-supprimer-session]")).length,
      idsRenommer: items.map((li) => {
        const b = li.querySelector("button[data-renommer-session]");
        return b ? b.dataset.renommerSession : null;
      }),
      idsSupprimer: items.map((li) => {
        const b = li.querySelector("button[data-supprimer-session]");
        return b ? b.dataset.supprimerSession : null;
      }),
    };
  })()`);
  emettre({ scenario: "gestes-chantiers", ...gestes });

  // 6. aria-current suit la session choisie (relecture PR #89, MOYEN 3) :
  //    après le clic sur la ligne de chantier (fait plus haut), la ligne
  //    correspondante porte aria-current="true" (US-73 : sur le bouton du
  //    chantier, qui porte aussi data-ouvrir-session avec une session).
  const ariaCourant = await evaluer(`(() => {
    const b = document.querySelector('#liste-chantiers-gauche button[data-chantier][aria-current="true"]');
    return {
      courant: idSessionCourante,
      ariaCurrentId: b ? b.dataset.ouvrirSession : null,
      ariaCurrentCarnet: b ? b.dataset.chantier : null,
      ariaCurrentPresent: !!b,
    };
  })()`);
  emettre({ scenario: "aria-current", ...ariaCourant });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
