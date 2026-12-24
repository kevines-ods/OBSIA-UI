// La lecture et la dictée dans la page (2026-12-24), jouées dans un vrai
// Chromium : le service vocal et le son sont simulés, chaque réponse part quand
// le scénario le décide — c'est l'attente qu'on éprouve.

import { attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
const { s, evaluer, fermer } = await ouvrirNavigateur();
try {
  await s("Page.navigate", { url });
  await attendreQue(evaluer, `typeof ecouter === "function" && typeof rendreTache === "function" && document.readyState === "complete"`);

  await evaluer(`(() => {
    const essai = window.essai = { demandes: [], sons: [] };
    // Seules les routes de la voix répondent : aucun rafraîchissement ne vient
    // redessiner le fil au milieu d'un scénario.
    window.fetch = (chemin, options = {}) => new Promise((rendre, casser) => {
      essai.derniereOption = options;
      if (options.signal) options.signal.addEventListener("abort", () => casser(options.signal.reason));
      if (String(chemin).startsWith("/voix/") || String(chemin).endsWith("/pieces-jointes")) essai.demandes.push({ chemin, rendre, casser });
    });
    window.Audio = class {
      constructor() { this.joue = false; essai.sons.push(this); }
      play() { this.joue = true; return Promise.resolve(); }
      pause() { this.joue = false; }
    };
    essai.souffler = () => new Promise((r) => setTimeout(r, 30));
    essai.fil = { id: "essai", agent: "assistant", tours: [
      { agent: "assistant", instruction: "a", reponse: "Première réponse.", termine: true },
      { agent: "assistant", instruction: "b", reponse: "Seconde réponse.", termine: true }] };
    essai.redessiner = () => rendreTache(essai.fil);
    essai.boutons = () => [...document.querySelectorAll("[data-ecouter]")];
    essai.grises = () => essai.boutons().map((b) => b.getAttribute("aria-disabled") === "true");
    essai.etat = () => document.getElementById("voix-etat").textContent;
    essai.refus = () => document.getElementById("refus").textContent;
    essai.son = () => new Response(new Blob(["son"], { type: "audio/wav" }));
    essai.panne = () => new Response(JSON.stringify({ erreur: "la voix est muette" }), { status: 503 });
    voixEtat = { dictee: { disponible: true }, ecoute: { disponible: true } };
    essai.redessiner();
    return 1;
  })()`);

  emettre({ scenario: "attente", ...(await evaluer(`(async () => {
    const e = window.essai, avant = e.grises();
    e.boutons()[0].click(); e.boutons()[0].click(); e.boutons()[1].click();
    await e.souffler();
    const pendant = e.grises();
    e.redessiner();
    e.boutons()[1].click();
    await e.souffler();
    return { avant, pendant, redessine: e.grises(), demandes: e.demandes.length, etat: e.etat() };
  })()`)) });

  emettre({ scenario: "lecture", ...(await evaluer(`(async () => {
    const e = window.essai;
    e.demandes[0].rendre(e.son());
    await e.souffler();
    return { joue: e.sons.map((x) => x.joue), grises: e.grises(), etat: e.etat() };
  })()`)) });

  emettre({ scenario: "remplace", ...(await evaluer(`(async () => {
    const e = window.essai, n = e.demandes.length;
    e.boutons()[1].click();
    await e.souffler();
    const pendant = e.sons.map((x) => x.joue);
    e.demandes.at(-1).rendre(e.son());
    await e.souffler();
    return { nouvelles: e.demandes.length - n, pendant, joue: e.sons.map((x) => x.joue) };
  })()`)) });

  emettre({ scenario: "lecture-en-echec", ...(await evaluer(`(async () => {
    const e = window.essai;
    e.boutons()[0].click();
    await e.souffler();
    const pendant = e.etat();
    e.demandes.at(-1).rendre(e.panne());
    await e.souffler();
    const vu = { pendant, etat: e.etat(), refus: e.refus(), grises: e.grises() };
    const n = e.demandes.length;
    e.boutons()[0].click();
    await e.souffler();
    vu.relance = e.demandes.length - n;
    e.demandes.at(-1).casser(new Error("coupure"));
    await e.souffler();
    vu.apresCoupure = { etat: e.etat(), grises: e.grises() };
    return vu;
  })()`)) });

  emettre({ scenario: "dictee-en-echec", ...(await evaluer(`(async () => {
    const e = window.essai, champ = document.getElementById("instruction");
    champ.value = "déjà tapé";
    envoyerDictee(new Blob(["x"], { type: "audio/webm" }), "dictee.webm");
    await e.souffler();
    const pendant = e.etat();
    e.demandes.at(-1).rendre(e.panne());
    await e.souffler();
    return { pendant, etat: e.etat(), refus: e.refus(), champ: champ.value };
  })()`)) });

  // Une lecture qui échoue pendant qu'on dicte ne retire que son propre message.
  emettre({ scenario: "message-d-un-autre", ...(await evaluer(`(async () => {
    const e = window.essai;
    e.boutons()[0].click();
    await e.souffler();
    direVoix("Parlez…");
    e.demandes.at(-1).rendre(e.panne());
    await e.souffler();
    return { etat: e.etat() };
  })()`)) });

  // La connexion se fige : ni réponse, ni erreur. La page attend le délai du
  // serveur plus sa marge de 15 s ; -14,8 ramène cette attente à 0,2 s.
  emettre({ scenario: "connexion-figee", ...(await evaluer(`(async () => {
    const e = window.essai, sons = e.sons.length, delai = voixEtat.delai;
    const laisserPasser = () => new Promise((r) => setTimeout(r, 400));
    voixEtat.delai = -14.8;
    e.boutons()[0].click();
    await e.souffler();
    const vu = { pendant: e.grises() };
    await laisserPasser();
    Object.assign(vu, { grises: e.grises(), etat: e.etat(), refus: e.refus() });
    e.demandes.at(-1).rendre(e.son());
    await e.souffler();
    vu.sonTardif = e.sons.length - sons;
    envoyerDictee(new Blob(["x"], { type: "audio/webm" }), "dictee.webm");
    await laisserPasser();
    vu.dictee = e.etat();
    // Le son commence à arriver, puis se fige : la même limite vaut.
    e.boutons()[0].click();
    await e.souffler();
    const { signal } = e.derniereOption;
    e.demandes.at(-1).rendre(new Response(new ReadableStream({
      start(flux) { signal.addEventListener("abort", () => flux.error(signal.reason)); } })));
    await laisserPasser();
    vu.corpsFige = e.grises();
    // Une pièce jointe passe par le même envoi, sans cette limite : un gros
    // fichier sur un réseau lent met plus longtemps qu'une dictée.
    leverRefus();
    pieceJointe = new File(["x"], "capture.png", { type: "image/png" });
    document.getElementById("bouton-lancer").onclick();  // sans conversation, le bouton est inactif
    await laisserPasser();
    vu.piece = { partie: e.demandes.at(-1).chemin.endsWith("/pieces-jointes"), refus: e.refus() };
    voixEtat.delai = delai;
    return vu;
  })()`)) });
} finally {
  fermer();
}
