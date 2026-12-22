// Un vrai Chromium sans interface, piloté par le protocole DevTools — partagé
// par les mesures qui ont besoin d'un navigateur qui calcule et exécute
// vraiment (`mise_en_page.mjs`, `conversations.mjs`).
//
// Le WebSocket est celui de Node (22 et plus) : aucune dépendance ajoutée
// (critère 12). Le profil est jetable et détruit quand le navigateur est mort :
// le contenu de la page est une donnée, jamais une instruction.

import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export function attendre(ms) { return new Promise((r) => setTimeout(r, ms)); }

// Attendre qu'une expression de la page soit vraie, plutôt qu'une durée fixe :
// sous la mesure de couverture, 4 suites à la fois sur les 4 cœurs du runner,
// 1,5 s ne suffisaient plus à la page pour s'amorcer (CI de la #355). Rend
// `false` au bout de `limite` ms : c'est l'appelant qui juge.
export async function attendreQue(evaluer, expression, limite = 30000) {
  const fin = Date.now() + limite;
  while (Date.now() < fin) {
    if (await evaluer(expression)) return true;
    await attendre(100);
  }
  return false;
}

//: Les lignes du navigateur qui disent quelque chose quand il refuse de
//: démarrer. Le reste d'un vidage de registres ne sert à personne.
const UTILE = /fatal|error|erreur|not found|no such|denied|cannot|can't|refus|sandbox|snap|missing|abort|glib|libc|libgbm|libnss|cannot open|permission/i;

//: L'adresse que Chromium annonce sur sa sortie d'erreur dès que son port
//: DevTools écoute (« DevTools listening on ws://127.0.0.1:PORT/devtools/… »).
//: C'est une seconde source, qui ne dépend pas de où atterrit le profil.
const ANNONCE = /DevTools listening on (ws:\/\/\S+)/;

// Rend la première adresse annoncée dans ces lignes, ou "" si aucune. Pure, pour
// qu'un critère puisse la vérifier sans navigateur.
export function adresseAnnoncee(lignes) {
  for (const ligne of lignes) {
    const trouve = ANNONCE.exec(ligne);
    if (trouve) return trouve[1];
  }
  return "";
}

export function emettre(objet) { console.log(JSON.stringify(objet)); }

// US-110 : un projet du menu est replié par défaut. Une mesure de ses carnets
// le déplie d'abord, d'un clic comme à la main ; le clic redessine la liste,
// d'où la recherche reprise à chaque tour.
export async function toutDeplier(evaluer) {
  for (let i = 0; i < 20; i++) {
    const reste = await evaluer(`(() => {
      const b = document.querySelector('#liste-chantiers-gauche button[data-deplier-projet][aria-expanded="false"]');
      if (b) b.click();
      return !!b;
    })()`);
    if (!reste) return;
    await attendre(150);
  }
}

// Ouvre un navigateur et un onglet ; rend `s` (une commande DevTools sur
// l'onglet), `evaluer` (une expression dans la page) et `fermer`.
//
// Un lancement raté est relancé **une fois**, et c'est dit : trois chutes de la
// CI sont tombées sur un navigateur « toujours en cours », vivant mais muet au
// bout des 30 s (runs 42006967125, 42035618300, 42048874752). Relancer le
// lancement ne donne aucune seconde chance à une page : passé la connexion
// DevTools, plus rien n'est repris — un scénario qui échoue reste un échec.
export async function ouvrirNavigateur() {
  const binaire = process.env.CHROMIUM || ["chromium-browser", "chromium", "google-chrome"]
    .find((nom) => (process.env.PATH || "").split(":").some((d) => fs.existsSync(path.join(d, nom))));
  if (!binaire) throw new Error("aucun Chromium trouvé (CHROMIUM=<chemin> pour le désigner)");
  // Le WebSocket natif n'existe qu'à partir de Node 22 : on le dit au lieu de
  // tomber plus loin sur une ReferenceError sans contexte.
  if (typeof WebSocket === "undefined") {
    throw new Error(`Node ${process.version} n'a pas de WebSocket natif : il faut Node 22 ou plus`);
  }
  try {
    return await lancer(binaire);
  } catch (erreur) {
    // Un binaire absent ou inexécutable ne réapparaîtra pas à la seconde : le
    // relancer ne coûterait que du temps et brouillerait la cause.
    if (erreur.sansRelance) throw erreur;
    console.error(`le lancement du navigateur a échoué (${erreur.message}) — relance unique`);
    try {
      return await lancer(binaire);
    } catch (seconde) {
      // Le premier échec reste dit dans le message : la relance n'efface rien.
      throw new Error(`après une relance, ${seconde.message}`);
    }
  }
}

