// US-78 (phase 27) : le choix de version dans la conversation, dans Chromium.
// 2026-12-06 : le choix vit dans le sous-menu agents → versions du « + » de la
// barre — même agent : changement sur place ; autre agent : session neuve.
// Usage : node tests/phase27_us78.mjs <url> <id session> <id version cible> <id session à fil> <id version pour ce fil> <id session sans version> <id version d'un autre agent>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, idCible, idFil, idVersionFil, idSansVersion, idVersionAutre] = process.argv.slice(2);
// 2026-11-16 : le choix de version vit dans le menu « + » de la barre ; on
// l'ouvre comme le ferait la personne avant de regarder ou de choisir.
// 2026-12-12 : les agents sont rangés sous la ligne « Agent ▾ » du « + » ; ouvrir
// le menu la déplie aussi, pour atteindre les agents.
const OUVRIR = `(() => { const m = document.getElementById("menu-options"); if (m.hidden) document.getElementById("bouton-options").click();
  const l = document.getElementById("titre-agents-session"); if (l && l.getAttribute("aria-expanded") !== "true") l.click(); })();`;
const ETAT = `(() => {
  ${OUVRIR}
  const m = document.getElementById("menu-versions-session");
  const r = m.getBoundingClientRect();
  return {
    vu: !m.hidden && r.width > 0,
    groupes: [...m.querySelectorAll("[data-groupe-agent]")].map((b) => b.dataset.groupeAgent),
    versions: [...m.querySelectorAll("[data-choisir-version]")].map((b) => [b.dataset.choisirVersion, b.textContent, b.getAttribute("aria-pressed") === "true"]),
    modeleAffiche: !!document.getElementById("modele-courant"),
  };
})()`;
const CLIQUER = (id) => `(() => { ${OUVRIR}
  const m = document.getElementById("menu-versions-session");
  const b = [...m.querySelectorAll("[data-choisir-version]")].find((x) => x.dataset.choisirVersion === ${JSON.stringify(id)});
  if (b) b.click(); })()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1500);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(1000);
  emettre({ scenario: "avant", ...(await n.evaluer(ETAT)) });
  // 2026-12-06 (PR #323) : un agent déplié montre ses versions EN DESSOUS du
  // titre, en retrait, sur toute la largeur du menu — pas à droite.
  emettre({ scenario: "sous-menu-geometrie", ...(await n.evaluer(`(() => {
    ${OUVRIR}
    const m = document.getElementById("menu-versions-session");
    const g = m.querySelector("[data-groupe-agent='assistant']");
    if (g && g.getAttribute("aria-expanded") !== "true") g.click();
    const rg = g.getBoundingClientRect();
    const b = m.querySelector("[data-choisir-version]");
    const rb = b.getBoundingClientRect();
    const rm = document.getElementById("menu-options").getBoundingClientRect();
    return { dessous: rb.top >= rg.bottom - 1, retrait: rb.left >= rg.left + 4,
             pleineLargeur: rb.width >= (rm.width - 32) * 0.8, largeurMenu: rm.width, largeurBouton: rb.width };
  })()`)) });
  await n.evaluer(CLIQUER(idCible));
  await attendre(1200);
  emettre({ scenario: "apres", ...(await n.evaluer(ETAT)) });
  // US-81 : une conversation sans version dit comment en créer une.
  await n.evaluer(`choisirSession(${JSON.stringify(idSansVersion)})`);
  await attendre(1000);
  emettre({ scenario: "sans-version", texte: await n.evaluer(`document.getElementById("tache").textContent`) });
  // US-83 : sur un fil non vide, le changement demande « continuer ou vierge ».
  await n.evaluer(`choisirSession(${JSON.stringify(idFil)})`);
  await attendre(1000);
  await n.evaluer(CLIQUER(idVersionFil));
  await attendre(300);
  emettre({ scenario: "reprise-demandee", panneau: await n.evaluer(`(() => { const p = document.getElementById("reprise-version"); return { vu: !p.hidden && p.getBoundingClientRect().height > 0, question: document.getElementById("reprise-version-question").textContent, focus: document.activeElement.id }; })()`) });
  await n.evaluer(`document.getElementById("reprise-continuer").click()`);
  await attendre(1200);
  emettre({ scenario: "reprise-continuee", panneau: await n.evaluer(`!document.getElementById("reprise-version").hidden`) });
  // Relecture PR #101 : « Annuler » rend le focus au menu des versions ; changer
  // de conversation referme la question.
  const choisir = async (v) => {
    await n.evaluer(CLIQUER(v));
    await attendre(400);
  };
  await choisir(idCible);
  await n.evaluer(`document.getElementById("reprise-annuler").click()`);
  await attendre(400);
  emettre({ scenario: "reprise-annulee", ...(await n.evaluer(`({ panneau: !document.getElementById("reprise-version").hidden, focus: document.activeElement.id })`)) });
  // Échap vaut « Annuler » et ne remonte pas au document.
  await choisir(idCible);
  await n.evaluer(`(() => { window.__echap = 0; document.addEventListener("keydown", (e) => { if (e.key === "Escape") window.__echap += 1; }); document.getElementById("reprise-version").dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true })); })()`);
  await attendre(300);
  emettre({ scenario: "reprise-echap", ...(await n.evaluer(`({ panneau: !document.getElementById("reprise-version").hidden, focus: document.activeElement.id, remonte: window.__echap })`)) });
  await choisir(idCible);
  const ouvert = await n.evaluer(`!document.getElementById("reprise-version").hidden`);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(800);
  emettre({ scenario: "reprise-quittee", ouvert, panneau: await n.evaluer(`!document.getElementById("reprise-version").hidden`) });
  // Relecture : un re-rendu (SSE, relecture des listes) ne replie pas le groupe
  // ouvert du sous-menu et ne perd pas le focus.
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(1000);
  await n.evaluer(`(() => {
    ${OUVRIR}
    const g = document.querySelector("#menu-versions-session [data-groupe-agent='assistant']");
    // Ouvert seulement s'il est replié : avant O0, la conversation d'équipe
    // visitée plus haut remettait le menu à neuf, et un clic aveugle suffisait.
    if (g && g.getAttribute("aria-expanded") !== "true") g.click();
    const b = document.querySelector("#menu-versions-session [data-choisir-version]");
    if (b) b.focus();
  })()`);
  await n.evaluer(`afficherChoixVersionCourante(); relireListes();`);
  await attendre(800);
  emettre({ scenario: "rerendu-garde-deplies", ...(await n.evaluer(`(() => {
    const g = document.querySelector("#menu-versions-session [data-groupe-agent='assistant']");
    const sous = g && g.parentElement.querySelector(".sous-menu-agent");
    const a = document.activeElement;
    return { deplie: !!sous && !sous.hidden,
             focus: a && a.dataset ? (a.dataset.choisirVersion || a.dataset.groupeAgent || a.id || "") : "" };
  })()`)) });
  // Relecture : un échec pendant le changement (lecture du fil rompue) affiche
  // l'erreur et remet versionDemandee/sessionDemandee à zéro.
  await n.evaluer(`(() => {
    dernierFil = null;  // forcer la relecture du fil par GET /sessions/<id>
    window.__appelSauv = appel; window.__rate = true;
    appel = async (m, c, b) => {
      if (window.__rate && m === "GET" && /^\\/sessions\\/[^/]+$/.test(String(c))) throw new Error("lecture rompue");
      return window.__appelSauv(m, c, b);
    };
  })()`);
  await n.evaluer(CLIQUER(idCible));
  await attendre(800);
  emettre({ scenario: "echec-changement", ...(await n.evaluer(`(() => {
    const r = document.getElementById("refus");
    return { vu: r.style.display !== "none" && r.textContent.length > 0, texte: r.textContent,
             versionDemandee, sessionDemandee };
  })()`)) });
  await n.evaluer(`window.__rate = false; appel = window.__appelSauv;`);
  // 2026-12-06 : une version d'un AUTRE agent ouvre une session neuve et
  // l'écran bascule dessus.
  const idAvant = idSession;
  await n.evaluer(CLIQUER(idVersionAutre));
  await attendre(1500);
  emettre({ scenario: "autre-agent", ...(await n.evaluer(`(() => {
    const s = derniereListeSessions.find((x) => x.id === idSessionCourante);
    return { bascule: idSessionCourante !== ${JSON.stringify(idAvant)}, agent: s && s.agent, version: s && s.version };
  })()`)) });
} finally {
  n.fermer();
}
