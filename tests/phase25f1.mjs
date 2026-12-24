// Phase 25, tranche F1 — « Chantiers en cours » liste le chantier (US-73),
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_chantiers_en_cours_page.py` compare.
//
// Usage : node tests/phase25f1.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase25f1.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Créer les sessions via l'API :
  //   - s1 : sans chantier (session simple)
  //   - s2 : depuis le chantier alpha (première session du chantier)
  //   - s3 : depuis le chantier alpha aussi (deuxième, plus récente)
  //   - s4 : créée côté Python (magasin), sur l'**ancien** carnet de gamma —
  //     le dossier gamma a deux carnets `en cours`, `GET /chantiers` ne rend
  //     que le plus récent (le nouveau) ; la session est sur l'ancien.
  //     C'est le BLOQUANT remonté par la relecture PR #93. Le test Python
  //     transmet l'id de s4 au scénario « chantier-deux-carnets ».
  // Le chantier bêta n'a **aucune** session : sa ligne doit exister quand même.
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

  // Recharger la liste des sessions dans la page. Comme pour US-68 (relecture
  // PR #89, MOYEN 1) : on n'appelle PAS la fonction de rendu à la main —
  // c'est chargerSessions() qui doit appeler rendreChantiersEnCours() en
  // interne, et qui doit aussi mettre en cache la liste des chantiers.
  await evaluer(`chargerSessions()`);
  await attendre(800);

  // 1. « Chantiers en cours » liste les chantiers du coffre : une ligne par
  //    chantier (alpha ET bêta), le nom du chantier en titre — pas le nom de
  //    la session, pas le nom de l'agent.
  const listeChantiers = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    return {
      nombre: items.length,
      textes: items.map((li) => li.textContent.trim()),
      // Le bouton principal porte data-chantier (le carnet) : c'est le
      // chantier qui est visé, pas une session.
      carnets: items.map((li) => {
        const b = li.querySelector("button[data-chantier]");
        return b ? b.dataset.chantier : null;
      }),
      // Le nom du chantier en titre — depuis M3, la ligne du projet.
      titres: items.map((li) => {
        const n = li.querySelector(".nom-projet");
        return n ? n.textContent.trim() : null;
      }),
    };
  })()`);
  emettre({ scenario: "liste-chantiers", ...listeChantiers });

  // 2. La date et l'heure de la dernière session s'affichent sous le nom,
  //    au format local jj/mm/aaaa hh:mm. La ligne alpha porte la date de s3
  //    (la plus récente), la ligne bêta dit « aucune session ».
  const dates = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    return items.map((li) => {
      const b = li.querySelector("button[data-chantier]");
      const sous = li.querySelector(".bloc-nom .sous");
      return {
        carnet: b ? b.dataset.chantier : null,
        dossier: b ? b.title : null,
        sousTitre: sous ? sous.textContent.trim() : null,
      };
    });
  })()`);
  emettre({ scenario: "dates-chantiers", dates });

  // 3. Les gestes renommer/supprimer ne sont présents que sur les lignes avec
  //    session (alpha oui, bêta non) — et ils visent la dernière session.
  const gestes = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    return items.map((li) => {
      const b = li.querySelector("button[data-chantier]");
      const renommer = li.querySelector("button[data-renommer-session]");
      const supprimer = li.querySelector("button[data-supprimer-session]");
      return {
        carnet: b ? b.dataset.chantier : null,
        avecRenommer: !!renommer,
        avecSupprimer: !!supprimer,
        idRenommer: renommer ? renommer.dataset.renommerSession : null,
        idSupprimer: supprimer ? supprimer.dataset.supprimerSession : null,
      };
    });
  })()`);
  emettre({ scenario: "gestes-chantiers", gestes });

  // 4. Le tri : le chantier avec la session la plus récente en premier
  //    (alpha avant bêta).
  const ordre = await evaluer(`(() => {
    return [...document.querySelectorAll("#liste-chantiers-gauche li button[data-chantier]")]
      .map((b) => b.dataset.chantier);
  })()`);
  emettre({ scenario: "ordre-chantiers", ordre });

  // 5. Un clic sur la ligne alpha rouvre la **dernière session** du chantier
  //    (s3, pas s2).
  const avant = await evaluer(`idSessionCourante`);
  await evaluer(`(() => {
    const b = [...document.querySelectorAll("#liste-chantiers-gauche button[data-chantier]")]
      .find((x) => x.dataset.chantier.includes("alpha"));
    if (b) b.click();
  })()`);
  await attendre(800);
  const apres = await evaluer(`idSessionCourante`);
  emettre({ scenario: "clic-chantier-avec-session", avant, apres });

  // 6. aria-current marque la ligne du chantier de la session ouverte.
  const ariaCourant = await evaluer(`(() => {
    const b = document.querySelector('#liste-chantiers-gauche button[data-chantier][aria-current="true"]');
    return {
      courant: idSessionCourante,
      ariaCurrentCarnet: b ? b.dataset.chantier : null,
      ariaCurrentPresent: !!b,
    };
  })()`);
  emettre({ scenario: "aria-current", ...ariaCourant });

  // 7. Un clic sur la ligne bêta (sans session) ouvre une **session neuve**
  //    sur ce chantier : un POST /sessions avec le carnet de bêta, la session
  //    courante change, et le nombre de sessions augmente d'exactement 1.
  const avantBeta = await evaluer(`(async () => {
    const rep = await fetch("/sessions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
    const { sessions } = await rep.json();
    return { courant: idSessionCourante, nombreSessions: sessions.length };
  })()`);
  await evaluer(`(() => {
    // Le chantier bêta s'écrit avec un accent : on le désigne par son dossier.
    const b = [...document.querySelectorAll("#liste-chantiers-gauche button[data-chantier]")]
      .find((x) => x.dataset.chantier.includes("êta") || x.dataset.chantier.includes("beta"));
    if (b) b.click();
  })()`);
  await attendre(1200);
  const apresBeta = await evaluer(`(async () => {
    const courant = idSessionCourante;
    const rep = await fetch("/sessions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
    const { sessions } = await rep.json();
    const s = sessions.find((x) => x.id === courant);
    return { courant, chantier: s ? s.chantier : null, nombreSessions: sessions.length };
  })()`);
  emettre({ scenario: "clic-chantier-sans-session", avant: avantBeta.courant, nombreAvant: avantBeta.nombreSessions, ...apresBeta });

  // 8. « Sessions » ne liste toujours que les sessions sans chantier (US-68
  //    inchangé sur ce point).
  const listeSessions = await evaluer(`(() => {
    const ids = [...document.querySelectorAll("#liste-sessions button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    const closes = [...document.querySelectorAll("#liste-conversations-closes button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    return { ids, closes };
  })()`);
  emettre({ scenario: "liste-sessions", ...listeSessions });

  // 9. Régression BLOQUANT relecture PR #93 : le chantier gamma a **deux**
  //    carnets `en cours` dans le même dossier. `GET /chantiers` ne rend que
  //    le plus récent (le nouveau) ; la session s4 est sur l'ancien. La
  //    ligne gamma doit quand même porter la date de s4 (pas « aucune
  //    session »), le clic doit rouvrir s4, et `data-chantier` doit porter
  //    le **nouveau** carnet (celui que le serveur rend).
  const gamma = await evaluer(`(() => {
    const items = [...document.querySelectorAll("#liste-chantiers-gauche > li")];
    const li = items.find((x) => {
      const b = x.querySelector("button[data-chantier]");
      return b && b.dataset.chantier.includes("gamma");
    });
    if (!li) return { present: false };
    const b = li.querySelector("button[data-chantier]");
    const sous = li.querySelector(".bloc-nom .sous");
    return {
      present: true,
      carnet: b.dataset.chantier,
      dossier: b.title,
      sousTitre: sous ? sous.textContent.trim() : null,
      ouvrirSession: b.dataset.ouvrirSession || null,
      avecRenommer: !!li.querySelector("button[data-renommer-session]"),
    };
  })()`);
  emettre({ scenario: "chantier-deux-carnets", ...gamma });

  // 10. Le clic sur la ligne gamma rouvre s4 (la session sur l'ancien
  //     carnet), pas une session neuve.
  const avantGamma = await evaluer(`idSessionCourante`);
  await evaluer(`(() => {
    const li = [...document.querySelectorAll("#liste-chantiers-gauche > li")]
      .find((x) => {
        const b = x.querySelector("button[data-chantier]");
        return b && b.dataset.chantier.includes("gamma");
      });
    if (li) {
      // Clic sur le bloc-nom (pas sur le bouton) pour vérifier que toute la
      // ligne est cliquable (FAIBLE 1 de la relecture).
      const bloc = li.querySelector(".bloc-nom");
      if (bloc) bloc.click();
    }
  })()`);
  await attendre(800);
  const apresGamma = await evaluer(`idSessionCourante`);
  emettre({ scenario: "clic-chantier-deux-carnets", avant: avantGamma, apres: apresGamma });

  // 11. FAIBLE résiduel relecture PR #93 : une session dont le carnet est
  //     passé à `clos` (delta) ne doit apparaître dans aucune des deux
  //     sections sans la correction — elle doit être listée dans « Sessions »,
  //     depuis M6 (US-107) dans « Conversations closes ».
  //     s5 est créée côté Python sur le carnet clos de delta.
  const sessionsOrphelines = await evaluer(`(() => {
    const ids = [...document.querySelectorAll("#liste-sessions button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    const chantiersIds = [...document.querySelectorAll("#liste-chantiers-gauche > li > .bloc-nom button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    const closesIds = [...document.querySelectorAll("#liste-conversations-closes button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession);
    return { idsSessions: ids, idsChantiers: chantiersIds, idsCloses: closesIds };
  })()`);
  emettre({ scenario: "sessions-orphelines", ...sessionsOrphelines });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