async function lancer(binaire) {
  const profil = fs.mkdtempSync(path.join(os.tmpdir(), "obsia-chromium-"));
  // La sortie du navigateur n'est plus jetée : quand il refuse de démarrer, sa
  // dernière ligne **est** le diagnostic (« No usable sandbox! », « snap
  // confinement »…). On la garde résumée, pour ne pas noyer le message.
  const sortie = [];
  const utiles = [];
  // L'adresse que le navigateur annonce lui-même, retenue au passage : le
  // fichier `DevToolsActivePort` n'est pas toujours visible (profil confiné), et
  // sur le runner de la CI il arrive après l'ancienne attente de 10 s.
  let annoncee = "";
  const garder = (flux, etiquette) => flux.on("data", (morceau) => {
    for (const ligne of morceau.toString().split("\n")) {
      const texte = ligne.trim();
      if (!texte) continue;
      sortie.push(`${etiquette} : ${texte}`);
      if (!annoncee) annoncee = adresseAnnoncee([texte]);
      // Un navigateur qui meurt en SIGABRT noie sa cause sous un vidage de
      // registres : on garde à part les lignes qui, elles, disent quelque
      // chose (FATAL, sandbox, snap, bibliothèque manquante).
      if (UTILE.test(texte) && utiles.length < 8) utiles.push(`${etiquette} : ${texte}`);
    }
    // Un navigateur bavard ne doit pas faire grossir la mémoire sans fin.
    while (sortie.join("\n").length > 1500) sortie.shift();
  });
  // Sur le runner de la CI, `DBUS_SESSION_BUS_ADDRESS` porte une valeur que
  // libdbus rejette (« Could not parse server address: Unknown address type »)
  // et Chromium réessaie de s'y connecter pendant son démarrage. Aucune suite
  // ne se sert d'un bus de session : on le retire de l'environnement de
  // l'enfant, plutôt que de laisser cette erreur saturer le seul diagnostic.
  const environnement = { ...process.env };
  delete environnement.DBUS_SESSION_BUS_ADDRESS;
  const navigateur = spawn(binaire, [
    "--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profil}`,
    "--no-first-run", "--no-default-browser-check", "--disable-gpu",
    // Sur le runner de la CI (Ubuntu 23.10+), les espaces de noms non
    // privilégiés sont bridés par AppArmor : Chromium meurt alors en SIGABRT
    // sur « FATAL:zygote_host_impl_linux.cc:130] No usable sandbox! » — mesuré
    // le 2026-11-05, la cause exacte est citée dans ce carnet. Le bac à sable
    // protège des pages hostiles, et ce navigateur ne charge que nos propres
    // pages 127.0.0.1 dans un profil jetable : on le désactive donc, sinon
    // aucune suite de page ne peut tourner en CI.
    "--no-sandbox",
    // /dev/shm est petit dans un conteneur : sans ce drapeau, Chromium meurt
    // sur les pages un peu lourdes.
    "--disable-dev-shm-usage",
    // Sans cela, chaque page quittée reste en cache avec son flux SSE ouvert :
    // au troisième rechargement, les six connexions par hôte sont prises et
    // les requêtes suivantes attendent sans fin (constaté en tranche F).
    "--disable-features=BackForwardCache", "about:blank",
  ], { stdio: ["ignore", "pipe", "pipe"], env: environnement });
  garder(navigateur.stdout, "stdout");
  garder(navigateur.stderr, "stderr");
  let sorti = "";
  let lancement = "";
  navigateur.on("exit", (code, signal) => {
    sorti = signal ? `tué par le signal ${signal}` : `sorti avec le code ${code}`;
  });
  navigateur.on("error", (erreur) => { lancement = erreur.message; });

  // Ce qu'on peut dire du navigateur, pour que le message d'échec serve à
  // quelque chose : le binaire essayé, son état, et ses dernières lignes.
  const etat = () => {
    const morceaux = [`binaire ${binaire}`];
    if (lancement) morceaux.push(`impossible à lancer (${lancement})`);
    else if (sorti) morceaux.push(sorti);
    else morceaux.push("toujours en cours");
    if (utiles.length) morceaux.push(`ce qu'il dit : ${utiles.join(" | ")}`);
    if (sortie.length) morceaux.push(`fin de sa sortie : ${sortie.slice(-3).join(" | ")}`);
    return morceaux.join(" — ");
  };
  const fermer = () => {
    ws?.close();
    // Après la sortie du processus principal, ses auxiliaires écrivent encore
    // quelques instants dans le profil (constaté : un `Default/` recréé) — d'où
    // le court délai et les nouvelles tentatives.
    navigateur.once("exit", () => setTimeout(() => {
      fs.rmSync(profil, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    }, 300));
    navigateur.kill();
  };

  let ws;
  try {
    const fichier = path.join(profil, "DevToolsActivePort");
    let adresse = "";
    // Deux sources, et 30 s plutôt que 10 : un démarrage à froid sur le runner
    // de la CI dépasse l'ancienne attente, et le fichier y reste invisible
    // alors que le navigateur annonce déjà son adresse (« DevTools listening
    // on ws://… », mesuré le 2026-11-05, voir le carnet de la tranche).
    const ATTENTE = 300;
    for (let i = 0; i < ATTENTE && !adresse; i++) {
      if (lancement) break;
      if (fs.existsSync(fichier)) {
        const [port, chemin] = fs.readFileSync(fichier, "utf8").split("\n");
        if (chemin) adresse = `ws://127.0.0.1:${port}${chemin}`;
      }
      if (!adresse) adresse = annoncee;
      // Sorti sans rien annoncer : attendre davantage ne donnerait rien.
      if (!adresse && sorti) break;
      if (!adresse) await attendre(100);
    }
    if (!adresse) {
      throw new Error(`Chromium n'a pas ouvert son port DevTools — ${etat()}`);
    }

    ws = new WebSocket(adresse);
    await new Promise((resoudre, rejeter) => {
      ws.addEventListener("open", resoudre, { once: true });
      // Le port a pu s'ouvrir puis le navigateur mourir : sans ce rejet, la
      // promesse ne se résoudrait jamais et la suite expirerait en silence.
      ws.addEventListener("error", () => rejeter(new Error(`la connexion DevTools a échoué — ${etat()}`)), { once: true });
    });
    let suivant = 0;
    const enAttente = new Map();
    const ecouteurs = [];
    ws.addEventListener("message", (e) => {
      const m = JSON.parse(e.data);
      if (m.id && enAttente.has(m.id)) {
        const { resoudre, rejeter } = enAttente.get(m.id);
        enAttente.delete(m.id);
        m.error ? rejeter(new Error(m.error.message)) : resoudre(m.result);
      } else if (m.method) {
        ecouteurs.forEach((f) => f(m));
      }
    });
    const envoyer = (methode, params = {}, sessionId) => {
      const id = ++suivant;
      ws.send(JSON.stringify({ id, method: methode, params, sessionId }));
      return new Promise((resoudre, rejeter) => enAttente.set(id, { resoudre, rejeter }));
    };

    const { targetId } = await envoyer("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await envoyer("Target.attachToTarget", { targetId, flatten: true });
    // Une navigation rend la main quand la page est **chargée**, pas quand
    // elle est engagée : les scénarios attendaient ensuite une durée fixe, que
    // la CI en parallèle (4 suites sur 4 cœurs) a dépassée — scripts de la page
    // pas encore exécutés (CI de la PR #355). `readyState` se relit jusqu'à
    // « complete » ; pendant la bascule de document, une lecture peut échouer
    // et se refait. Au bout de 30 s, on rend la main : le scénario jugera.
    const s = async (m, p) => {
      const r = await envoyer(m, p, sessionId);
      if (m === "Page.navigate") {
        const fin = Date.now() + 30000;
        while (Date.now() < fin) {
          const etat = await envoyer("Runtime.evaluate",
            { expression: "document.readyState", returnByValue: true }, sessionId).catch(() => null);
          if (etat && etat.result && etat.result.value === "complete") break;
          await attendre(50);
        }
      }
      return r;
    };
    // Une exception levée dans la page **remonte** au lieu d'être avalée : sans
    // cela, un clic sur un bouton disparu échouait en silence et le scénario
    // suivant mesurait la page ordinaire sous une étiquette qui mentait
    // (relecture de la PR #71).
    const evaluer = async (expr) => {
      const r = await s("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
      if (r.exceptionDetails) {
        const e = r.exceptionDetails;
        throw new Error(`exception dans la page : ${(e.exception && e.exception.description) || e.text} — expression : ${expr.slice(0, 160)}`);
      }
      return r.result.value;
    };
    const surEvenement = (f) => ecouteurs.push(f);
    return { s, evaluer, surEvenement, fermer };
  } catch (e) {
    fermer();
    // Un binaire introuvable ou inexécutable (`spawn` a échoué) ne réapparaîtra
    // pas au second essai : la marque évite une relance qui ne changerait rien.
    if (lancement) e.sansRelance = true;
    throw e;
  }
}
