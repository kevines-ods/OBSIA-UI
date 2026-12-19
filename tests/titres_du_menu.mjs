// M1 du chantier « le menu Conversations » (US-100, US-108) : la hiérarchie
// des titres du module, mesurée dans un vrai Chromium, au bureau puis au
// téléphone. Ce script ne juge rien : il imprime une ligne JSON par largeur ;
// `test_titres_du_menu_page.py` compare.
//
// Usage : node tests/titres_du_menu.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/titres_du_menu.mjs <url avec jeton>");
  process.exit(2);
}

// Le style calculé d'un élément : getComputedStyle vaut aussi pour un élément
// caché (le tiroir du téléphone), ce qui compte ici est la règle appliquée.
const MESURE = `(() => {
  const style = (el) => {
    if (!el) return null;
    const c = getComputedStyle(el);
    return { taille: parseFloat(c.fontSize), famille: c.fontFamily, graisse: c.fontWeight,
             couleur: c.color, trait: parseFloat(c.borderBottomWidth) || 0, couleurTrait: c.borderBottomColor,
             texte: el.textContent.trim() };
  };
  const panneau = document.getElementById("panneau-gauche");
  const titres = [...panneau.querySelectorAll(".sous-titre")];
  const nom = panneau.querySelector("#liste-sessions li .nom-conv:not([aria-current])")
    || panneau.querySelector("#liste-sessions li .nom-conv");
  const heure = panneau.querySelector("#liste-chantiers-gauche .bloc-nom .sous");
  // Relecture #345 : l'horodatage d'une conversation dépliée sous son chantier
  // (plusieurs conversations) n'avait aucune taille propre.
  const nomDeplie = panneau.querySelector(".sous-conversations .nom-conv");
  const heureDepliee = panneau.querySelector(".sous-conversations .sous");
  // La couleur de --text, lue sur un témoin : un titre doit l'avoir, pas celle
  // du second plan.
  const temoin = document.createElement("span");
  temoin.style.color = "var(--text)";
  panneau.appendChild(temoin);
  const couleurTexte = getComputedStyle(temoin).color;
  temoin.style.color = "var(--line-strong)";
  const couleurTraitAttendue = getComputedStyle(temoin).color;
  temoin.remove();
  return { titres: titres.map(style), nom: style(nom), heure: style(heure), couleurTexte, couleurTraitAttendue,
           nomDeplie: style(nomDeplie), heureDepliee: style(heureDepliee) };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return rep.json();
    };
    const libre = await appel("POST", "/sessions", {
      agent: "assistant", fournisseur: "openai_compat", modele: "test-model", nom: "session-simple",
    });
    const chantier = await appel("POST", "/sessions", {
      chantier: "PROJETS/alpha/carnets/2026-10-25-alpha.md", fournisseur: "openai_compat", modele: "test-model", nom: "conversation-alpha",
    });
    // Une seconde conversation sur le même carnet : le chantier déplie ses
    // conversations (US-85), avec leur horodatage.
    const seconde = await appel("POST", "/sessions", {
      chantier: "PROJETS/alpha/carnets/2026-10-25-alpha.md", fournisseur: "openai_compat", modele: "test-model", nom: "conversation-alpha-2",
    });
    return { libre: libre.id, chantier: chantier.id, seconde: seconde.id };
  })()`);
  emettre({ scenario: "sessions-creees", ...cree });
  await evaluer(`chargerSessions()`);
  await attendre(800);
  emettre({ scenario: "bureau", ...(await evaluer(MESURE)) });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await attendre(600);
  emettre({ scenario: "telephone", ...(await evaluer(MESURE)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
