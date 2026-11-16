// Phase 24, tranche E1 — le raisonnement se distingue (US-64), et sous
// « Envoyer » la version de l'agent et le niveau d'autorisation se trouvent
// côte à côte, le nom du modèle ayant disparu (US-65 retiré), dans un vrai
// Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_raisonnement_et_modele_page.py` compare.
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

  // 2. Mesurer la rangée sous le bouton « Envoyer » : la version de l'agent
  //    et le niveau d'autorisation y sont, côte à côte ; le nom du modèle
  //    (US-65) n'est plus affiché.
  const sousEnvoyer = await evaluer(`(() => {
    const envoyer = document.getElementById("bouton-lancer");
    const plus = document.getElementById("bouton-options");
    const menu = document.getElementById("menu-options");
    const version = document.getElementById("choix-version");
    const niveau = document.getElementById("choix-niveau");
    const re = envoyer ? envoyer.getBoundingClientRect() : null;
    const rp = plus ? plus.getBoundingClientRect() : null;
    // Le choix de version est caché quand il n'y a qu'une version
    // possible, et le menu « + » l'abrite : on relève l'état réel AVANT
    // de forcer l'ouverture du menu — sinon la mesure prouverait la
    // géométrie d'un sélecteur que la page n'affiche peut-être pas
    // (relecture #134).
    const versionVisible = version ? !version.hidden : false;
    const sauvMenu = menu ? menu.hidden : null;
    const sauvVersion = version ? version.hidden : null;
    if (menu) menu.hidden = false;
    if (version) version.hidden = false;
    const rv = version ? version.getBoundingClientRect() : null;
    const rn = niveau ? niveau.getBoundingClientRect() : null;
    if (menu) menu.hidden = sauvMenu;
    if (version) version.hidden = sauvVersion;
    return {
      versionVisible,
      modeleCourantAbsent: !document.getElementById("modele-courant"),
      memeRangee: !!version && !!niveau && version.parentElement === niveau.parentElement,
      dansMenuPlus: !!version && !!menu && menu.contains(version),
      ouvertsParLePlus: !!plus && plus.getAttribute("aria-controls") === "menu-options",
      plusEtEnvoyerAlignes: !!re && !!rp && Math.abs(re.top - rp.top) < 2,
      coteACote: !!rv && !!rn && rv.width > 0 && rn.width > 0 && Math.abs(rv.top - rn.top) < 2,
      niveauActif: !!niveau && !niveau.disabled,
    };
  })()`);
  emettre({ scenario: "sous-envoyer", ...sousEnvoyer });

  // 3. Le placeholder du textarea ne porte pas le modèle.
  const placeholder = await evaluer(`(() => {
    const zone = document.getElementById("instruction");
    return { placeholder: zone.placeholder };
  })()`);
  emettre({ scenario: "placeholder", ...placeholder });

  // 4. Sans session ouverte : le choix de version est caché.
  const sansSession = await evaluer(`(() => {
    // Simuler l'absence de session : vider la liste et rendre.
    const sauv = derniereListeSessions;
    const sauvId = idSessionCourante;
    derniereListeSessions = [];
    idSessionCourante = null;
    if (typeof afficherChoixVersionCourante === "function") afficherChoixVersionCourante();
    const versionCachee = document.getElementById("choix-version").hidden;
    // Restaurer.
    derniereListeSessions = sauv;
    idSessionCourante = sauvId;
    return { versionCachee };
  })()`);
  emettre({ scenario: "sans-session", ...sansSession });

  navigateur.fermer();
}

main().catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
