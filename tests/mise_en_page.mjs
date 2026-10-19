// Mesure de la mise en page — dans un vrai Chromium, pas dans un DOM simulé.
//
// La tranche A de la phase 18 promet des choses qui ne se lisent que dans un
// navigateur qui calcule la mise en page : pas de défilement horizontal à
// 390 px, la saisie visible sans remonter, un panneau qui ne la pousse jamais
// hors de l'écran. Un DOM simulé n'a pas de géométrie : il dirait oui à tout.
//
// Comme `harnais_page.mjs`, ce script ne juge **rien** : il rejoue des gestes
// et imprime une ligne JSON par mesure. C'est `test_tranche_18a.py` qui
// compare, parce que c'est là que vivent les critères d'acceptation.
//
// Le navigateur est piloté par le protocole DevTools, avec le WebSocket natif
// de Node — aucune dépendance ajoutée (critère 12). Profil jetable, détruit à
// la fin : le contenu de la page est une donnée, jamais une instruction.
//
// Usage : node tests/mise_en_page.mjs <url avec jeton> [dossier des captures]

import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const url = process.argv[2];
const dossierCaptures = process.argv[3] || "";
const binaire = process.env.CHROMIUM || ["chromium-browser", "chromium", "google-chrome"]
  .find((nom) => (process.env.PATH || "").split(":").some((d) => fs.existsSync(path.join(d, nom))));
if (!url || !binaire) {
  console.error(!url ? "usage : node tests/mise_en_page.mjs <url>" : "aucun Chromium trouvé");
  process.exit(2);
}

// Le WebSocket natif n'existe qu'à partir de Node 22 : on le dit au lieu de
// tomber plus loin sur une ReferenceError sans contexte.
if (typeof WebSocket === "undefined") {
  console.error(`Node ${process.version} n'a pas de WebSocket natif : il faut Node 22 ou plus`);
  process.exit(2);
}

const profil = fs.mkdtempSync(path.join(os.tmpdir(), "obsia-mise-en-page-"));
const navigateur = spawn(binaire, [
  "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profil}`,
  "--no-first-run", "--no-default-browser-check", "--disable-gpu", "about:blank",
], { stdio: "ignore" });

function attendre(ms) { return new Promise((r) => setTimeout(r, ms)); }

async function portDevTools() {
  const fichier = path.join(profil, "DevToolsActivePort");
  for (let i = 0; i < 100; i++) {
    if (fs.existsSync(fichier)) {
      const [port, chemin] = fs.readFileSync(fichier, "utf8").split("\n");
      if (chemin) return `ws://127.0.0.1:${port}${chemin}`;
    }
    await attendre(100);
  }
  throw new Error("Chromium n'a pas ouvert son port DevTools");
}

let ws;
let suivant = 0;
const enAttente = new Map();
function envoyer(methode, params = {}, sessionId) {
  const id = ++suivant;
  ws.send(JSON.stringify({ id, method: methode, params, sessionId }));
  return new Promise((resoudre, rejeter) => enAttente.set(id, { resoudre, rejeter }));
}

function emettre(objet) { console.log(JSON.stringify(objet)); }

// Ce que la page montre, mesuré en une fois. `saisieVisible` : la zone de
// message ET le bouton d'envoi sont entièrement dans la fenêtre.
const MESURE = `(() => {
  const vue = { l: innerWidth, h: innerHeight };
  const dans = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.top >= 0 && r.bottom <= vue.h + 0.5 && r.left >= 0 && r.right <= vue.l + 0.5;
  };
  const saisie = document.getElementById("instruction");
  const envoyer = document.getElementById("bouton-lancer");
  const fil = document.getElementById("tache");
  const rs = saisie.getBoundingClientRect(), re = envoyer.getBoundingClientRect();
  const rf = fil.getBoundingClientRect();
  const barre = document.getElementById("barre-etat").getBoundingClientRect();
  return {
    largeurVue: vue.l,
    largeurPage: document.documentElement.scrollWidth,
    saisieVisible: dans(saisie) && dans(envoyer),
    barreVisible: barre.top >= 0 && barre.bottom <= vue.h + 0.5,
    envoyerSousSaisie: re.top >= rs.bottom - 0.5,
    saisiePleineLargeur: Math.abs(rs.width - re.width) <= 1,
    filAuDessus: rf.top < rs.top,
    url: location.href,
    boutonTerminal: !!document.getElementById("bouton-terminal"),
    tiroirVisible: getComputedStyle(document.getElementById("tiroirs")).display !== "none"
      && document.getElementById("tiroirs").getBoundingClientRect().height > 0,
  };
})()`;

