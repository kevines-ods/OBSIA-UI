// Les carnets depuis les chantiers — tranche T3, l'injection (US-88 à US-90,
// critère 19), dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_carnet_injection_page.py` compare.
//
// Usage : node tests/carnet_injection.mjs <url avec jeton> <chemin du carnet sur le disque> <identifiant du carnet>

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, fichier, carnet, captures] = process.argv.slice(2);
if (!url || !fichier || !carnet) {
  console.error("usage : node tests/carnet_injection.mjs <url avec jeton> <fichier> <carnet>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer, surEvenement } = navigateur;
  const erreurs = [];
  surEvenement((m) => {
    if (m.method === "Runtime.exceptionThrown") erreurs.push(m.params.exceptionDetails.text);
  });
  await s("Runtime.enable", {});
  await s("Emulation.setDeviceMetricsOverride", { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);

  const appel = `async (methode, chemin, corps) => {
    const rep = await fetch(chemin, { method: methode, body: corps ? JSON.stringify(corps) : undefined,
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" } });
    return rep.json();
  }`;
  const avant = await evaluer(`(async () => (await (${appel})("GET", "/sessions")).sessions.length)()`);
  // M3 (US-104) : une conversation par carnet — chaque scénario qui veut une
  // conversation **neuve** sur le carnet supprime d'abord celle du précédent.
  const liberer = async () => {
    await evaluer(`(async () => {
      const a = ${appel};
      for (const x of (await a("GET", "/sessions")).sessions.filter((x) => x.chantier === ${JSON.stringify(carnet)})) {
        await a("POST", "/sessions/" + x.id + "/suppression", {});
      }
      await chargerSessions();
    })()`);
    await attendre(300);
  };

  await evaluer(`document.querySelector('button[data-lire-carnet="${carnet}"]').click()`);
  await attendre(600);
  const affichee = await evaluer(`(document.querySelector("#carnet .etape-en-cours") || {}).textContent || ""`);
  emettre({ scenario: "bouton", affichee, ...(await evaluer(`(() => {
    const b = document.getElementById("lancer-discussion-carnet");
    const choix = document.getElementById("agent-discussion-carnet");
    return { present: !!b, actif: !!b && !b.disabled,
             choisi: choix ? choix.value : "", options: choix ? [...choix.options].map((o) => o.value) : [] };
  })()`)) });

  // Critère 19 : l'étape change sur le disque **après** l'affichage, sans
  // recharger la page ; c'est la nouvelle qui doit partir.
  fs.writeFileSync(fichier, fs.readFileSync(fichier, "utf8").replace("porte 2 — cadrage", "porte 3 — stack"));

  await evaluer(`document.getElementById("lancer-discussion-carnet").click()`);
  await attendre(2500);
  emettre({ scenario: "lancee", ...(await evaluer(`(async () => {
    const a = ${appel};
    const liste = (await a("GET", "/sessions")).sessions;
    const neuve = liste.find((x) => x.id === idSessionCourante) || {};
    const detail = await a("GET", "/sessions/" + idSessionCourante);
    const premier = (detail.tours || [])[0] || {};
    return {
      nombre: liste.length, agent: neuve.agent, chantier: neuve.chantier,
      instruction: premier.instruction || "",
      filMontre: document.getElementById("module-fil").textContent.includes("Reprise depuis le carnet"),
      carnetFerme: document.getElementById("carnet").style.display === "none",
    };
  })()`)), avant });
  // 2026-11-25 : un autre agent choisi dans le panneau du carnet est celui
  // de la conversation (un chantier repris ne relance plus son premier agent).
  await liberer();
  await evaluer(`(() => {
    const bloc = document.getElementById("chantiers");
    if (bloc.style.display !== "block") document.getElementById("bouton-chantiers").click();
  })()`);
  await attendre(300);
  await evaluer(`(document.querySelector('button[data-lire-carnet="${carnet}"]') || {click(){}}).click()`);
  await attendre(800);
  const autre = await evaluer(`(() => {
    const choix = document.getElementById("agent-discussion-carnet");
    const o = choix && [...choix.options].find((x) => x.value !== choix.value);
    if (!o) return "";
    choix.value = o.value;
    document.getElementById("lancer-discussion-carnet").click();
    return o.value;
  })()`);
  await attendre(2500);
  emettre({ scenario: "autre-agent", voulu: autre, ...(await evaluer(`(async () => {
    const liste = (await (${appel})("GET", "/sessions")).sessions;
    const neuve = liste.find((x) => x.id === idSessionCourante) || {};
    return { agent: neuve.agent, chantier: neuve.chantier };
  })()`)) });
  // 2026-11-18 : « Ouvrir » dans la liste des chantiers envoie la même
  // amorce — l'agent sait sur quoi il travaille sans qu'on le lui dise.
  await liberer();
  const avantOuvrir = await evaluer(`(async () => (await (${appel})("GET", "/sessions")).sessions.length)()`);
  await evaluer(`(() => {
    const bloc = document.getElementById("chantiers");
    if (bloc.style.display !== "block") document.getElementById("bouton-chantiers").click();
  })()`);
  await attendre(800);
  // Deux clics rapides : une seule conversation (relecture #245).
  await evaluer(`(() => { const b = document.querySelector('#chantiers button[data-chantier="${carnet}"]'); b.click(); b.click(); })()`);
  await attendre(2500);
  emettre({ scenario: "ouvrir", avant: avantOuvrir, ...(await evaluer(`(async () => {
    const a = ${appel};
    const liste = (await a("GET", "/sessions")).sessions;
    const detail = await a("GET", "/sessions/" + idSessionCourante);
    const premier = (detail.tours || [])[0] || {};
    return { nombre: liste.length, chantier: detail.chantier, instruction: premier.instruction || "" };
  })()`)) });
  // Relecture PR #199 : le premier tour refusé laisse l'amorce dans la saisie
  // de la conversation créée, sans en créer une seconde.
  await liberer();
  await evaluer(`document.querySelector('button[data-lire-carnet="${carnet}"]').click()`);
  await attendre(600);
  await evaluer(`(() => {
    const vrai = window.fetch;
    window.fetch = (chemin, options) => String(chemin).endsWith("/tours")
      ? Promise.resolve(new Response(JSON.stringify({ erreur: "refus simulé" }), { status: 400, headers: { "Content-Type": "application/json" } }))
      : vrai(chemin, options);
  })()`);
  const avantEchec = await evaluer(`(async () => (await (${appel})("GET", "/sessions")).sessions.length)()`);
  await evaluer(`document.getElementById("lancer-discussion-carnet").click()`);
  await attendre(1500);
  emettre({ scenario: "echec", avant: avantEchec, ...(await evaluer(`(async () => ({
    nombre: (await (${appel})("GET", "/sessions")).sessions.length,
    saisie: document.getElementById("instruction").value,
  }))()`)) });
  if (captures) {
    const { data } = await s("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(`${captures}/2026-11-14-carnets-t3-discussion-1920.png`, Buffer.from(data, "base64"));
  }
  emettre({ scenario: "console", erreurs });
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
