// M1 du chantier « le menu Conversations » (US-100, US-108) : la hiérarchie
// des titres du module, mesurée dans un vrai Chromium, au bureau puis au
// téléphone. Ce script ne juge rien : il imprime une ligne JSON par largeur ;
// `test_titres_du_menu_page.py` compare.
//
// Usage : node tests/titres_du_menu.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur, toutDeplier } from "./chromium.mjs";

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
  // Relecture #345 : l'horodatage d'une ligne sous son projet n'avait aucune
  // taille propre — depuis M3, la ligne d'un carnet.
  const nomDeplie = panneau.querySelector(".carnets-du-projet .nom-conv");
  const heureDepliee = panneau.querySelector(".carnets-du-projet .sous");
  // La couleur de --text, lue sur un témoin : un titre doit l'avoir, pas celle
  // du second plan.
  const temoin = document.createElement("span");
  temoin.style.color = "var(--text)";
  panneau.appendChild(temoin);
  const couleurTexte = getComputedStyle(temoin).color;
  temoin.style.color = "var(--line-strong)";
  const couleurTraitAttendue = getComputedStyle(temoin).color;
  temoin.remove();
  // M1b (US-109) : le titre du module, l'horodatage d'une session, le retour
  // à la ligne d'un nom long, et le début du texte de l'horodatage aligné sur
  // celui du nom qu'il suit (mesuré à l'écran : le panneau doit être visible).
  const titreModule = panneau.querySelector(".tete-gauche .titre");
  const casse = titreModule ? getComputedStyle(titreModule).textTransform : null;
  const heureSession = panneau.querySelector("#liste-sessions li .sous");
  const long = [...panneau.querySelectorAll("#liste-sessions .nom-conv")].find((b) => b.textContent.includes("très long"));
  // Le nombre de lignes du texte : les hauts distincts de ses rectangles.
  const lignesDe = (el) => {
    const r = document.createRange();
    r.selectNodeContents(el);
    return new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size;
  };
  const debutTexte = (el) => {
    if (!el) return null;
    const c = getComputedStyle(el);
    return el.getBoundingClientRect().left + parseFloat(c.paddingLeft) + parseFloat(c.borderLeftWidth);
  };
  const alignement = (li) => li ? { nom: debutTexte(li.querySelector(".nom-conv")), heure: debutTexte(li.querySelector(".sous")) } : null;
  const visible = panneau.getBoundingClientRect().width > 0;
  // Le vide entre le bas du texte du nom et le haut de son horodatage.
  const blocs = [...panneau.querySelectorAll(".bloc-nom")].map((b) => {
    const n = b.querySelector(".nom-conv"), h = b.querySelector(".sous");
    const r = document.createRange();
    r.selectNodeContents(n);
    const basTexte = Math.max(...[...r.getClientRects()].map((x) => x.bottom));
    return { vide: h.getBoundingClientRect().top - basTexte, hauteurNom: n.getBoundingClientRect().height };
  });
  return { titres: titres.map(style), nom: style(nom), heure: style(heure), couleurTexte, couleurTraitAttendue,
           nomDeplie: style(nomDeplie), heureDepliee: style(heureDepliee),
           titreModule: style(titreModule), casse, blocs, heureSession: style(heureSession), visible,
           long: long ? { espace: getComputedStyle(long).whiteSpace, deborde: long.scrollWidth > long.clientWidth + 1,
                   lignes: lignesDe(long) } : null,
           alignSession: alignement(heureSession && heureSession.closest("li")),
           alignChantier: alignement(panneau.querySelector("#liste-chantiers-gauche .bloc-nom")) };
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
    // M1b : un nom trop long pour la largeur passe à la ligne.
    const longue = await appel("POST", "/sessions", {
      agent: "assistant", fournisseur: "openai_compat", modele: "test-model",
    });
    await appel("POST", "/sessions/" + longue.id + "/nom", { nom: "une session au nom très long qui ne tient pas sur une ligne" });
    const chantier = await appel("POST", "/sessions", {
      chantier: "PROJETS/alpha/carnets/2026-10-25-alpha.md", fournisseur: "openai_compat", modele: "test-model", nom: "conversation-alpha",
    });
    // Une seconde conversation sur le même carnet : le chantier déplie ses
    // conversations (US-85), avec leur horodatage.
    const seconde = await appel("POST", "/sessions", {
      chantier: "PROJETS/alpha/carnets/2026-10-25-alpha.md", fournisseur: "openai_compat", modele: "test-model", nom: "conversation-alpha-2",
    });
    return { libre: libre.id, longue: longue.id, chantier: chantier.id, seconde: seconde.id };
  })()`);
  emettre({ scenario: "sessions-creees", ...cree });
  await evaluer(`chargerSessions()`);
  await attendre(800);
  await toutDeplier(evaluer);
  emettre({ scenario: "bureau", ...(await evaluer(MESURE)) });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await attendre(600);
  // Au téléphone, le panneau est un écran plein ouvert par l'onglet.
  await evaluer(`document.getElementById("onglet-conversations").click()`);
  await attendre(600);
  emettre({ scenario: "telephone", ...(await evaluer(MESURE)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
