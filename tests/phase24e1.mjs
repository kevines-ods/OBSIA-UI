// Phase 24, tranche E1 — le raisonnement se distingue, le modèle se lit sous
// Envoyer (US-64, US-65), dans un vrai Chromium. Ne juge rien : une ligne JSON
// par mesure, `test_raisonnement_et_modele_page.py` compare.
//
// Usage : node tests/phase24e1.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/phase24e1.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Créer une session avec fournisseur et modèle explicites, lancer un tour
  // qui produit du raisonnement (le faux serveur openai envoie du
  // reasoning_content), attendre la fin du tour.
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const session = await appel("POST", "/sessions", {
      agent: "assistant", fournisseur: "openai_compat", modele: "test-model",
    });
    await appel("POST", "/sessions/" + session.id + "/tours", { instruction: "Bonjour" });
    // Attendre la fin du tour (polling).
    for (let i = 0; i < 50; i++) {
      const etat = await appel("GET", "/sessions/" + session.id);
      if (etat.tours && etat.tours.length && etat.tours[etat.tours.length - 1].termine) {
        return { id: session.id, fournisseur: session.fournisseur, modele: session.modele,
                 raisonnement: etat.tours[etat.tours.length - 1].raisonnement || "",
                 reponse: etat.tours[etat.tours.length - 1].reponse || "" };
      }
      await new Promise((r) => setTimeout(r, 200));
    }
    return { id: session.id, erreur: "tour jamais terminé" };
  })()`);
  emettre({ scenario: "session-cree", ...cree });

  // Recharger la liste des sessions (la session a été créée via l'API, la
  // page ne la connaît pas encore), puis ouvrir la session dans la page.
  await evaluer(`chargerSessions()`);
  await attendre(500);
  await evaluer(`choisirSession(${JSON.stringify(cree.id)})`);
  await attendre(1000);

  // 1. Mesurer la couleur du raisonnement déplié (body + summary) et celle
  //    de la réponse.
  const couleurs = await evaluer(`(() => {
    const details = document.querySelector(".reasoning-fold");
    if (details) details.open = true;
    const body = document.querySelector(".reasoning-body");
    const summary = document.querySelector(".reasoning-fold summary");
    const reponse = document.querySelector("#tache .panel-body");
    const couleurRaisonnement = body ? getComputedStyle(body).color : null;
    const couleurSummary = summary ? getComputedStyle(summary).color : null;
    const couleurReponse = reponse ? getComputedStyle(reponse).color : null;
    // Le fond du .reasoning-body est transparent : le fond effectif est celui
    // du .reasoning-fold parent (qui porte --surface-2).
    let fondRaisonnement = body ? getComputedStyle(body).backgroundColor : null;
    if (body && fondRaisonnement === "rgba(0, 0, 0, 0)") {
      const parent = body.closest(".reasoning-fold");
      if (parent) fondRaisonnement = getComputedStyle(parent).backgroundColor;
    }
    return {
      raisonnementPresent: !!body,
      summaryPresent: !!summary,
      reponsePresent: !!reponse,
      couleurRaisonnement,
      couleurSummary,
      couleurReponse,
      fondRaisonnement,
      texteRaisonnement: body ? body.textContent.slice(0, 80) : null,
    };
  })()`);
  emettre({ scenario: "couleurs", ...couleurs });

  // 2. Mesurer le texte sous le bouton « Envoyer ».
  const sousEnvoyer = await evaluer(`(() => {
    const zone = document.getElementById("modele-courant");
    const bouton = document.getElementById("bouton-lancer");
    if (!zone) return { zoneExiste: false };
    const rz = zone.getBoundingClientRect();
    const rb = bouton.getBoundingClientRect();
    return {
      zoneExiste: true,
      texte: zone.textContent.trim(),
      sousLeBouton: rz.top >= rb.bottom - 1,
      visible: rz.height > 0 && getComputedStyle(zone).display !== "none",
    };
  })()`);
  emettre({ scenario: "sous-envoyer", ...sousEnvoyer });

  // 3. Le placeholder du textarea ne porte pas le modèle.
  const placeholder = await evaluer(`(() => {
    const zone = document.getElementById("instruction");
    return { placeholder: zone.placeholder };
  })()`);
  emettre({ scenario: "placeholder", ...placeholder });

  // 4. Sans session ouverte : la zone sous Envoyer dit « aucune session » ou
  //    reste vide. On ferme la session courante côté page.
  const sansSession = await evaluer(`(() => {
    // Simuler l'absence de session : vider la liste et rendre.
    const sauv = derniereListeSessions;
    derniereListeSessions = [];
    idSessionCourante = null;
    if (typeof afficherModeleCourant === "function") afficherModeleCourant();
    const zone = document.getElementById("modele-courant");
    const texte = zone ? zone.textContent.trim() : null;
    // Restaurer.
    derniereListeSessions = sauv;
    return { texteSansSession: texte };
  })()`);
  emettre({ scenario: "sans-session", ...sansSession });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