async function main() {
  ws = new WebSocket(await portDevTools());
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  ws.addEventListener("message", (e) => {
    const m = JSON.parse(e.data);
    if (m.id && enAttente.has(m.id)) {
      const { resoudre, rejeter } = enAttente.get(m.id);
      enAttente.delete(m.id);
      m.error ? rejeter(new Error(m.error.message)) : resoudre(m.result);
    }
  });

  const { targetId } = await envoyer("Target.createTarget", { url: "about:blank" });
  const { sessionId } = await envoyer("Target.attachToTarget", { targetId, flatten: true });
  const s = (m, p) => envoyer(m, p, sessionId);
  const evaluer = async (expr) => (await s("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true })).result.value;

  for (const [nom, largeur, hauteur, mobile] of [["telephone", 390, 844, true], ["bureau", 1280, 800, false]]) {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1500);
    emettre({ scenario: `${nom}:ouverture`, ...(await evaluer(MESURE)) });
    // Le même ordre en mode simple (critère 15) : on bascule, on mesure, on revient.
    await evaluer(`document.getElementById("mode-simple").click()`);
    await attendre(300);
    emettre({ scenario: `${nom}:mode-simple`, ...(await evaluer(MESURE)) });
    await evaluer(`document.getElementById("mode-complet").click()`);
    await attendre(300);

    // Un fil long, comme après une question de l'agent : la saisie doit rester
    // visible sans remonter, et le fil doit être descendu au dernier message.
    await evaluer(`(() => {
      const fil = document.getElementById("tache");
      fil.innerHTML = Array.from({ length: 60 }, (_, i) =>
        '<div class="panel"><div class="panel-body">tour ' + i + ' — une ligne assez longue pour occuper la largeur du téléphone</div></div>').join("");
    })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:fil-long`, ...(await evaluer(MESURE)),
      filEnBas: await evaluer(`(() => { const z = document.getElementById("zone-fil"); return !!z && z.scrollHeight - z.scrollTop - z.clientHeight < 4; })()`) });

    // Un refus apparaît au-dessus du fil : le fil, collé en bas, y reste.
    await evaluer(`(() => { const r = document.getElementById("refus"); r.textContent = "refus de démonstration\\n".repeat(6); r.style.display = "block"; })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:refus-affiche`,
      filEnBas: await evaluer(`(() => { const z = document.getElementById("zone-fil"); return z.scrollHeight - z.scrollTop - z.clientHeight < 4; })()`) });
    await evaluer(`document.getElementById("refus").style.display = "none"`);

    // Sans session, la page ouvre d'elle-même les chantiers : on part d'un
    // tiroir vide pour que « refermé » veuille dire quelque chose.
    await evaluer(`[...document.getElementById("tiroirs").children].forEach((p) => { p.style.display = "none"; })`);
    await attendre(200);

    // Chaque panneau ouvert ne fait jamais sortir la saisie de l'écran.
    for (const bouton of ["bouton-chantiers", "bouton-equipes", "bouton-mcp", "bouton-fichiers", "bouton-nouvelle", "bouton-appairer"]) {
      await evaluer(`document.getElementById("${bouton}")?.click()`);
      await attendre(400);
      emettre({ scenario: `${nom}:panneau-ouvert:${bouton}`, ...(await evaluer(MESURE)) });
      if (dossierCaptures && bouton === "bouton-mcp") {
        const { data } = await s("Page.captureScreenshot", { format: "png" });
        fs.writeFileSync(path.join(dossierCaptures, `${nom}-panneau.png`), Buffer.from(data, "base64"));
      }
      await evaluer(`document.getElementById("${bouton}")?.click()`);
      await attendre(300);
      emettre({ scenario: `${nom}:panneau-ferme:${bouton}`, ...(await evaluer(MESURE)) });
    }

    if (dossierCaptures) {
      await s("Page.navigate", { url });
      await attendre(1500);
      const { data } = await s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(dossierCaptures, `${nom}.png`), Buffer.from(data, "base64"));
    }
  }
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => {
    ws?.close();
    navigateur.once("exit", () => fs.rmSync(profil, { recursive: true, force: true }));
    navigateur.kill();
  });
