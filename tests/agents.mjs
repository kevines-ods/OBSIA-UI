// Le panneau « Agents », dans un vrai Chromium (phase 18, tranche E).
// Ne juge rien : une ligne JSON par état, `test_agents_et_modeles.py` compare.
//
// Usage : node tests/agents.mjs <url avec jeton> [préfixe des captures]

import fs from "node:fs";
import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, capture] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/agents.mjs <url> [capture.png]");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Page.navigate", { url });
  // Le menu ouvert, pas une durée : tant que la page n'est pas amorcée, le
  // clic ne fait rien, et on le redonne.
  await attendreQue(evaluer, `(() => {
    const menu = document.getElementById("menu-configuration");
    const bouton = document.getElementById("bouton-configuration");
    if (menu && bouton && menu.hidden) bouton.click();
    return [...document.querySelectorAll("#menu-configuration button")].some((b) => b.getBoundingClientRect().height > 0);
  })()`);
  emettre({ scenario: "menu",
    entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.textContent.trim())`),
    barre: await evaluer(`[...document.querySelectorAll(".topbar-actions > button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.id)`) });

  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1500);
  emettre({ scenario: "panneau",
    texte: await evaluer(`document.getElementById("liste-versions").textContent`),
    agents: await evaluer(`[...document.querySelectorAll("#version-agent option")].map((o) => o.value)`),
    outils: await evaluer(`[...document.querySelectorAll("#version-outil option")].map((o) => o.value)`),
    // Les champs de **saisie** — et les cases, journalisées à part : une case
    // ajoutée par erreur dans #agents ne doit pas passer inaperçue (tranche
    // B2 : « peut écrire » est une case, pas un champ qu'on saisit).
    champsTexte: await evaluer(`[...document.querySelectorAll("#agents input")].filter((i) => !i.hidden && i.type !== "checkbox").map((i) => i.id)`),
    cases: await evaluer(`[...document.querySelectorAll(\"#agents input[type=checkbox]\")].filter((i) => !i.hidden).map((i) => i.id)`) });

  const choisirOutil = async (outil) => {
    await evaluer(`(() => { const c = document.getElementById("version-outil"); c.value = ${JSON.stringify(outil)}; c.dispatchEvent(new Event("change")); })()`);
    await attendre(1500);
    return {
      choixVisible: await evaluer(`!document.getElementById("version-modele-choix").hidden`),
      modeles: await evaluer(`[...document.querySelectorAll("#version-modele-choix option")].map((o) => o.value)`),
      libreVisible: await evaluer(`!document.getElementById("version-modele-libre").hidden`),
      etat: await evaluer(`document.getElementById("version-modeles-etat").textContent`),
    };
  };
  emettre({ scenario: "outil-opencode", ...(await choisirOutil("acp:opencode")) });
  emettre({ scenario: "outil-claude", ...(await choisirOutil("acp:claude")) });
  emettre({ scenario: "outil-vibe", ...(await choisirOutil("acp:vibe")) });

  await evaluer(`(() => {
    document.getElementById("version-nom").value = "assistant (écran)";
    document.getElementById("version-agent").value = "assistant";
    document.getElementById("version-modele-choix").value = "v-moyen";
    document.getElementById("bouton-creer-version").click();
  })()`);
  await attendre(1200);
  emettre({ scenario: "creee", texte: await evaluer(`document.getElementById("liste-versions").textContent`) });
  // Captures depuis l'application réelle, panneau Agents ouvert : bureau et
  // téléphone. `capture` est un préfixe : <préfixe>-1280.png, <préfixe>-390.png.
  if (capture) {
    for (const [largeur, hauteur, mobile] of [[1280, 800, false], [390, 844, true]]) {
      await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
      await attendre(600);
      await evaluer(`document.getElementById("agents").scrollIntoView({ block: "start" })`);
      await attendre(300);
      const { data } = await s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(`${capture}-${largeur}.png`, Buffer.from(data, "base64"));
    }
    await s("Emulation.clearDeviceMetricsOverride", {});
    await attendre(300);
  }

  await evaluer(`document.getElementById("bouton-nouvelle").click()`);
  await attendre(1500);
  const options = await evaluer(`[...document.querySelectorAll("#nouveau-version option")].map((o) => ({ texte: o.textContent, desactivee: o.disabled, valeur: o.value }))`);
  emettre({ scenario: "choix-conversation", options });
  // 2026-12-06 : formulaire allégé — plus de sous-menu ni de case « rattacher » ;
  // la liste #nouveau-version, visible, liste les versions de l'agent choisi,
  // « sans version » en premier, et se recharge quand on change d'agent.
  const form = await evaluer(`(() => {
    const m = document.getElementById("menu-nouvelle-version");
    const liste = document.getElementById("nouveau-version");
    const agent = document.getElementById("nouveau-agent");
    const agents = [...agent.options].map((o) => o.value);
    const optionsInit = [...liste.options].map((o) => [o.value, o.textContent, o.disabled]);
    const premier = liste.options[0] ? liste.options[0].textContent : null;
    agent.value = "batisseur";
    agent.dispatchEvent(new Event("change"));
    const optionsBatisseur = [...liste.options].map((o) => [o.value, o.textContent, o.disabled]);
    const apresChange = liste.value;
    const cible = [...liste.options].find((o) => o.textContent === "batisseur (vibe)");
    if (cible) { liste.value = cible.value; liste.dispatchEvent(new Event("change")); }
    const masques = ["nouveau-agent", "nouveau-fournisseur", "nouveau-modele"].map((id) => document.getElementById(id).hidden);
    const r = {
      sousMenuAbsent: !m, rattacherAbsent: !document.getElementById("bloc-rattacher"),
      listeVisible: !liste.hidden, agents, optionsInit, premier, optionsBatisseur, apresChange, masques,
      sousAgent: [...liste.options].some((o) => o.textContent === "Petite main (écran)"),
      // 2026-12-06 (PR #323) : aucun champ du formulaire ne dépasse du panneau.
      panneau: (() => {
        const p = document.getElementById("nouvelle-session").getBoundingClientRect();
        const champs = ["nouveau-agent", "nouveau-version", "nouveau-fournisseur", "nouveau-modele", "bouton-creer"]
          .map((id) => document.getElementById(id).getBoundingClientRect());
        return { aucunDeborde: champs.every((c) => c.right <= p.right + 0.5 && c.width <= p.width + 0.5),
                 largeurPanneau: p.width, maxChamp: Math.max(...champs.map((c) => c.width)) };
      })(),
    };
    // Restaurer le formulaire pour la suite du scénario.
    agent.value = "assistant";
    agent.dispatchEvent(new Event("change"));
    liste.value = "";
    liste.dispatchEvent(new Event("change"));
    return r;
  })()`);
  emettre({ scenario: "formulaire-nouvelle-session", form });
  // 2026-11-17 : une version choisie fait foi — elle porte son agent, son
  // outil et son modèle. Les champs agent, fournisseur et modèle ne servent
  // qu'à ouvrir une discussion sans version : masqués quand une version est
  // choisie, de retour quand elle est défaite.
  const visibiliteDesChamps = () => evaluer(`(() => ["nouveau-agent", "nouveau-fournisseur", "nouveau-modele"].map((id) => document.getElementById(id).hidden))()`);
  const choisirVersion = (valeur) => evaluer(`(() => { const c = document.getElementById("nouveau-version"); c.value = ${JSON.stringify(valeur)}; c.dispatchEvent(new Event("change")); })()`);
  emettre({ scenario: "champs-sans", sansVersion: await visibiliteDesChamps() });
  const cible = options.find((o) => o.texte === "assistant (écran)");
  await choisirVersion(cible ? cible.valeur : "");
  emettre({ scenario: "champs-avec", avecVersion: await visibiliteDesChamps() });
  await choisirVersion("");
  emettre({ scenario: "champs-sans-apres", sansVersionApres: await visibiliteDesChamps() });
  await evaluer(`(() => { document.getElementById("nouveau-version").value = ${JSON.stringify(cible ? cible.valeur : "")}; document.getElementById("bouton-creer").click(); })()`);
  await attendre(1500);
  await evaluer(`(() => { document.getElementById("instruction").value = "Bonjour"; document.getElementById("bouton-lancer").click(); })()`);
  await attendre(3000);
  emettre({ scenario: "tour", fil: await evaluer(`document.getElementById("tache").innerText`) });

  // 2026-12-06 : le « + » à côté d'Envoyer porte le sous-menu agents → versions.
  // Même agent : changement sur place (la question de reprise se pose, le fil
  // n'étant pas vide) ; autre agent : une session neuve et l'écran bascule.
  const menuOptions = await evaluer(`(async () => {
    const attendreLe = (ms) => new Promise((r) => setTimeout(r, ms));
    const ouvrir = () => { const m = document.getElementById("menu-options"); if (m.hidden) document.getElementById("bouton-options").click(); };
    const m = document.getElementById("menu-versions-session");
    const sessionCourante = () => derniereListeSessions.find((x) => x.id === idSessionCourante);
    ouvrir();
    // 2026-12-12 : les agents sont rangés sous une seule ligne « Agent ▾ »,
    // repliée à l'ouverture du « + » ; on la déplie pour les atteindre.
    const visible = (e) => !!e && e.getClientRects().length > 0;
    const ligne = document.getElementById("titre-agents-session");
    const section = {
      texte: ligne ? ligne.textContent.trim() : null,
      replie: ligne ? ligne.getAttribute("aria-expanded") : null,
      agentsVisibles: [...m.querySelectorAll("[data-groupe-agent]")].filter(visible).length,
    };
    if (ligne) ligne.click();
    section.deplie = ligne ? ligne.getAttribute("aria-expanded") : null;
    section.agentsVisiblesApres = [...m.querySelectorAll("[data-groupe-agent]")].filter(visible).length;
    const groupes = [...m.querySelectorAll("[data-groupe-agent]")].map((b) => b.dataset.groupeAgent);
    // Même agent que la session : « assistant (opencode) ».
    const idAvant = idSessionCourante;
    [...m.querySelectorAll("[data-groupe-agent]")].find((b) => b.dataset.groupeAgent === "assistant").click();
    const cibleMeme = [...m.querySelectorAll("[data-choisir-version]")].find((b) => b.textContent === "assistant (opencode)");
    cibleMeme.click();
    await attendreLe(400);
    const question = { vu: !document.getElementById("reprise-version").hidden };
    document.getElementById("reprise-vierge").click();
    await attendreLe(1200);
    const apresMeme = { memeSession: idSessionCourante === idAvant, versionId: dernierEtat && dernierEtat.version_id, cible: cibleMeme.dataset.choisirVersion };
    // Autre agent : « batisseur (vibe) » — une session neuve, l'écran bascule.
    // La question de reprise laisse le « + » ouvert : on le ferme, puis on le rouvre.
    if (!document.getElementById("menu-options").hidden) document.getElementById("bouton-options").click();
    ouvrir();
    const ligneApres = document.getElementById("titre-agents-session");
    section.repliRouvert = ligneApres ? ligneApres.getAttribute("aria-expanded") : null;
    if (ligneApres && ligneApres.getAttribute("aria-expanded") !== "true") ligneApres.click();
    [...m.querySelectorAll("[data-groupe-agent]")].find((b) => b.dataset.groupeAgent === "batisseur").click();
    [...m.querySelectorAll("[data-choisir-version]")].find((b) => b.textContent === "batisseur (vibe)").click();
    await attendreLe(1500);
    const s = sessionCourante();
    return { section, groupes, question, apresMeme, autre: { bascule: idSessionCourante !== idAvant, agent: s && s.agent, version: s && s.version } };
    // apresMeme.versionId est comparé à apresMeme.cible côté Python.
  })()`);
  emettre({ scenario: "menu-options", menuOptions });

  const claude = options.find((o) => o.texte === "assistant (claude)");
  await evaluer(`document.getElementById("bouton-nouvelle").click()`);
  await attendre(1500);
  await evaluer(`(() => { document.getElementById("nouveau-version").value = ${JSON.stringify(claude ? claude.valeur : "")}; document.getElementById("bouton-creer").click(); })()`);
  await attendre(1500);
  await evaluer(`(() => { document.getElementById("instruction").value = "Bonjour"; document.getElementById("bouton-lancer").click(); })()`);
  await attendre(3000);
  emettre({ scenario: "avis", avis: await evaluer(`[...document.querySelectorAll("#tache .avis-tour")].map((e) => e.textContent)`) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
