// Harnais — exécute le script de la page réellement servie dans un DOM simulé,
// sous `node`, et rapporte sur la sortie standard ce qu'il observe de l'écran.
//
// Ce harnais ne juge **rien** : aucun « attendu » n'est écrit ici. Il rejoue des
// gestes et rend l'état de l'écran — le texte du refus, ce qui reste dans le champ
// d'instruction, le HTML du panneau, les requêtes réellement parties. Ce sont les
// comparateurs Python qui comparent, parce que c'est là que vivent les critères
// d'acceptation : `tests/test_refus_http.py` pour le refus montré (tranche du refus
// HTTP), `tests/test_equipe_au_travail.py` pour l'état de chaque agent d'une
// équipe (phase 9).
//
// Pourquoi exécuter la page plutôt que lire son source : ni le défaut réparé par la
// tranche du refus, ni l'état d'un agent à l'écran, ne se lisent dans le texte du
// code — ils sont dans ce qui **arrive** à l'écran. Un test qui cherche
// `if (!rep.ok)` dans un fichier ne prouve pas qu'on ne perd plus ce qu'on a tapé ;
// un test qui cherche « manque au coffre » dans une chaîne ne prouve pas que l'agent
// disparu est *nommé* à côté de son modèle. Celui-ci rejoue la page servie.
//
// Chaque vérification porte le nom de son **scénario** : les comparateurs exigent les
// scénarios de leur tranche, donc retirer un scénario se voit, au lieu de passer
// pour un silence.
//
// Usage : node tests/harnais_page.mjs obsia_ui/static/app.html

import path from "node:path";
import fs from "node:fs";
import vm from "node:vm";

const cheminPage = process.argv[2];
const html = fs.readFileSync(cheminPage, "utf8");
// Les scripts que la page charge, **tous et dans l'ordre des balises** : depuis le
// découpage de `app.js` (tranche T0) la page en charge douze, et un harnais qui
// n'exécuterait que le premier montrerait un écran qui n'est plus celui du
// navigateur. Un script resté en ligne compte aussi.
const dossierPage = path.dirname(cheminPage);
const scriptsPage = [...html.matchAll(/<script[^>]*\bsrc=["']\.?\/?([^"']+\.js)["']/g)]
  .map((m) => [m[1], fs.readFileSync(path.join(dossierPage, m[1]), "utf8")]);
if (!scriptsPage.length) {
  const enLigne = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
  if (!enLigne.length) {
    console.error("aucun <script> dans " + cheminPage);
    process.exit(2);
  }
  enLigne.forEach((m, i) => scriptsPage.push(["en-ligne-" + i, m[1]]));
}

// Un refus qui produirait un rejet non attrapé est un refus qui n'atteint pas
// l'écran : on le retient au lieu de laisser le processus mourir, pour pouvoir le
// compter comme un échec et nommer le chemin fautif.
const rejets = [];
process.on("unhandledRejection", (raison) => {
  rejets.push(String(raison && raison.message ? raison.message : raison));
});

// Un geste qui laisse échapper une exception est un geste qui ne dit rien : le
// navigateur la jette dans la console, l'utilisateur ne voit qu'un écran figé.
const erreursDesGestes = [];

const laisserFaire = () => new Promise((r) => setTimeout(r, 0));

function echapperHtml(texte) {
  return String(texte).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function elementVide(id) {
  return {
    id,
    innerHTML: "",
    textContent: "",
    value: "",
    disabled: false,
    style: {},
    dataset: {},
    handlers: {},
    attributs: {},
    addEventListener(type, f) {
      this.handlers[type] = f;
    },
    // `aria-pressed` porte l'état vrai de la bascule de mode : le CSS et le test
    // le lisent, il faut donc que le faux élément sache le garder.
    setAttribute(nom, valeur) {
      this.attributs[String(nom)] = String(valeur);
    },
    getAttribute(nom) {
      return Object.prototype.hasOwnProperty.call(this.attributs, nom) ? this.attributs[nom] : null;
    },
    removeAttribute(nom) {
      delete this.attributs[nom];
    },
    closest() {
      return null;
    },
    // Phase 18 : le tiroir des panneaux se règle par une classe, d'après ses
    // enfants. Sans géométrie, il n'a pas d'enfants ici : la mesure vit dans
    // `mise_en_page.mjs`, sous un vrai Chromium.
    children: [],
    parentElement: null,
    firstElementChild: null,
    // Phase 20 : la page range ses modules et bâtit son menu depuis un registre —
    // elle crée des éléments, en déplace, en retire. Le minimum pour qu'elle le
    // fasse sans géométrie ; la mesure vit sous un vrai Chromium.
    appendChild(enfant) {
      if (enfant.parentElement && enfant.parentElement.children) {
        enfant.parentElement.children = enfant.parentElement.children.filter((e) => e !== enfant);
      }
      this.children = [...this.children, enfant];
      enfant.parentElement = this;
      return enfant;
    },
    remove() {
      if (this.parentElement) this.parentElement.children = this.parentElement.children.filter((e) => e !== this);
      this.parentElement = null;
    },
    querySelectorAll() {
      return [];
    },
    classList: {
      _c: new Set(),
      toggle(c, oui) { (oui === undefined ? !this._c.has(c) : oui) ? this._c.add(c) : this._c.delete(c); },
      contains(c) { return this._c.has(c); },
      add(c) { this._c.add(c); },
      remove(c) { this._c.delete(c); },
    },
  };
}

// Les sources ouvertes par la page courante, dans l'ordre : un scénario peut casser
// la dernière (la coupure), la rouvrir (ce que le navigateur fait seul) et lui faire
// porter un événement. Remis à zéro à chaque `ouvrirPage`.
const sourcesOuvertes = [];

class FauxEventSource {
  constructor(url) {
    this.url = url;
    this.onmessage = null;
    // Une source qui se coupe : le navigateur la rouvre seul et rejoue l'ouverture.
    // La page doit s'en servir pour rattraper ce qu'elle a manqué, donc le harnais
    // doit pouvoir casser la source puis la rouvrir.
    this.onopen = null;
    this.onerror = null;
    this.fermee = false;
    sourcesOuvertes.push(this);
    // Un vrai `EventSource` rend `open` peu après sa construction. Sans ce premier
    // `open`, une page qui ne relit qu'à la réouverture croirait toujours être à sa
    // première ouverture — et la réouverture après coupure serait indistinguable.
    setTimeout(() => {
      if (!this.fermee && this.onopen) this.onopen({ type: "open" });
    }, 0);
  }
  close() {
    this.fermee = true;
  }
  // Les événements nommés (2026-11-18) : le battement `ping` du serveur.
  addEventListener(type, fn) {
    (this.ecoutes ||= {})[type] = fn;
  }
}

// Les réponses plausibles : une route qu'un geste ne vise pas doit répondre
// quelque chose d'utilisable, sinon le geste échouerait pour une raison qu'on n'a
// pas choisie — et le test prouverait autre chose que ce qu'il annonce.
function donneesPlausibles(methode, chemin) {
  if (chemin === "/sessions" && methode === "GET") {
    return { sessions: [{ id: "s1", agent: "assistant", modele: "llama3" }] };
  }
  if (chemin === "/sessions/s1" && methode === "GET") {
    return {
      id: "s1",
      agent: "assistant",
      modele: "llama3",
      tours: [],
      // Le serveur dit, pour **chaque agent que la session utilise**, ce que le
      // coffre en dit maintenant (phase 9, US-19).
      presence_agents: { assistant: "present" },
      // L'usage du contexte, calculé par le serveur (phase 11, critère 14) : un
      // scénario qui veut un autre compte réécrit cette valeur dans son propre plan.
      usage_contexte: { caracteres: 4800, tours: 0 },
    };
  }
  if (chemin === "/sessions" && methode === "POST") return { id: "s1" };
  if (chemin === "/chantiers") {
    return {
      chantiers: [{ nom: "Un chantier", carnet: "PROJETS/x/carnets/c.md", agent: "assistant", dossier: "PROJETS/x" }],
      courant: "PROJETS/x/carnets/c.md",
    };
  }
  if (chemin === "/equipes") {
    return {
      equipes: [
        {
          nom: "Revue de code",
          chantier: "PROJETS/x/carnets/c.md",
          agents: [{ agent: "contradicteur", fournisseur: "acp", modele: "claude", role: "relire" }],
        },
      ],
    };
  }
  if (chemin === "/mcp") {
    // Phase 13, contrôlé seulement depuis la phase 21 : ce que le coffre
    // déclare. Trois cas dans une seule liste, parce que les trois doivent
    // s'afficher : un serveur qui répond, un muet (dont la raison est nommée),
    // un déclaré sans configuration.
    return {
      serveurs: [
        {
          nom: "coffre-parent",
          description: "Lire et écrire dans le coffre.",
          transport: "stdio",
          permission: "normal",
          configurable: true,
          joignable: true,
          raison: "",
        },
        {
          nom: "chrome-devtools",
          description: "Piloter un navigateur sans interface.",
          transport: "stdio",
          permission: "elevated",
          configurable: true,
          joignable: false,
          raison: "commande absente du PATH : npx",
        },
        {
          nom: "gisement",
          description: "Déclaré, jamais configuré.",
          transport: "stdio",
          permission: "normal",
          configurable: false,
          joignable: null,
          raison: "",
        },
      ],
      note: "On choisit les MCP par version d'agent, au module Agents : un agent lancé sans version n'a aucun MCP.",
    };
  }
  if (chemin === "/coffre" || chemin === "/coffre?chemin=") {
    // Phase 14 : la racine du coffre, telle que le serveur la rend — des
    // chemins relatifs, des dossiers d'abord, et aucune entrée en point.
    // `?chemin=` vide est la racine aussi : c'est ce que la page demande quand
    // elle remonte depuis un dossier (`parent: ""` dans la réponse du serveur).
    return {
      chemin: "",
      parent: null,
      entrees: [
        { nom: "SAVOIRS", chemin: "SAVOIRS", type: "dossier", octets: null },
        { nom: "OBSIA", chemin: "OBSIA", type: "dossier", octets: null },
        { nom: "note.md", chemin: "note.md", type: "fichier", octets: 412 },
      ],
    };
  }
  if (chemin === "/coffre?chemin=SAVOIRS") {
    return {
      chemin: "SAVOIRS",
      parent: "",
      entrees: [
        { nom: "note.md", chemin: "SAVOIRS/note.md", type: "fichier", octets: 412 },
        { nom: "vide.txt", chemin: "SAVOIRS/vide.txt", type: "fichier", octets: 0 },
      ],
    };
  }
  if (chemin === "/coffre/fichier?chemin=SAVOIRS%2Fnote.md") {
    return { chemin: "SAVOIRS/note.md", texte: "Une note.\n", octets: 10 };
  }
  if (chemin === "/agents") return { agents: [{ nom: "assistant" }] };
  if (chemin === "/agents-cli") return { agents: [] };
  if (chemin === "/mise-a-jour") return ETAT_MISE_A_JOUR;
  if (chemin === "/appairage") {
    return { url: "http://127.0.0.1:8000/?token=x", qr_data_uri: "data:image/png;base64,AA" };
  }
  return {};
}

// Ouvre la page. `plan(methode, chemin, corps)` décide de chaque réponse :
//   { statut, corps }      une réponse HTTP
//   { statut, brut }       un corps qui n'est **pas** du JSON
//   { reseau: true }       la requête ne part pas du tout
//
// `depart.stockage` amorce le `localStorage` **avant** l'exécution du script : c'est
// la seule façon honnête de rejouer ce que la personne a réglé lors d'une visite
// précédente (le seuil, le mode) sans faire semblant de le lui faire taper.
function ouvrirPage(plan, depart = {}) {
  // Les éléments que le **document** porte : c'est ce qu'un navigateur trouverait.
  // Un identifiant absent du document reste donc absent ici — c'est ainsi qu'on
  // mesure, sur la page d'avant, qu'il n'existe aucune zone où annoncer un refus.
  // Les `style="…"` écrits dans le document sont repris tels quels : plusieurs
  // gestes de la page lisent `bloc.style.display` pour savoir s'ils ouvrent ou
  // ferment un panneau, et ignorer l'attribut ferait mentir toute la simulation.
  const elements = {};
  // La **balise** de chaque identifiant, telle que le document la déclare. Ce n'est
  // pas un détail de forme : `<input>` et `<textarea>` ne sont pas interchangeables,
  // le premier ne pouvant pas porter de retour à la ligne. Un comparateur qui doit
  // prouver « Entrée insère une nouvelle ligne » a besoin de savoir sur quoi on
  // appuie — et c'est le navigateur, seul, qui dira ensuite comment il réagit.
  const balises = {};
  for (const trouve of html.matchAll(/<[^>]*\bid="([^"]+)"[^>]*>/g)) {
    const el = elementVide(trouve[1]);
    const nom = trouve[0].match(/^<\s*([a-zA-Z0-9-]+)/);
    balises[trouve[1]] = nom ? nom[1].toLowerCase() : "?";
    const style = trouve[0].match(/\bstyle="([^"]*)"/);
    if (style) {
      for (const declaration of style[1].split(";")) {
        const [propriete, valeur] = declaration.split(":");
        if (propriete && valeur) el.style[propriete.trim()] = valeur.trim();
      }
    }
    elements[trouve[1]] = el;
  }
  const appels = [];
  // Les minuteries que la page arme : le harnais les enregistre au lieu de les faire
  // tourner, et un scénario avance l'horloge à la main (`avancerMinuteurs`). Sans
  // cela, la relecture périodique d'un tour en cours resterait invérifiable ici.
  const minuteries = [];
  // Les écouteurs du document (`visibilitychange`) : la page en pose un, un scénario
  // doit pouvoir le déclencher en rendant l'onglet visible.
  const ecouteursDocument = {};
  // Les réponses que le plan retient (`differe`) : tant qu'elles ne sont pas
  // libérées, la promesse du `fetch` reste en vol. C'est ce qui permet de faire
  // revenir une relecture ancienne **après** une plus récente.
  const reponsesEnAttente = [];
  sourcesOuvertes.length = 0;
  const bac = vm.createContext({
    console,
    URLSearchParams,
    // Les globales de navigateur que la page du terminal emploie depuis la phase
    // 15 : `TextEncoder`/`TextDecoder`, parce que l'UTF-8 d'un flux peut couper un
    // accent entre deux morceaux, et `btoa`/`atob`, parce que les octets voyagent
    // en base64. Ce sont **celles de node**, pas des doublures : une version
    // réécrite dans le harnais ne prouverait rien du décodage réel.
    TextEncoder,
    TextDecoder,
    btoa,
    atob,
    setTimeout,
    clearTimeout,
    // Le panneau des chantiers se relit toutes les 60 s, et un tour en cours toutes
    // les 15 s. Une vraie minuterie garderait node en vie sans fin : le harnais les
    // enregistre et ne les déclenche que sur `avancerMinuteurs`.
    setInterval(fn, ms) {
      minuteries.push({ id: minuteries.length + 1, fn, ms, actif: true });
      return minuteries.length;
    },
    clearInterval(id) {
      const minuterie = minuteries.find((m) => m.id === id);
      if (minuterie) minuterie.actif = false;
    },
    location: { search: "?token=jeton-de-test" },
    // Phase 18 (US-47) : la page retire le jeton de l'adresse dès qu'elle l'a lu.
    // Le harnais retient l'adresse réécrite au lieu de la jeter.
    history: { adresses: [], replaceState(_etat, _titre, adresse) { this.adresses.push(adresse); } },
    // Phase 18 (US-39) : le fil descend seul au dernier message. Sans géométrie,
    // il n'y a rien à faire défiler : la mesure vit dans `mise_en_page.mjs`,
    // sous un vrai Chromium.
    MutationObserver: class { observe() {} disconnect() {} },
    // Phase 18 : renommer ouvre `prompt`, supprimer ouvre `confirm`. Le harnais
    // répond oui, avec un nom : c'est le chemin qui part vers le serveur, donc
    // celui dont le refus doit s'afficher.
    prompt: () => "un nom du harnais",
    confirm: () => true,
    getComputedStyle: (el) => ({ display: (el && el.style && el.style.display) || "" }),
    // Sans géométrie, l'écran est petit : la page s'y range « un module à la
    // fois » (phase 20), comme sur téléphone.
    matchMedia: () => ({ matches: false, addEventListener() {} }),
    localStorage: {
      _d: { ...(depart.stockage || {}) },
      getItem(k) {
        return k in this._d ? this._d[k] : null;
      },
      setItem(k, v) {
        this._d[k] = String(v);
      },
      removeItem(k) {
        delete this._d[k];
      },
    },
    // Le `<body>` du document simulé : la page y lit et y pose des attributs.
    document: {
      body: elementVide("body"),
      getElementById(id) {
        if (!elements[id]) elements[id] = elementVide(id);
        return elements[id];
      },
      // Un élément créé par la page : il échappe son texte comme un vrai (c'est
      // ainsi que la page échappe le sien), et il se retrouve par son
      // identifiant dès qu'on lui en donne un — comme dans un vrai document.
      createElement() {
        const el = elementVide("");
        let texte = "";
        let ident = "";
        Object.defineProperty(el, "textContent", { get: () => texte, set: (v) => { texte = String(v); } });
        Object.defineProperty(el, "innerHTML", { get: () => echapperHtml(texte), set: (v) => { texte = String(v); } });
        Object.defineProperty(el, "id", { get: () => ident, set: (v) => { ident = String(v); elements[ident] = el; } });
        return el;
      },
      // L'onglet est visible par défaut ; `changerVisibilite` le cache et le rend,
      // en prévenant les écouteurs comme le fait le navigateur.
      hidden: false,
      addEventListener(type, f) {
        (ecouteursDocument[type] = ecouteursDocument[type] || []).push(f);
      },
    },
    fetch: (chemin, options = {}) => {
      const methode = options.method || "GET";
      const reponse = plan(methode, chemin, options.body);
      appels.push({ methode, chemin, corps: options.body, statut: reponse.reseau ? "réseau" : reponse.statut });
      if (reponse.reseau) return Promise.reject(new TypeError("fetch failed"));
      const rendre = () => ({
        ok: reponse.statut >= 200 && reponse.statut < 300,
        status: reponse.statut,
        // Les en-têtes d'une réponse (2026-11-19) : `X-Obsia-Version` surtout.
        headers: { get: (nom) => (reponse.entetes || {})[nom] ?? null },
        json: async () => {
          if (reponse.brut !== undefined) throw new SyntaxError("Unexpected token B in JSON");
          return reponse.corps;
        },
      });
      // Le réseau ne répond pas dans l'ordre où on l'a questionné. Un plan peut
      // retenir sa réponse (`differe`) : la promesse reste en vol, et c'est
      // l'épreuve qui la libère — pour faire revenir une vieille relecture après
      // une plus récente, ce qu'aucun ordre d'appel ne peut simuler.
      if (reponse.differe) {
        return new Promise((resoudre) => {
          reponsesEnAttente.push({ methode, chemin, resoudre: () => resoudre(rendre()) });
        });
      }
      return Promise.resolve(rendre());
    },
    EventSource: FauxEventSource,
  });

  // Chaque script est exécuté à son tour, dans le même contexte, comme le
  // navigateur : le premier qui lève arrête les suivants.
  for (const [nom, source] of scriptsPage) {
    vm.runInContext(source, bac, { filename: path.join(dossierPage, nom) });
  }

  return {
    // Ne crée rien : `#refus` absent doit rester absent, c'est justement ce qu'on
    // mesure sur la page d'avant.
    el(id) {
      return elements[id];
    },
    // La balise déclarée par le document pour cet identifiant, `undefined` s'il n'y
    // est pas. « ? » si l'identifiant existe dans un fragment qui n'ouvre pas de
    // balise reconnaissable : on le dit plutôt que de le faire passer pour un `<input>`.
    balise(id) {
      return balises[id];
    },
    balises() {
      return { ...balises };
    },
    appels,
    // Lecture d'un état de la page, évalué **dans son contexte** — le faux DOM
    // n'a pas de `querySelector` : des états qui n'existent que dans le
    // lexique de la page (le preset courant de la disposition, par exemple)
    // ne se lisent ni dans le DOM ni dans les appels, et une épreuve doit
    // pourtant les défendre. Sonde en lecture seule : elle ne remplace pas
    // un geste, elle ne fait rien paraître — elle lit.
    dansPage(expression) {
      return vm.runInContext("(" + expression + ")", bac);
    },
    // --- Le réseau qui traîne et qui double -------------------------------
    // Les requêtes dont le plan a retenu la réponse : elles sont parties, elles
    // ne sont pas revenues. Deux relectures qui se chevauchent, c'est ce qu'il
    // faut pour éprouver l'ordre d'arrivée.
    reponsesEnAttente() {
      return reponsesEnAttente.map((r) => ({ methode: r.methode, chemin: r.chemin }));
    },
    // Libère une réponse retenue — dans l'ordre qu'on choisit, pas celui des
    // appels. Sans argument : la plus ancienne en vol.
    libererReponse(index = 0) {
      const [retenue] = reponsesEnAttente.splice(index, 1);
      if (!retenue) throw new Error(`aucune réponse en attente à l'indice ${index}`);
      retenue.resoudre();
    },
    // --- Le flux de la conversation ouverte ---------------------------------
    // La source SSE que la page a ouverte en dernier (celle de la conversation).
    source() {
      return sourcesOuvertes[sourcesOuvertes.length - 1] || null;
    },
    // Ce que fait le réseau quand il lâche : la source passe en erreur. Le navigateur
    // la rouvrira seul, sans rejouer les événements du trou.
    casserLeFlux() {
      const source = sourcesOuvertes[sourcesOuvertes.length - 1];
      if (source && source.onerror) source.onerror({ type: "error" });
    },
    // Ce que fait le navigateur ensuite : il rouvre la même source et rejoue `open`.
    rouvrirLeFlux() {
      const source = sourcesOuvertes[sourcesOuvertes.length - 1];
      if (source && source.onopen) source.onopen({ type: "open" });
    },
    // Un événement du flux, tel qu'il arrive dans `onmessage`.
    evenementDuFlux(donnees) {
      const source = sourcesOuvertes[sourcesOuvertes.length - 1];
      if (source && source.onmessage) source.onmessage({ data: JSON.stringify(donnees) });
    },
    // Le battement nommé du serveur (`event: ping`), qui ne passe pas par onmessage.
    battementDuFlux() {
      const source = sourcesOuvertes[sourcesOuvertes.length - 1];
      if (source && source.ecoutes && source.ecoutes.ping) source.ecoutes.ping({ type: "ping", data: "{}" });
    },
    nombreDeSources() {
      return sourcesOuvertes.length;
    },
    // Les sources du terminal seulement (2026-11-19) : leur adresse les dit.
    sourcesTerminal() {
      return sourcesOuvertes.filter((s) => String(s.url).includes("/terminal/"));
    },
    // --- Les minuteries et la visibilité ------------------------------------
    // Horloge grossière : un saut de `ms` déclenche une fois chaque minuterie active
    // dont la période est inférieure ou égale à ce saut (60000 ne part pas sur 15000).
    avancerMinuteurs(ms) {
      for (const minuterie of minuteries) {
        if (minuterie.actif && minuterie.ms <= ms) minuterie.fn();
      }
    },
    // L'horloge murale de la page (`Date.now`) avance de `ms` sans que rien ne se
    // déclenche : c'est l'âge d'une relecture en vol que la page mesure ainsi, pas
    // une minuterie (2026-12-16, relectures regroupées).
    avancerHorloge(ms) {
      vm.runInContext(`{ const avant = Date.now; Date.now = () => avant() + ${Number(ms)}; }`, bac);
    },
    // Un appelant qui attend la relecture (`await rafraichir()`, comme l'envoi
    // d'un tour ou « repartir à zéro ») : la promesse rendue par la page, pour
    // prouver qu'elle se résout — compter les GET ne le dit pas (relecture de la
    // PR #336).
    rafraichirCommeUnAppelant() {
      return vm.runInContext("rafraichir()", bac);
    },
    // Les périodes des minuteries encore armées : de quoi prouver qu'un filet a été
    // rangé, et pas seulement qu'il ne se déclenche plus.
    minuteriesActives() {
      return minuteries.filter((m) => m.actif).map((m) => m.ms);
    },
    // L'onglet est caché (`true`) puis redevient visible : les écouteurs de
    // `visibilitychange` sont prévenus comme par le navigateur.
    changerVisibilite(masque) {
      bac.document.hidden = Boolean(masque);
      for (const f of ecouteursDocument.visibilitychange || []) f({ type: "visibilitychange" });
    },
    // Le mode que la page a posé sur le document (`body[data-mode]`), et le stockage
    // tel qu'il est après coup : c'est là qu'on voit si un réglage a été rangé.
    modeDuDocument() {
      return bac.document.body.dataset.mode || "";
    },
    stockage() {
      return { ...bac.localStorage._d };
    },
    dernierAppel() {
      const a = appels[appels.length - 1];
      return a ? a.methode + " " + a.chemin : "";
    },
    texteRefus() {
      return elements["refus"] ? elements["refus"].textContent : "";
    },
    refusVisible() {
      const zone = elements["refus"];
      return !!zone && zone.style.display === "block" && String(zone.textContent).trim() !== "";
    },
    htmlPanneau() {
      return elements["tache"] ? String(elements["tache"].innerHTML) : "";
    },
    // L'attribut d'un élément, tel que la page l'a posé. Sert à lire `aria-pressed`
    // sans que le test suppose une classe ou un texte.
    attribut(id, nom) {
      const el = elements[id];
      return el && typeof el.getAttribute === "function" ? el.getAttribute(nom) : null;
    },
    gestes() {
      const trouves = [];
      for (const [id, el] of Object.entries(elements)) {
        const evenements = new Set(Object.keys(el.handlers));
        for (const [cle, valeur] of Object.entries(el)) {
          if (cle.startsWith("on") && typeof valeur === "function") evenements.add(cle.slice(2));
        }
        for (const nom of evenements) trouves.push(id + ":" + nom);
      }
      return trouves.sort();
    },
    async cliquer(id) {
      try {
        const el = elements[id];
        if (!el || typeof el.onclick !== "function") return undefined;
        return await el.onclick({});
      } catch (e) {
        erreursDesGestes.push(`${id}:click → ${e && e.message ? e.message : e}`);
        return undefined;
      } finally {
        // Un écouteur qui ne rend pas sa promesse (les écouteurs délégués, par
        // exemple) laisse son travail en vol : lire l'écran juste après reviendrait
        // à lire un état intermédiaire, et à juger la page sur une course.
        await laisserFaire();
      }
    },
    async evenement(id, nom, ev) {
      try {
        const el = elements[id];
        if (!el) return undefined;
        const f = typeof el["on" + nom] === "function" ? el["on" + nom] : el.handlers[nom];
        return f ? await f(ev) : undefined;
      } catch (e) {
        erreursDesGestes.push(`${id}:${nom} → ${e && e.message ? e.message : e}`);
        return undefined;
      } finally {
        await laisserFaire();
      }
    },
  };
}

async function ouvrirEtLaisserFaire(plan, depart = {}) {
  const page = ouvrirPage(plan, depart);
  await laisserFaire();
  await laisserFaire();
  return page;
}

function verif(nom, ok, detail = "") {
  return { nom, ok: !!ok, detail: String(detail) };
}

// --- les scénarios ---------------------------------------------------------

const REFUS_TOUR = "L'agent « vieux » n'existe plus dans le coffre.";

async function scenarioTourRefuse() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1/tours") return { statut: 400, corps: { erreur: REFUS_TOUR } };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const resultats = [];
  resultats.push(
    verif(
      "une session ouverte ne dit pas « Aucune session en cours »",
      !page.htmlPanneau().includes("Aucune session en cours"),
      "panneau : " + page.htmlPanneau().slice(0, 120),
    ),
  );
  page.el("instruction").value = "corrige le bug";
  await page.cliquer("bouton-lancer");
  resultats.push(
    verif(
      "un tour refusé garde ce qui a été tapé",
      page.el("instruction").value === "corrige le bug",
      "champ : « " + page.el("instruction").value + " »",
    ),
  );
  resultats.push(
    verif("un tour refusé dit pourquoi", page.texteRefus() === REFUS_TOUR, "écran : « " + page.texteRefus() + " »"),
  );
  resultats.push(verif("le refus est visible", page.refusVisible(), "display = " + (page.el("refus") || {}).style?.display));
  resultats.push(
    verif("le refus nomme la route refusée", page.dernierAppel() === "POST /sessions/s1/tours", page.dernierAppel()),
  );
  return resultats;
}

async function scenarioTourAccepte() {
  // Le POST d'un tour accepté ne rend rien d'utile — mais les GET, eux, doivent
  // rendre ce que le serveur rendrait vraiment. Un `{}` pour tout faisait buter la
  // page sur `sessions.map` : l'erreur était attrapée, donc le scénario restait vert,
  // et deux traces s'imprimaient au milieu d'un rapport qui se lit comme un sans-faute.
  const page = await ouvrirEtLaisserFaire((methode, chemin) => ({
    statut: 200,
    corps: methode === "GET" ? donneesPlausibles(methode, chemin) : {},
  }));
  page.el("instruction").value = "corrige le bug";
  await page.cliquer("bouton-lancer");
  return [
    verif(
      "un tour accepté vide le champ — c'est le seul endroit qui l'efface",
      page.el("instruction").value === "",
      "champ : « " + page.el("instruction").value + " »",
    ),
  ];
}

async function scenarioRefusLeve() {
  let accepte = false;
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1/tours") {
      if (accepte) return { statut: 200, corps: {} };
      return { statut: 400, corps: { erreur: REFUS_TOUR } };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  page.el("instruction").value = "corrige le bug";
  await page.cliquer("bouton-lancer");
  const pendantLeRefus = page.refusVisible();
  const textePendantLeRefus = page.texteRefus();
  accepte = true;
  await page.cliquer("bouton-lancer");
  return [
    verif("le refus était visible avant de réessayer", pendantLeRefus),
    verif(
      "un geste qui aboutit lève le refus",
      pendantLeRefus && (page.el("refus") || {}).style?.display === "none",
      "display = " + (page.el("refus") || {}).style?.display,
    ),
    // Masquer ne suffit pas : un texte de refus resté dans le document finit
    // toujours par se voir — un changement de style, une capture d'écran, une
    // lecture d'écran. C'est **le vidage** qu'on épingle ici, pas la disparition.
    verif(
      "et il n'en reste aucun texte dans le document",
      textePendantLeRefus !== "" && page.texteRefus() === "",
      "avant : « " + textePendantLeRefus + " » — après : « " + page.texteRefus() + " »",
    ),
  ];
}

async function scenarioRefusEquipe() {
  const message = "Équipe « Revue de code » : l'agent « contradicteur » n'existe plus dans le coffre.";
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions" && methode === "POST") return { statut: 400, corps: { erreur: message } };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  await page.cliquer("bouton-equipes");
  await page.evenement("equipes", "click", { target: { closest: () => ({ dataset: { equipe: "Revue de code" } }) } });
  return [
    verif("un rappel d'équipe refusé dit pourquoi", page.texteRefus() === message, "écran : « " + page.texteRefus() + " »"),
    verif(
      "le panneau des équipes reste ouvert après un refus",
      (page.el("equipes") || {}).style?.display === "block",
      "display = " + (page.el("equipes") || {}).style?.display,
    ),
  ];
}

async function scenarioReseauInjoignable() {
  const page = await ouvrirEtLaisserFaire(() => ({ reseau: true }));
  const texte = page.texteRefus();
  return [
    verif("un réseau injoignable se dit", page.refusVisible() && texte !== "", "écran : « " + texte + " »"),
    verif("il nomme ce qu'il ne joint pas", texte.includes("OBSIA-UI"), "écran : « " + texte + " »"),
    verif(
      "il n'est pas confondu avec « aucune session »",
      texte !== "" && !texte.includes("Aucune session en cours"),
      "écran : « " + texte + " »",
    ),
  ];
}

async function scenarioCorpsNonJson() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1/tours") return { statut: 502, brut: "<html>Bad Gateway</html>" };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  page.el("instruction").value = "corrige le bug";
  await page.cliquer("bouton-lancer");
  const texte = page.texteRefus();
  return [
    verif(
      "un corps qui n'est pas du JSON ne rend pas le refus muet",
      page.refusVisible() && texte.includes("502"),
      "écran : « " + texte + " »",
    ),
  ];
}

async function scenarioEnchainement() {
  const message = "Cette session n'existe plus.";
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1") return { statut: 404, corps: { erreur: message } };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  return [
    verif(
      "un échec à l'intérieur d'un enchaînement qui aboutit reste visible",
      page.texteRefus() === message,
      "écran : « " + page.texteRefus() + " »",
    ),
  ];
}

async function scenarioEtatVide() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions" && methode === "GET") return { statut: 200, corps: { sessions: [] } };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  return [
    verif(
      "aucune session du tout : l'état vide prévu est bien celui-là",
      page.htmlPanneau().includes("Aucune session en cours"),
      "panneau : " + page.htmlPanneau().slice(0, 120),
    ),
    verif("et aucun refus n'est affiché", !page.refusVisible(), "display = " + (page.el("refus") || {}).style?.display),
  ];
}

// --- phase 10 : saisir, coller, copier -------------------------------------

// Trois lignes, dont une vide au milieu : un texte qu'un `join`, un `trim` ou un
// découpage par ligne abîmerait — et qu'un champ d'une seule ligne ne saurait pas
// porter du tout.
const INSTRUCTION_MULTILIGNE = "Première ligne\nSeconde ligne\n\nQuatrième ligne";

// Phase 10 (US-11, US-20, US-21) — la zone de message et le fil. Deux choses se
// mesurent ici : sur **quoi** on écrit, et ce qui part **vraiment** au serveur.
//
// Un contrôle d'une seule ligne ne peut pas porter de retour à la ligne, et c'est
// une propriété du document, pas une opinion : les deux premiers critères de la
// phase sont hors d'atteinte tant que le champ est un `<input>`. C'est mesurable
// sans navigateur — et c'est mesuré, sur la page d'avant comme sur celle d'après.
//
// Ce que ce harnais **ne peut pas** montrer : qu'appuyer sur Entrée insère vraiment
// une ligne, ni qu'un collage conserve la sienne. Ça, c'est le navigateur qui le
// fait, pas le script de la page — le carnet dit où c'est observé.
async function scenarioSaisieMultiLignes() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => ({ statut: 200, corps: donneesPlausibles(methode, chemin) }));
  const interception = page.gestes().filter((g) => g.startsWith("instruction:"));
  page.el("instruction").value = INSTRUCTION_MULTILIGNE;
  await page.cliquer("bouton-lancer");
  // L'envoi est suivi d'une relecture (2026-11-18) : on lit l'appel d'envoi
  // lui-même, pas le dernier parti.
  const appel = [...page.appels].reverse().find((a) => String(a.chemin).endsWith("/tours"));
  let recue = "(aucun appel parti)";
  if (appel && typeof appel.corps === "string") {
    try {
      recue = JSON.parse(appel.corps).instruction;
    } catch {
      recue = "(corps illisible)";
    }
  }
  return [
    verif(
      "la page rejouée porte le contrôle multi-lignes",
      page.balise("instruction") === "textarea",
      "balise déclarée : " + page.balise("instruction"),
    ),
    verif(
      "rien n'intercepte le clavier ni le collage dans le champ",
      interception.length === 0,
      "gestes posés sur le champ : " + (interception.join(" ; ") || "aucun"),
    ),
    verif(
      "une instruction de plusieurs lignes part telle quelle",
      recue === INSTRUCTION_MULTILIGNE,
      "parti : " + JSON.stringify(recue),
    ),
  ];
}

// --- phase 11 : la jauge et le seuil ---------------------------------------
// L'usage du contexte vient du serveur ; le seuil, lui, ne quitte pas l'appareil.
// Ce scénario rejoue les trois états que le cadrage distingue : sans seuil (la jauge
// existe et n'avertit de rien), avec seuil (l'alerte arrive **avant** la limite), et
// sur un appareil qui avait retenu l'ancien mode simple (la jauge s'affiche, l'alerte
// reste dans le fil).
const MILLIERS = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");

async function scenarioJaugeEtSeuil() {
  const resultats = [];
  const avecUsage = (caracteres) => (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (chemin === "/sessions/s1" && methode === "GET") corps.usage_contexte = { caracteres, tours: 0 };
    return { statut: 200, corps };
  };

  // 1. Sans seuil rangé : la jauge montre le compte, sans pourcentage, sans alerte.
  const sansSeuil = await ouvrirEtLaisserFaire(avecUsage(4800));
  resultats.push(
    verif(
      "sans seuil, la jauge existe et montre le compte, estimé en tokens (caractères ÷ 4)",
      sansSeuil.el("jauge").innerHTML.includes("≈ " + MILLIERS(1200)),
      "jauge : « " + sansSeuil.el("jauge").innerHTML + " »",
    ),
  );
  resultats.push(
    verif(
      "sans seuil, la jauge n'invente pas un pourcentage",
      sansSeuil.el("jauge").innerHTML !== "" && !sansSeuil.el("jauge").innerHTML.includes("%"),
      "jauge : « " + sansSeuil.el("jauge").innerHTML + " »",
    ),
  );
  resultats.push(
    verif(
      "sans seuil, aucune alerte ne se déclenche",
      !sansSeuil.htmlPanneau().includes("seuil fixé"),
      "fil : « " + sansSeuil.htmlPanneau().slice(0, 140) + " »",
    ),
  );
  // « hors du fil par construction » : le fil, c'est `#tache`, que le panneau remplace
  // à chaque rendu. Une jauge qui vivrait dedans serait effacée avant d'avoir servi.
  resultats.push(
    verif(
      "la jauge est hors du fil",
      !!sansSeuil.balises()["jauge"] && !sansSeuil.htmlPanneau().includes('id="jauge"'),
      "balise : " + sansSeuil.balises()["jauge"] + " ; dans le fil : " + sansSeuil.htmlPanneau().includes('id="jauge"'),
    ),
  );

  // 2. Le seuil se fixe à la main. 4 800 pour un seuil de 5 000 : l'usage est encore
  //    **sous** la limite quand l'alerte se montre — c'est tout le critère 11.
  const avecSeuil = await ouvrirEtLaisserFaire(avecUsage(4800));
  // Seuil en tokens (2026-12-06) : 1 200 tokens estimés pour un seuil de 1 250.
  avecSeuil.el("seuil").value = "1250";
  await avecSeuil.evenement("bouton-seuil", "click", {});
  const filAvecSeuil = avecSeuil.htmlPanneau();
  resultats.push(
    verif(
      "le seuil fixé est rangé sur l'appareil",
      avecSeuil.stockage()["obsia.seuil"] === "1250" && avecSeuil.stockage()["obsia.seuil.unite"] === "tokens",
      "stockage : " + JSON.stringify(avecSeuil.stockage()),
    ),
  );
  resultats.push(
    verif(
      "avec un seuil, la jauge donne le pourcentage du seuil",
      avecSeuil.el("jauge").innerHTML.includes("96 %"),
      "jauge : « " + avecSeuil.el("jauge").innerHTML + " »",
    ),
  );
  resultats.push(
    verif(
      "l'alerte arrive avant la limite, pas après",
      4800 < 5000 && filAvecSeuil.includes("approche du seuil fixé"),
      "fil : « " + filAvecSeuil.slice(0, 140) + " »",
    ),
  );

  // 3. Au-delà du seuil, l'alerte ne se tait pas : elle change de mot. Une alerte qui
  //    disparaîtrait au pire moment ne servirait à rien.
  const depasse = await ouvrirEtLaisserFaire(avecUsage(4800));
  depasse.el("seuil").value = "750";
  await depasse.evenement("bouton-seuil", "click", {});
  resultats.push(
    verif(
      "au-delà du seuil, l'alerte dit que le seuil est atteint",
      depasse.htmlPanneau().includes("a atteint le seuil fixé"),
      "fil : « " + depasse.htmlPanneau().slice(0, 140) + " »",
    ),
  );

  // 4. Le mode simple est supprimé (phase 20, tranche A) : sur un appareil qui
  //    l'avait retenu, la jauge s'affiche comme partout, et l'alerte du seuil reste
  //    dans le fil (critère 11).
  const ancienSimple = await ouvrirEtLaisserFaire(avecUsage(4800), {
    stockage: { "obsia.mode": "simple", "obsia.seuil": "5000" },
  });
  // Un seuil rangé avant le passage aux tokens (en caractères, sans marque
  // d'unité) est converti une fois : 5 000 caractères → 1 250 tokens.
  resultats.push(
    verif(
      "un seuil rangé en caractères est converti une fois en tokens (÷ 4)",
      ancienSimple.stockage()["obsia.seuil"] === "1250" && ancienSimple.stockage()["obsia.seuil.unite"] === "tokens",
      "stockage : " + JSON.stringify(ancienSimple.stockage()),
    ),
  );
  resultats.push(
    verif(
      "sur un appareil qui avait retenu l'ancien mode simple, la jauge s'affiche",
      ancienSimple.el("jauge").style.display !== "none",
      "display = " + ancienSimple.el("jauge").style.display,
    ),
  );
  resultats.push(
    verif(
      "et l'alerte du seuil reste dans le fil",
      ancienSimple.htmlPanneau().includes("approche du seuil fixé"),
      "fil : « " + ancienSimple.htmlPanneau().slice(0, 140) + " »",
    ),
  );

  // 4 bis. Jauge en tokens (2026-12-04) : des tokens rapportés font foi, et la
  //    fenêtre du modèle donne la limite — sans seuil, et propre à chaque modèle.
  const avecTokens = (usage) => (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (chemin === "/sessions/s1" && methode === "GET") corps.usage_contexte = { caracteres: 99999, tours: 1, ...usage };
    return { statut: 200, corps };
  };
  const fenetre = await ouvrirEtLaisserFaire(avecTokens({ tokens: 170000, fenetre: 200000 }));
  resultats.push(
    verif(
      "tokens et fenêtre : la jauge donne la part de la fenêtre du modèle, sans seuil",
      fenetre.el("jauge").innerHTML.includes("85 %") && fenetre.el("jauge").innerHTML.includes("tokens"),
      "jauge : « " + fenetre.el("jauge").innerHTML + " »",
    ),
  );
  resultats.push(
    verif(
      "tokens et fenêtre : l'alerte prévient avant la fin de la fenêtre",
      fenetre.htmlPanneau().includes("approche de la fenêtre du modèle") && fenetre.htmlPanneau().includes(MILLIERS(170000)),
      "fil : « " + fenetre.htmlPanneau().slice(0, 160) + " »",
    ),
  );
  const tokensSeuls = await ouvrirEtLaisserFaire(avecTokens({ tokens: 4321 }));
  resultats.push(
    verif(
      "tokens sans fenêtre ni seuil : le compte en tokens, pas les caractères, sans pourcentage",
      tokensSeuls.el("jauge").innerHTML.includes(MILLIERS(4321)) && !tokensSeuls.el("jauge").innerHTML.includes(MILLIERS(99999))
        && !tokensSeuls.el("jauge").innerHTML.includes("%"),
      "jauge : « " + tokensSeuls.el("jauge").innerHTML + " »",
    ),
  );

  // 5. Un compte inconnu ne se lit pas « zéro » : un zéro n'avertirait jamais.
  const inconnu = await ouvrirEtLaisserFaire((methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (chemin === "/sessions/s1" && methode === "GET") corps.usage_contexte = { caracteres: null, tours: 0 };
    return { statut: 200, corps };
  });
  resultats.push(
    verif(
      "un compte que le serveur ne sait pas faire se dit, au lieu de valoir zéro",
      inconnu.el("jauge").innerHTML.includes("—") && !inconnu.el("jauge").innerHTML.includes(MILLIERS(0)),
      "jauge : « " + inconnu.el("jauge").innerHTML + " »",
    ),
  );

  return resultats;
}

// --- phase 12 : repartir à zéro sans fermer la session ---------------------
// US-27 et critère 11. Ce que ce scénario mesure : le geste part au premier clic
// (depuis la phase 19, une confirmation est demandée avant ; le harnais y répond
// oui), le fil est vide **et le dit**, la page relit la même
// session, la jauge retombe au corps de l'agent et non à zéro, un tour envoyé
// ensuite part à la même session, et un refus du serveur s'affiche au lieu d'être
// avalé. Ce qu'il ne montre pas : que le clic est atteignable au doigt — c'est le
// navigateur qui le dira, capture à l'appui.
const TOUR_DU_FIL = {
  instruction: "Un premier sujet.",
  agent: "assistant",
  reponse: "Voici la réponse du premier sujet.",
  termine: true,
  erreur: null,
};
// 191 : la taille du corps de l'agent, ce qui repart au modèle même quand le fil est
// vide. La jauge ne lit donc pas `0` après le geste — et le dire ici empêche de
// prendre ce chiffre pour un défaut.
const CORPS_SEUL = 191;

// T1 — une délégation que l'interface n'a pas conduite. Le harness a lancé son
// sous-agent de lui-même : la page doit le dire, et **ne rien** laisser croire
// d'autre — ni carte de sous-agent (elle n'en suit aucun), ni bouton (elle n'a
// rien demandé, il n'y a donc rien à valider après coup). La délégation est un
// fait rapporté, pas une action de l'interface.
const DELEGATION_NON_CONDUITE = { id: "del-1", outil: "subagent", titre: "Lancer un sous-agent" };

async function scenarioDelegationNonConduite() {
  const resultats = [];
  const plan = (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      corps.tours = [{ ...TOUR_DU_FIL, delegations_non_conduites: [DELEGATION_NON_CONDUITE] }];
    }
    return { statut: 200, corps };
  };

  const page = await ouvrirEtLaisserFaire(plan);
  const fil = page.htmlPanneau();
  // La note elle-même, découpée : c'est ce que la personne lit, pas ce que le
  // code contient. Une phrase perdue dans le fil ne compterait pas.
  const note = fil.match(/<div class="delegation-non-conduite"[^>]*>([\s\S]*?)<\/div>/);
  const phrase = note ? note[1] : "";

  resultats.push(
    verif(
      "la phrase dit que l'interface ne l'a pas conduite",
      /n'a pas conduite/.test(phrase),
      "note : « " + (phrase || "absente") + " »",
    ),
  );
  resultats.push(
    verif(
      "elle nomme l'outil que le harness a lancé de lui-même",
      phrase.includes("subagent") && phrase.includes("Lancer un sous-agent"),
      "note : « " + (phrase || "absente") + " »",
    ),
  );
  // La carte a deux formes dans la page (proposée, et terminée repliée) et un
  // bouton : aucune des trois ne doit apparaître pour une délégation non conduite.
  const cartes = fil.includes('class="action-card sous-agent"') || fil.includes("sous-agent-fini");
  resultats.push(
    verif("aucune carte de sous-agent n'est affichée", !cartes,
      cartes ? "le fil porte une carte de sous-agent" : "le fil : « " + fil.slice(0, 160) + " »"),
  );
  const boutons = fil.includes("data-sous-agent=") || fil.includes("data-decision=");
  resultats.push(
    verif("aucun bouton de décision n'est offert — pas de validation rétroactive", !boutons,
      boutons ? "un bouton de décision est présent" : "aucun bouton"),
  );

  // Relecture adverse, PR #129, point 2 — un tour qui **échoue** après une
  // délégation native. Le garde « tour vide » ne regardait que réponse,
  // raisonnement, permission, délégation et sous-agent : l'erreur seule faisait
  // sortir avant la note, et la phrase disparaissait. La note est du contenu.
  const planEnErreur = (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      corps.tours = [{
        ...TOUR_DU_FIL,
        reponse: "",
        raisonnement: "",
        erreur: "l'agent a quitté avant la fin",
        delegations_non_conduites: [DELEGATION_NON_CONDUITE],
      }];
    }
    return { statut: 200, corps };
  };
  const pageEnErreur = await ouvrirEtLaisserFaire(planEnErreur);
  const filEnErreur = pageEnErreur.htmlPanneau();
  resultats.push(
    verif(
      "un tour en erreur garde la phrase de la délégation",
      filEnErreur.includes("delegation-non-conduite") && /n'a pas conduite/.test(filEnErreur),
      "panneau : " + filEnErreur.slice(0, 220),
    ),
  );
  return resultats;
}

// M4 (US-105) — la fin d'un tour a rattaché la conversation au carnet qu'elle a
// créé, ou a dit pourquoi elle ne l'a pas fait. Une ligne sous le tour, en
// texte : le titre d'un carnet vient du coffre, il s'échappe.
async function scenarioRattachement() {
  const resultats = [];
  const RATTACHE = { carnet: "PROJETS/alpha/carnets/2026-12-22-alpha-premier.md", projet: "alpha",
    titre: "Premier <img src=x onerror=alert(1)> chantier" };
  const REFUS = { refus: "Plusieurs carnets créés pendant ce tour : on ne devine pas lequel est celui de la conversation.",
    carnets: ["PROJETS/delta/carnets/2026-12-22-delta-un.md", "PROJETS/delta/carnets/2026-12-22-delta-deux.md"] };
  const plan = (rattachement) => (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") corps.tours = [{ ...TOUR_DU_FIL, rattachement }];
    return { statut: 200, corps };
  };
  const ligne = (fil) => {
    const m = fil.match(/<div class="rattachement[^"]*"[^>]*>([\s\S]*?)<\/div>/);
    return m ? m[1] : "";
  };

  const filRattache = (await ouvrirEtLaisserFaire(plan(RATTACHE))).htmlPanneau();
  const phrase = ligne(filRattache);
  resultats.push(verif(
    "un tour qui a rattaché la conversation porte la ligne « Conversation rattachée au chantier … — carnet … »",
    phrase.includes("Conversation rattachée au chantier") && phrase.includes("alpha") && phrase.includes("Premier"),
    "ligne : « " + (phrase || "absente") + " »"));
  resultats.push(verif(
    "le titre du carnet est échappé : aucune balise du coffre n'entre dans le fil",
    !filRattache.includes("<img src=x") && phrase.includes("&lt;img"),
    "ligne : « " + phrase + " »"));

  const filRefus = (await ouvrirEtLaisserFaire(plan(REFUS))).htmlPanneau();
  const refus = ligne(filRefus);
  resultats.push(verif(
    "un refus de rattachement dit pourquoi et nomme les carnets",
    refus.includes("on ne devine pas") && refus.includes("delta-un") && refus.includes("delta-deux"),
    "ligne : « " + (refus || "absente") + " »"));

  const filSans = (await ouvrirEtLaisserFaire(plan(null))).htmlPanneau();
  resultats.push(verif(
    "un tour sans rattachement n'a pas de ligne",
    !/class="rattachement/.test(filSans),
    "fil : « " + filSans.slice(0, 160) + " »"));
  return resultats;
}

async function scenarioRepartirAZero() {
  const resultats = [];
  let vide = false;
  let serveurRefuse = false;
  const plan = (methode, chemin) => {
    if (methode === "POST" && chemin === "/sessions/s1/reinitialisation") {
      if (serveurRefuse) return { statut: 409, corps: { erreur: "1 tour encore en cours sur cette session." } };
      vide = true;
      return { statut: 200, corps: { tours_retires: 1 } };
    }
    const corps = donneesPlausibles(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      corps.tours = vide ? [] : [TOUR_DU_FIL];
      corps.usage_contexte = vide ? { caracteres: CORPS_SEUL, tours: 0 } : { caracteres: 4800, tours: 1 };
    }
    return { statut: 200, corps };
  };

  const page = await ouvrirEtLaisserFaire(plan);
  resultats.push(
    verif(
      "le fil montre une réponse avant le geste",
      page.htmlPanneau().includes(TOUR_DU_FIL.reponse),
      "fil : « " + page.htmlPanneau().slice(0, 140) + " »",
    ),
  );

  const avant = page.appels.length;
  await page.cliquer("bouton-reinitialiser");
  await laisserFaire();
  const partis = page.appels.slice(avant).map((a) => a.methode + " " + a.chemin);
  resultats.push(
    verif(
      "le geste part au premier clic, sans rien demander avant",
      partis.includes("POST /sessions/s1/reinitialisation"),
      "appels partis : " + (partis.join(" ; ") || "aucun"),
    ),
  );
  resultats.push(
    verif(
      "après le geste, le fil est vide et le dit",
      !page.htmlPanneau().includes(TOUR_DU_FIL.reponse) && page.htmlPanneau().includes("aucun tour pour l'instant"),
      "fil : « " + page.htmlPanneau().slice(0, 160) + " »",
    ),
  );
  resultats.push(
    verif(
      "la page relit la même session après le geste",
      partis.includes("GET /sessions/s1"),
      "appels partis : " + partis.join(" ; "),
    ),
  );
  resultats.push(
    verif(
      "la jauge retombe au corps de l'agent, pas à zéro",
      // Estimé en tokens depuis le 2026-12-06 (caractères ÷ 4).
      page.el("jauge").innerHTML.includes(">≈ " + MILLIERS(Math.round(CORPS_SEUL / 4)) + " tokens<"),
      "jauge : « " + page.el("jauge").innerHTML + " »",
    ),
  );

  // La session reste utilisable : le tour suivant part à la même adresse, donc avec
  // le même identifiant, le même agent et les mêmes droits.
  page.el("instruction").value = "Un sujet tout neuf après le geste.";
  await page.cliquer("bouton-lancer");
  await laisserFaire();
  const suivants = page.appels.map((a) => a.methode + " " + a.chemin);
  resultats.push(
    verif(
      "un tour envoyé après le geste part à la même session",
      suivants.includes("POST /sessions/s1/tours"),
      "appels partis : " + suivants.slice(-2).join(" ; "),
    ),
  );

  // Un refus du serveur — un tour tourne encore — n'est pas avalé.
  serveurRefuse = true;
  await page.cliquer("bouton-reinitialiser");
  await laisserFaire();
  resultats.push(
    verif(
      "un refus du serveur s'affiche, au lieu d'être avalé",
      page.refusVisible() && page.texteRefus().includes("encore en cours"),
      "écran : « " + (page.texteRefus() || "(rien)") + " »",
    ),
  );

  return resultats;
}


// Tous les gestes de l'interface, refusés un par un. C'est ce qui donne un sens à
// « tous les chemins » : le refus doit atteindre l'écran **et nommer la route
// refusée**, geste après geste. La liste ci-dessous est confrontée à celle que la
// page porte réellement (`gestes`), pour qu'un geste ajouté demain ne passe pas
// entre les mailles sans qu'on s'en aperçoive.
// --- phase 13 : les serveurs MCP déclarés --------------------------------
// Trois choses à montrer, et une à ne pas montrer : la liste vient du serveur et
// personne ne la fabrique dans la page ; un serveur muet est **nommé** avec la
// raison constatée ; un serveur déclaré sans configuration ne s'active pas ; et
// nulle part le mot « panne » ne vient qualifier un outil qui ne répond pas —
// c'est un outil qui manque, pas l'interface ni le modèle qui tombent (US-24).
//
// Ce que ce harnais ne montre pas : que la ligne est peinte, ni que le bouton a
// l'air inerte. Ça se regarde dans le navigateur, et le carnet dit où.
// La réouverture (US-1). Le mode simple et sa bascule sont partis (phase 20,
// tranche A) ; ce qui reste de la phase 17, c'est que rouvrir l'interface rend
// **le fil où l'on était**, pas le premier de la liste — et qu'un appareil qui
// avait retenu « simple » s'ouvre comme les autres, la clé effacée.
async function scenarioReouverture() {
  const r = [];
  const CHANTIER = "Faire le café.md";
  const equipe = { agents: [{ agent: "batisseur", fournisseur: "acp", modele: "llama3", role: "construire" }] };
  // Deux fils, et le second porte un chantier : c'est le seul cas où « rendre le
  // fil où l'on était » se distingue de « prendre le premier de la liste ».
  const plan = (methode, chemin) => {
    if (chemin === "/sessions" && methode === "GET") {
      return { statut: 200, corps: { sessions: [
        { id: "s1", agent: "assistant", modele: "llama3" },
        { id: "s2", agent: "batisseur", modele: "llama3" },
      ] } };
    }
    for (const id of ["s1", "s2"]) {
      if (chemin === `/sessions/${id}` && methode === "GET") {
        return { statut: 200, corps: {
          id, agent: "batisseur", modele: "llama3", chantier: CHANTIER, equipe,
          tours: [{ role: "assistant", reponse: `réponse du ${id === "s1" ? "premier" : "second"} fil`, termine: true }],
          presence_agents: { batisseur: "present" },
          usage_contexte: { caracteres: 4800, tours: 1 },
        } };
      }
    }
    // US-73 (phase 25, tranche F1) : le chargement appelle aussi
    // `GET /chantiers` — la réponse plausible doit porter son enveloppe
    // `{statut, corps}`, comme partout ailleurs dans ce scénario.
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };

  // 1. Ouverture ordinaire : le premier fil, et le chantier dit.
  const ordinaire = await ouvrirEtLaisserFaire(plan);
  // US-85 (phase 27) : plus de menu des conversations — la conversation ouverte
  // est celle que la page mémorise.
  r.push(verif("le premier fil est celui qui s'ouvre", ordinaire.stockage()["obsia.session"] === "s1", ordinaire.stockage()["obsia.session"]));
  r.push(verif("le fil nomme son chantier", ordinaire.htmlPanneau().includes(CHANTIER), "chantier absent"));

  // 2. On rouvre : le fil laissé — pas le premier de la liste —, même sur un
  //    appareil qui avait retenu l'ancien mode simple.
  const rouvert = await ouvrirEtLaisserFaire(plan, {
    stockage: { "obsia.mode": "simple", "obsia.session": "s2" },
  });
  r.push(verif("la réouverture rend le fil où l'on était", rouvert.htmlPanneau().includes("réponse du second fil"), "ce n'est pas le fil mémorisé"));
  r.push(verif("et c'est lui qui est ouvert", rouvert.stockage()["obsia.session"] === "s2", rouvert.stockage()["obsia.session"]));
  r.push(verif("le chantier y est nommé, comme partout", rouvert.htmlPanneau().includes(CHANTIER), "chantier absent"));
  r.push(verif("la clé de l'ancien mode est effacée de l'appareil", !("obsia.mode" in rouvert.stockage()), JSON.stringify(rouvert.stockage())));
  return r;
}

async function scenarioServeursMcp() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => ({
    statut: 200,
    corps: donneesPlausibles(methode, chemin),
  }));
  await page.cliquer("bouton-mcp");
  const html = String(page.el("mcp").innerHTML);

  const avecClasse = html.includes("serveurs-mcp");
  const nommeMuet = html.includes("chrome-devtools") && html.includes("commande absente du PATH");
  const sansConfig = /gisement[\s\S]*configuration absente/.test(html);
  const sansPanne = !/panne/i.test(html);
  const sansBouton = !/<button/.test(html);
  const lit = page.appels.some((a) => a.methode === "GET" && a.chemin === "/mcp");

  return [
    verif("le bouton MCP lit la liste sur le serveur", lit, "le panneau ne l'a pas demandée"),
    verif(
      "les serveurs du coffre sont affichés, dans une liste",
      avecClasse && html.includes("coffre-parent") && html.includes("chrome-devtools"),
      "panneau : " + html.slice(0, 160),
    ),
    verif(
      "un serveur muet est nommé, avec la raison constatée",
      nommeMuet,
      "panneau : " + html.slice(0, 240),
    ),
    verif(
      "un serveur déclaré sans configuration le dit",
      sansConfig,
      "« configuration absente » non dit pour gisement",
    ),
    verif(
      "un outil qui ne répond pas n'est jamais appelé « en panne »",
      sansPanne,
      "le mot « panne » apparaît dans le panneau",
    ),
    // Phase 21 (US-57) : le module contrôle, il n'active plus rien.
    verif("le module n'a plus aucun bouton d'activation", sansBouton, "un bouton reste dans le panneau"),
    verif(
      "il dit qu'un agent sans version n'a aucun MCP",
      html.includes("sans version"),
      "la note du serveur n'est pas affichée",
    ),
  ];
}

// Phase 14 : les fichiers du coffre, en lecture seule.
//
// Ce scénario ne vérifie pas seulement que la liste s'affiche : il vérifie que
// la page **ne compose pas** de chemin. Elle reçoit « SAVOIRS/note.md » du
// serveur, et c'est ce qu'elle redemande — un « .. » fabriqué côté page serait
// un chemin que le serveur n'a jamais validé.
//
// Il vérifie aussi la copie, et c'est le cas le plus utile : le harnais n'a pas
// de `navigator`, donc pas d'API de copie — exactement ce qu'un navigateur hors
// contexte sûr offre, c'est-à-dire ici le cas normal. La page doit alors dire
// que la copie est à faire à la main, pas prétendre avoir copié.
async function scenarioFichiersCoffre() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => ({
    statut: 200,
    corps: donneesPlausibles(methode, chemin),
  }));

  await page.cliquer("bouton-fichiers");
  const racine = String(page.el("fichiers").innerHTML);
  const visible = page.el("fichiers").style.display;

  await page.evenement("fichiers", "click", {
    target: { closest: () => ({ dataset: { coffre: "ouvrir", chemin: "SAVOIRS" } }) },
  });
  const dossier = String(page.el("fichiers").innerHTML);

  // Relecture de la PR #43, point (c) : le geste « remonter » doit demander le
  // **parent** reçu du serveur (`parent: ""` pour SAVOIRS), pas le dossier
  // qu'on vient de quitter. Sans ce contrôle, une régression qui transmettrait
  // le chemin courant laisserait le panneau sur place, sans que rien ne
  // proteste : aucune autre suite ne rejoue ce geste.
  const avantMontee = page.appels.length;
  await page.evenement("fichiers", "click", {
    target: { closest: () => ({ dataset: { coffre: "monter", chemin: "" } }) },
  });
  const apresMontee = page.appels
    .slice(avantMontee)
    .filter((a) => a.methode === "GET" && a.chemin.startsWith("/coffre"))
    .map((a) => a.chemin);
  const racineRetrouvee = String(page.el("fichiers").innerHTML);

  await page.evenement("fichiers", "click", {
    target: { closest: () => ({ dataset: { coffre: "lire", chemin: "SAVOIRS/note.md" } }) },
  });
  const fichier = String(page.el("fichiers").innerHTML);

  await page.evenement("fichiers", "click", {
    target: { closest: () => ({ dataset: { coffre: "copier", chemin: "SAVOIRS/note.md" } }) },
  });
  const apresCopie = String(page.el("fichiers").innerHTML);

  const lus = page.appels
    .filter((a) => a.methode === "GET" && a.chemin.startsWith("/coffre"))
    .map((a) => a.chemin);

  return [
    verif(
      "le bouton Fichiers demande la racine du coffre au serveur",
      lus.includes("/coffre"),
      "appels : " + lus.join(" | "),
    ),
    verif(
      "la racine s'affiche avec ses dossiers et ses fichiers",
      visible === "block" && racine.includes("SAVOIRS") && racine.includes("note.md"),
      "panneau : " + racine.slice(0, 200),
    ),
    verif(
      "le panneau dit qu'il ne modifie rien — sans quoi il faudrait le croire sur parole",
      /Lecture seule/.test(racine),
      "aucune mention de lecture seule",
    ),
    verif(
      "ouvrir un dossier redemande exactement le chemin reçu, sans le composer",
      lus.includes("/coffre?chemin=SAVOIRS") && dossier.includes("vide.txt"),
      "appels : " + lus.join(" | "),
    ),
    verif(
      "remonter demande le dossier parent, pas celui qu'on vient de quitter",
      apresMontee.length === 1 && apresMontee[0] === "/coffre?chemin=",
      "appels après le geste : " + (apresMontee.join(" | ") || "(aucun)") +
        " — le dossier courant était SAVOIRS",
    ),
    verif(
      "après avoir remonté, le panneau montre de nouveau la racine",
      /racine/i.test(racineRetrouvee) && racineRetrouvee.includes("note.md"),
      "panneau : " + racineRetrouvee.slice(0, 200),
    ),
    verif(
      "un fichier ouvert montre son chemin et son contenu",
      fichier.includes("SAVOIRS/note.md") && fichier.includes("Une note."),
      "panneau : " + fichier.slice(0, 240),
    ),
    verif(
      "sans API de copie, la page ne prétend pas avoir copié",
      /Copie automatique indisponible/.test(apresCopie) && !/Chemin copié/.test(apresCopie),
      "panneau : " + apresCopie.slice(0, 240),
    ),
  ];
}

const GESTES = [
  { geste: "bouton-chantiers:click", cible: "GET /chantiers", declencher: (p) => p.cliquer("bouton-chantiers") },
  { geste: "bouton-equipes:click", cible: "GET /equipes", declencher: (p) => p.cliquer("bouton-equipes") },
  { geste: "bouton-nouvelle:click", cible: "GET /agents", declencher: (p) => p.cliquer("bouton-nouvelle") },
  { geste: "bouton-creer:click", cible: "POST /sessions", declencher: (p) => p.cliquer("bouton-creer") },
  {
    geste: "bouton-lancer:click",
    cible: "POST /sessions/s1/tours",
    declencher: async (p) => {
      p.el("instruction").value = "une consigne";
      await p.cliquer("bouton-lancer");
    },
  },
  // Phase 29 (US-86) : arrêter le tour en cours.
  { geste: "bouton-arreter:click", cible: "POST /sessions/s1/arret", declencher: (p) => p.cliquer("bouton-arreter") },
  // M1b : la boucle d'équipe — ouvrir, puis les trois décisions de la revue.
  // M1b-4 : le bilan — l'écrire (aperçu d'abord) ou le refuser.
  { geste: "bilan-ecrire:click", cible: "POST /sessions/s1/bilan", declencher: (p) => p.cliquer("bilan-ecrire") },
  { geste: "bilan-refuser:click", cible: "POST /sessions/s1/bilan", declencher: (p) => p.cliquer("bilan-refuser") },
  { geste: "boucle-abandonner:click", cible: "POST /sessions/s1/revue", declencher: (p) => p.cliquer("boucle-abandonner") },
  { geste: "boucle-approuver:click", cible: "POST /sessions/s1/revue", declencher: (p) => p.cliquer("boucle-approuver") },
  { geste: "boucle-laisser:click", cible: "POST /sessions/s1/reprise", declencher: (p) => p.cliquer("boucle-laisser") },
  { geste: "boucle-ouvrir:click", cible: "POST /sessions/s1/boucle", declencher: (p) => p.cliquer("boucle-ouvrir") },
  { geste: "boucle-reprendre:click", cible: "POST /sessions/s1/reprise", declencher: (p) => p.cliquer("boucle-reprendre") },
  { geste: "boucle-reviser:click", cible: "POST /sessions/s1/revue", declencher: (p) => p.cliquer("boucle-reviser") },
  { geste: "bouton-appairer:click", cible: "GET /appairage", declencher: (p) => p.cliquer("bouton-appairer") },
  // US-85 (phase 27) : une conversation s'ouvre au panneau Conversations
  // (relecture PR #103, FAIBLE 4 — remplace le menu des conversations).
  {
    geste: "panneau-gauche:click",
    cible: "GET /sessions/s1",
    declencher: (p) => p.evenement("panneau-gauche", "click", { target: { closest: (q) => (q === "button" ? { dataset: { ouvrirSession: "s1" } } : null) } }),
  },
  {
    geste: "chantiers:click",
    cible: "POST /sessions",
    declencher: (p) =>
      p.evenement("chantiers", "click", { target: { closest: () => ({ dataset: { chantier: "PROJETS/x/carnets/c.md" } }) } }),
  },
  {
    geste: "equipes:click",
    cible: "POST /sessions",
    declencher: (p) =>
      p.evenement("equipes", "click", { target: { closest: () => ({ dataset: { equipe: "Revue de code" } }) } }),
  },
  {
    geste: "tache:click",
    cible: "POST /sessions/s1/permission",
    declencher: (p) =>
      p.evenement("tache", "click", {
        target: { closest: () => ({ dataset: { permission: "p1", decision: "accepter" } }) },
      }),
  },
  // Phase 22, B1 : valider un sous-agent ; un refus du serveur doit se lire.
  {
    geste: "tache:click",
    cible: "POST /sessions/s1/sous-agent/c1",
    declencher: (p) =>
      p.evenement("tache", "click", {
        target: { closest: () => ({ dataset: { sousAgent: "c1", geste: "valider" } }) },
      }),
  },
  // Choisir la version sur la carte est local : rien ne part avant « Valider ».
  {
    geste: "tache:change",
    cible: null,
    declencher: (p) =>
      p.evenement("tache", "change", {
        target: { closest: () => ({ dataset: { sousAgentVersion: "c1" }, value: "v2" }) },
      }),
  },
  // T3c : choisir « lecture seule » / « écriture validée » est local, comme le
  // choix de version — rien ne part avant « Valider », et le choix part alors
  // avec la décision.
  {
    geste: "tache:change-ecriture",
    cible: null,
    declencher: (p) =>
      p.evenement("tache", "change", {
        target: { closest: () => ({ dataset: { sousAgentEcriture: "c1" }, value: "ecriture" }) },
      }),
  },
  // Geste **local** : fixer le seuil ne demande rien au serveur, et c'est bien ce
  // qu'il prouve. C'est aussi la seule façon de vérifier que le seuil ne part pas.
  {
    geste: "bouton-seuil:click",
    cible: null,
    declencher: (p) => {
      p.el("seuil").value = "5000";
      return p.evenement("bouton-seuil", "click", {});
    },
  },
  // Phase 12 : le seul geste qui **écrit** dans la session sans passer par un tour.
  // Refusé par le serveur, il doit nommer sa route comme les autres — un geste qui
  // vide un fil et ne dit rien quand il échoue serait le pire des deux mondes.
  {
    geste: "bouton-reinitialiser:click",
    cible: "POST /sessions/s1/reinitialisation",
    declencher: (p) => p.cliquer("bouton-reinitialiser"),
  },
  // 2026-12-10 : le même geste depuis le menu « + » du téléphone, même route.
  {
    geste: "bouton-reinitialiser-menu:click",
    cible: "POST /sessions/s1/reinitialisation",
    declencher: (p) => p.cliquer("bouton-reinitialiser-menu"),
  },
  // Phase 13 : les serveurs MCP — ouvrir la liste, une lecture. Depuis la
  // phase 21, on n'embarque plus un outil ici, mais sur une version.
  { geste: "bouton-mcp:click", cible: "GET /mcp", declencher: (p) => p.cliquer("bouton-mcp") },
  // Tranche U1 : la section « Mise à jour » — une lecture du clone.
  { geste: "bouton-mise-a-jour:click", cible: "GET /mise-a-jour", declencher: (p) => p.cliquer("bouton-mise-a-jour") },
  // Tranche U2 : le bouton Redémarrer, par l'écouteur délégué du panneau.
  {
    geste: "mise-a-jour:click",
    cible: "POST /mise-a-jour/redemarrage",
    declencher: async (p) => { await p.cliquer("bouton-mise-a-jour"); return p.evenement("mise-a-jour", "click", CLIC_REDEMARRER); },
  },
  // Phase 21 : cocher un MCP sur une version — une écriture, dans le dossier de
  // données de l'interface seulement. Les cases se lisent dans le bloc de la
  // version, que la cible désigne.
  {
    geste: "agents:change",
    cible: "POST /versions/v1/mcp",
    declencher: (p) =>
      p.evenement("agents", "change", {
        target: {
          id: "",
          dataset: { versionMcp: "v1" },
          closest: () => ({ querySelectorAll: () => [{ value: "coffre-parent" }] }),
        },
      }),
  },
  // Le même formulaire, ouvert depuis Sous-agents : son panneau porte le même écouteur.
  {
    geste: "sous-agents:change",
    cible: "POST /versions/v1/mcp",
    declencher: (p) =>
      p.evenement("sous-agents", "change", {
        target: {
          id: "",
          dataset: { versionMcp: "v1" },
          closest: () => ({ querySelectorAll: () => [{ value: "coffre-parent" }] }),
        },
      }),
  },
  // Phase 14 : deux gestes de **lecture** seulement. Il n'y en a pas de troisième
  // pour écrire, et c'est justement ce que la suite vérifie côté serveur.
  { geste: "bouton-fichiers:click", cible: "GET /coffre", declencher: (p) => p.cliquer("bouton-fichiers") },
  // Relecture de la PR #43, point (c) : le geste « remonter » a lui aussi un
  // chemin attendu — le **parent** rendu par le serveur, vidé pour un dossier de
  // premier niveau. Le refus doit donc tomber sur `/coffre?chemin=`, et non sur
  // le dossier dont on sort.
  {
    geste: "fichiers-monter:click",
    cible: "GET /coffre?chemin=",
    declencher: async (p) => {
      await p.cliquer("bouton-fichiers");
      await p.evenement("fichiers", "click", {
        target: { closest: () => ({ dataset: { coffre: "ouvrir", chemin: "SAVOIRS" } }) },
      });
      await p.evenement("fichiers", "click", {
        target: { closest: () => ({ dataset: { coffre: "monter", chemin: "" } }) },
      });
    },
  },
  {
    geste: "fichiers:click",
    cible: "GET /coffre/fichier?chemin=SAVOIRS%2Fnote.md",
    declencher: (p) =>
      p.evenement("fichiers", "click", {
        target: { closest: () => ({ dataset: { coffre: "lire", chemin: "SAVOIRS/note.md" } }) },
      }),
  },
  // Phase 16 : « Dicter » est le **seul** geste de la voix qui parte d'un clic.
  // `cible: null` est ici une décision, pas un oubli : dans ce harnais il n'y a
  // ni contexte sûr, ni `MediaRecorder`, ni service vocal configuré (le faux
  // serveur ne connaît pas `/voix`). Le geste doit donc ne **rien** demander au
  // serveur, et le dire. Un enregistrement réel ne se simule pas : le carnet de
  // la phase 16 dit où il se prouve à la main.
  {
    geste: "bouton-dicter:click",
    cible: null,
    declencher: (p) => p.cliquer("bouton-dicter"),
  },
  // Phase 20, tranche D (US-53) : « Revenir à la disposition par défaut » —
  // une écriture (efface la copie propre). Le geste a besoin d'une session
  // ouverte : on amorce le stockage avec `obsia.session` (relecture #85, M4).
  {
    geste: "bouton-defaut-disposition:click",
    cible: "POST /disposition/defaut",
    depart: { stockage: { "obsia.session": "s1" } },
    declencher: (p) => p.cliquer("bouton-defaut-disposition"),
  },
  // Phase 24, tranche E4 (US-69) : rétracter/dérétracter Conversations est un
  // geste **local** — il ne demande rien au serveur (relecture #90, FAIBLE 2 :
  // le geste était dans le catalogue attendu mais personne ne le cliquait ici).
  {
    geste: "bouton-retracter-conversations:click",
    cible: null,
    declencher: (p) => p.cliquer("bouton-retracter-conversations"),
  },
  // Phase 24, tranche E2 (US-66/67) : trois gestes **locaux** du panneau
  // Agents restructuré — déplier le formulaire de création, ouvrir le
  // sous-menu « Version par défaut », annuler le formulaire. Aucun ne demande
  // rien au serveur ; ce qu'ils font est mesuré dans Chromium par
  // `tests/test_panneau_agents_page.py`.
  {
    geste: "bouton-creer-version-deplier:click",
    cible: null,
    declencher: (p) => p.cliquer("bouton-creer-version-deplier"),
  },
  {
    geste: "bouton-version-defaut:click",
    cible: null,
    declencher: (p) => p.cliquer("bouton-version-defaut"),
  },
  {
    geste: "bouton-annuler-version:click",
    cible: null,
    declencher: (p) => p.cliquer("bouton-annuler-version"),
  },
  // Relecture #91, FAIBLE 3 : le clavier du sous-menu est dans le catalogue
  // attendu — il doit être exercé ici, lui aussi. Geste **local** : fermer au
  // clavier (Échap sur le menu, Échap sur le bouton) ne demande rien au serveur.
  {
    geste: "menu-version-defaut:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("menu-version-defaut", "keydown", { key: "Escape", preventDefault() {}, stopPropagation() {} }),
  },
  // Relecture #91, R2 : la branche flèche du même handler, exercée elle aussi.
  // Le mock retourne une liste vide (le handler retourne tôt) : la preuve du
  // déplacement de focus et du rebouclage vit dans Chromium, scénario
  // « menu-clavier » de `tests/phase24e2.mjs`.
  {
    geste: "menu-version-defaut:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("menu-version-defaut", "keydown", { key: "ArrowDown", preventDefault() {}, stopPropagation() {} }),
  },
  {
    geste: "bouton-version-defaut:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("bouton-version-defaut", "keydown", { key: "Escape", preventDefault() {}, stopPropagation() {} }),
  },  // 2026-11-16 : la page Voix — deux écritures/lectures du serveur, refusées
  // elles nomment leur route comme les autres.
  { geste: "bouton-enregistrer-voix:click", cible: "POST /voix/reglages", declencher: (p) => p.cliquer("bouton-enregistrer-voix") },
  { geste: "bouton-tester-voix:click", cible: "POST /voix/test", declencher: (p) => p.cliquer("bouton-tester-voix") },
  // DESIGN §1 bis : la barre d'onglets du téléphone — un geste **local**,
  // mesuré dans Chromium par `tests/test_barre_onglets.py`.
  {
    geste: "barre-onglets:click",
    cible: null,
    declencher: (p) =>
      p.evenement("barre-onglets", "click", { target: { closest: (q) => (q === "button[data-onglet]" ? { dataset: { onglet: "fil" } } : null) }, stopPropagation() {} }),
  },
  // DESIGN §1 bis : le titre ouvre la liste des conversations (local).
  { geste: "titre-app:click", cible: null, declencher: (p) => p.cliquer("titre-app") },
  { geste: "titre-app:keydown", cible: null, declencher: (p) => p.evenement("titre-app", "keydown", { key: "Enter", preventDefault() {}, stopPropagation() {} }) },
  { geste: "projet-courant:click", cible: null, declencher: (p) => p.cliquer("projet-courant") },
  { geste: "projet-courant:keydown", cible: null, declencher: (p) => p.evenement("projet-courant", "keydown", { key: "Enter", preventDefault() {}, stopPropagation() {} }) },
  // Le menu « + » de la barre : des gestes **locaux** (ouvrir, Échap, flèches),
  // mesurés dans Chromium par `tests/test_fil_mobile_page.py`.
  { geste: "bouton-options:click", cible: null, declencher: (p) => p.cliquer("bouton-options") },
  {
    geste: "bouton-options:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("bouton-options", "keydown", { key: "Escape", preventDefault() {}, stopPropagation() {} }),
  },
  {
    geste: "menu-options:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("menu-options", "keydown", { key: "Escape", preventDefault() {}, stopPropagation() {} }),
  },
  {
    geste: "menu-options:keydown",
    cible: null,
    declencher: (p) =>
      p.evenement("menu-options", "keydown", { key: "ArrowDown", preventDefault() {}, stopPropagation() {} }),
  },
];

// Bac selon le niveau (2026-11-16) : la carte dit, **par version**, si le
// sous-agent part dans le bac (coffre en lecture, écrit dans son dossier du
// bac, réseau par le relais) ou hors bac (zones permises, réseau direct).
async function scenarioBacSelonNiveau() {
  const versions = [
    { id: "v-prudent", nom: "prudent", niveau: "prudent", bac: true, reseau: "relais",
      lancable: true },
    { id: "v-editeur", nom: "éditeur", niveau: "confiance", bac: false, reseau: "direct",
      lancable: true },
  ];
  const plan = (versionId) => (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [
            {
              ...TOUR_DU_FIL, num: 1, reponse: "",
              sous_agent: {
                id: "c1", appelant: "assistant", tache: "rédiger une note", chemins: [],
                statut: "proposee", version_id: versionId, versions,
              },
            },
          ],
        },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const resultats = [];
  for (const [id, attendu] of [
    ["v-prudent", "Dans le bac (coffre en lecture, écrit dans EN-VRAC/&lt;version&gt;/, réseau par le relais)"],
    ["v-editeur", "Hors bac (écrit dans les zones permises, réseau direct)"],
  ]) {
    const p = await ouvrirEtLaisserFaire(plan(id));
    const fil = p.htmlPanneau();
    resultats.push(
      verif(
        `la version ${id === "v-prudent" ? "prudente" : "de confiance"} dit « ${attendu} »`,
        fil.includes(attendu),
        "fil : « " + fil.slice(0, 260) + " »",
      ),
    );
  }
  return resultats;
}

// T2 — la file des sous-agents. Depuis que l'appel ne bloque plus, un sous-agent
// peut finir **après** son tour : son compte rendu doit donc s'afficher sur un tour
// déjà terminé. Et une carte en file doit dire **son rang** — sans quoi une attente
// longue se lirait comme une panne.
async function scenarioFileSousAgents() {
  const carteEnFile = {
    id: "c1", appelant: "assistant", tache: "télécharger les données", chemins: ["PROJETS/x"],
    statut: "en_file", rang: 2,
  };
  const carteTerminee = {
    id: "c2", appelant: "assistant", tache: "compter les lignes", chemins: [],
    statut: "termine", compte_rendu: "42 lignes comptées",
  };
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [
            { ...TOUR_DU_FIL, num: 1, sous_agent: carteTerminee },
            { ...TOUR_DU_FIL, num: 2, reponse: "", sous_agent: carteEnFile },
          ],
        },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const fil = page.htmlPanneau();
  return [
    verif("une carte en file dit son rang",
      fil.includes("2e dans la file"), "fil : « " + fil.slice(0, 200) + " »"),
    verif("et elle nomme la tâche qui attend",
      fil.includes("télécharger les données"), "fil : « " + fil.slice(0, 200) + " »"),
    verif("un sous-agent qui finit après son tour affiche quand même son compte rendu",
      fil.includes("42 lignes comptées"), "fil : « " + fil.slice(0, 200) + " »"),
  ];
}

// T3c — le droit d'écrire se choisit sur la carte, et la version reste un
// plafond : une version sans droit d'écrire ne se promeut pas d'un clic.
async function scenarioEcritureParCarte() {
  // Décision 2026-11-14 : plus de choix d'écriture sur la carte — le niveau de
  // la version choisie dit seul le droit du sous-agent, et la carte le montre.
  const versions = [
    { id: "v-lecteur", nom: "lecteur", niveau: "prudent", lancable: true },
    { id: "v-ecrivain", nom: "écrivain", niveau: "confiance", lancable: true },
  ];
  const plan = (versionId) => (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [
            {
              ...TOUR_DU_FIL,
              num: 1,
              reponse: "",
              sous_agent: {
                id: "c1", appelant: "assistant", tache: "écrire un compte rendu",
                chemins: [], statut: "proposee", version_id: versionId, versions,
              },
            },
          ],
        },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const resultats = [];

  // 1) Version prudente : la carte le dit, sans proposer de choix.
  const p1 = await ouvrirEtLaisserFaire(plan("v-lecteur"));
  const fil = p1.htmlPanneau();
  resultats.push(
    verif(
      "la carte dit le niveau de la version choisie",
      fil.includes("Prudent : lecture seule"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
  );
  resultats.push(
    verif(
      "plus de choix d'écriture sur la carte",
      !fil.includes("Écriture validée") && !/data-sous-agent-ecriture/.test(fil),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
  );
  await p1.evenement("tache", "click", {
    target: { closest: () => ({ dataset: { sousAgent: "c1", geste: "valider" } }) },
  });
  const envois1 = p1.appels.filter(
    (a) => a.methode === "POST" && String(a.chemin).includes("/sous-agent/"),
  );
  const corps1 = envois1.length ? JSON.parse(envois1[envois1.length - 1].corps) : {};
  resultats.push(
    verif(
      "le clic Valider n'envoie que la décision et la version",
      corps1.decision === "valider" && "ecrire" in corps1 === false,
      "corps : " + JSON.stringify(corps1),
    ),
  );

  // 2) Version de confiance : la carte dit son niveau, mot pour mot.
  const p2 = await ouvrirEtLaisserFaire(plan("v-ecrivain"));
  const apres = p2.htmlPanneau();
  resultats.push(
    verif(
      "la carte dit le niveau de confiance",
      apres.includes("Confiance : écriture de fichiers"),
      "fil : « " + apres.slice(0, 240) + " »",
    ),
  );
  return resultats;
}

// T3b — une écriture demandée par le sous-agent. La carte doit montrer **ce qui
// serait écrit** (chemin, zone, compte de lignes, aperçu) avant tout clic, et
// dire que le sous-agent est arrêté sur sa question — sans quoi une attente se
// lirait comme une panne. La réponse ne part qu'au clic de la personne, sur sa
// propre route, et elle porte true ou false : la page ne devine rien.
async function scenarioEcritureDemandee() {
  const attente = {
    id: "e1", chemin: "EN-VRAC/idee.md", zone: "contribution",
    plus: 1, moins: 1,
    diff: "--- a/EN-VRAC/idee.md\n+++ b/EN-VRAC/idee.md\n@@ -1 +1,2 @@\n idée\n+une ligne écrite",
    etat: "attente",
  };
  const constatee = {
    id: "e2", chemin: "SAVOIRS/note.md", zone: "savoirs",
    plus: 2, moins: 1, diff: "", etat: "constatee",
  };
  const nonConstatee = {
    id: "e3", chemin: "EN-VRAC/autre.md", zone: "contribution",
    plus: 0, moins: 0, diff: "", etat: "non_constatee",
    raison: "le fichier a changé depuis l'aperçu : redemande",
  };
  const plan = (methode, chemin) => {
    const corps = donneesPlausibles(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      corps.tours = [
        {
          ...TOUR_DU_FIL, num: 1, reponse: "",
          sous_agent: {
            id: "c1", appelant: "assistant", tache: "écrire une note", chemins: ["EN-VRAC/"],
            statut: "en_cours", ecritures: [attente],
          },
        },
        {
          ...TOUR_DU_FIL, num: 2, reponse: "",
          sous_agent: {
            id: "c2", appelant: "assistant", tache: "relire une note", chemins: [],
            statut: "termine", compte_rendu: "fait", ecritures: [constatee, nonConstatee],
          },
        },
      ];
    }
    return { statut: 200, corps };
  };
  const page = await ouvrirEtLaisserFaire(plan);
  const fil = page.htmlPanneau();
  const resultats = [
    verif(
      "la carte montre le chemin qui serait écrit",
      fil.includes("EN-VRAC/idee.md"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "et sa zone, avec le compte de lignes",
      fil.includes("zone contribution") && fil.includes("+1 −1"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "l'aperçu du diff est offert sans être appliqué",
      fil.includes("Voir l'aperçu") && fil.includes("+une ligne écrite"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "elle dit que le sous-agent attend votre accord",
      fil.includes("attend votre accord"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "elle offre « Écrire » et « Refuser »",
      fil.includes(">Écrire<") && fil.includes(">Refuser<"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
  ];

  const cliquer = (cle, accord) =>
    page.evenement("tache", "click", {
      target: {
        closest: (sel) => (sel === "[data-ecriture-cle]"
          ? { dataset: { ecritureCle: cle, ecritureCarte: "c1", ecritureAccord: accord } }
          : null),
      },
    });
  const reponses = () => page.appels
    .filter((a) => a.methode === "POST" && String(a.chemin).includes("/ecritures/"))
    .map((a) => ({ chemin: a.chemin, corps: JSON.parse(a.corps || "{}") }));

  await cliquer("e1", "1");
  const apresEcrit = reponses();
  resultats.push(
    verif(
      "« Écrire » répond sur la route de l'écriture, avec accorde = true",
      apresEcrit.length === 1
        && apresEcrit[0].chemin.endsWith("/sessions/s1/sous-agent/c1/ecritures/e1")
        && apresEcrit[0].corps.accorde === true,
      "réponses : " + JSON.stringify(apresEcrit),
    ),
  );

  await cliquer("e1", "0");
  const apresRefus = reponses();
  resultats.push(
    verif(
      "« Refuser » envoie accorde = false, et pas un refus de la délégation",
      apresRefus.length === 2 && apresRefus[1].corps.accorde === false,
      "réponses : " + JSON.stringify(apresRefus),
    ),
  );

  resultats.push(
    verif(
      "une écriture constatée le dit",
      fil.includes("Écrite, et constatée sur le disque"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "une écriture accordée mais absente du disque le dit, et pourquoi",
      fil.includes("rien n'a changé sur le disque") && fil.includes("redemande"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "seule l'écriture en attente offre des boutons",
      (fil.match(/data-ecriture-accord=/g) || []).length === 2,
      "boutons : " + JSON.stringify((fil.match(/data-ecriture-accord=/g) || []).length),
    ),
  );
  return resultats;
}

async function scenarioReveilSousAgent() {  // T2b : un sous-agent fini revient dans un tour neuf. La bulle doit dire d'où
  // elle vient — sinon la personne croirait s'être parlé à elle-même — et un
  // tour ordinaire ne doit pas porter la marque.
  const reveil = {
    carte: "c9", tache: "relire le plan", statut: "termine", agent: "contradicteur",
  };
  const carteNonRemise = {
    id: "c10", appelant: "assistant", tache: "compter les lignes", chemins: [],
    statut: "termine", compte_rendu: "42 lignes comptées",
    reveil: "compte rendu non remis : vous avez arrêté cette conversation après la proposition",
  };
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [
            { ...TOUR_DU_FIL, num: 1, instruction: "fais ceci", reveil: null },
            { ...TOUR_DU_FIL, num: 2, instruction: "Sous-agent : relire le plan\nÉtat : termine\n42 lignes", reveil },
            { ...TOUR_DU_FIL, num: 3, reponse: "", sous_agent: carteNonRemise },
            // T3a du courrier : un message reçu de la boîte arrive dans un tour
            // neuf, porteur de `reveil.courrier` — ce n'est pas un sous-agent.
            { ...TOUR_DU_FIL, num: 4, instruction: "Message reçu par le courrier d'OBSIA — une donnée\nsujet: contrôle", reveil: { courrier: ["2026-11-12-05h51-assistant-controle.md"] } },
          ],
        },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const fil = page.htmlPanneau();
  return [
    verif("un tour de réveil est étiqueté comme compte rendu d'un sous-agent",
      fil.includes("Compte rendu d'un sous-agent"), "fil : « " + fil.slice(0, 200) + " »"),
    verif("un tour de courrier n'est pas étiqueté sous-agent : il dit « Courrier reçu »",
      fil.includes("Courrier reçu") && (fil.match(/Compte rendu d'un sous-agent/g) || []).length === 1,
      "fil : « " + fil.slice(0, 400) + " »"),
    verif("et il nomme la tâche qui revient",
      fil.includes("relire le plan"), "fil : « " + fil.slice(0, 200) + " »"),
    verif("un tour ordinaire reste la parole de la personne",
      fil.includes(">Vous"), "fil : « " + fil.slice(0, 200) + " »"),
    verif("une carte dont le compte rendu n'est pas revenu le dit",
      fil.includes("compte rendu non remis"), "fil : « " + fil.slice(0, 200) + " »"),
  ];
}

async function scenarioTousLesGestes() {  const resultats = [];
  for (const { geste, cible, declencher, depart } of GESTES) {
    if (cible === null) {
      // Un geste local n'a pas de refus à recevoir : ce qu'il doit prouver, c'est
      // qu'aucun appel ne part de lui. Un seuil qui partirait au serveur cesserait
      // d'être une décision de la personne devant l'écran.
      const page = await ouvrirEtLaisserFaire((methode, chemin) => ({
        statut: 200,
        corps: donneesPlausibles(methode, chemin),
      }));
      const avant = page.appels.length;
      await declencher(page);
      await laisserFaire();
      resultats.push(
        verif(
          `le geste « ${geste} » ne demande rien au serveur`,
          page.appels.length === avant,
          `appels partis : ${page.appels.length - avant}`,
        ),
      );
      continue;
    }
    const attendu = "refus : " + cible;
    const page = await ouvrirEtLaisserFaire((methode, chemin) => {
      if (methode + " " + chemin === cible) return { statut: 400, corps: { erreur: attendu } };
      return { statut: 200, corps: donneesPlausibles(methode, chemin) };
    }, depart || {});
    await declencher(page);
    await laisserFaire();
    const surEcran = page.texteRefus();
    resultats.push(
      verif(
        `le geste « ${geste} » refuse : le refus de ${cible} atteint l'écran`,
        page.refusVisible() && surEcran === attendu,
        "écran : « " + (surEcran || "(rien)") + " »",
      ),
    );
  }
  return resultats;
}

async function scenarioChargement() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions" && methode === "GET") return { statut: 401, corps: { erreur: "Jeton invalide." } };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  return [
    verif(
      "un jeton refusé au chargement se dit, au lieu d'une page vide",
      page.texteRefus() === "Jeton invalide." && page.refusVisible(),
      "écran : « " + page.texteRefus() + " »",
    ),
  ];
}

// --- phase 9 : une équipe au travail ---------------------------------------
//
// Ce qu'on regarde ici : la composition d'une équipe rappelée **avec l'état de
// chacun**. Le harnais n'invente aucune de ces trois sources — il les transmet
// comme le vrai serveur les enverrait :
//   * la **présence** vient du serveur (`presence_agents`), relue du coffre à
//     chaque appel, jamais recopiée dans la session ;
//   * l'**activité** vient des tours de la session, qui portent chacun son agent ;
//   * le **modèle** vient du fichier de l'équipe — celui que cet agent utilise.
//
// Cinq agents, cinq états différents : c'est le cœur du critère « chaque agent de
// l'équipe est visible avec son état ». Si l'écran les affiche tous pareil, il n'y
// a pas d'état, il y a une liste.

const EQUIPE_CINQ = [
  { agent: "contradicteur", fournisseur: "acp", modele: "claude", role: "relire" },
  { agent: "batisseur", fournisseur: "openai_compat", modele: "qwen3", role: "corriger" },
  { agent: "assistant", fournisseur: "openai", modele: "gpt-4o", role: "ranger" },
  { agent: "visionnaire", fournisseur: "openai_compat", modele: "gemma3", role: "garder le cap" },
  { agent: "disparu", fournisseur: "openai_compat", modele: "mistral", role: "vieux" },
];

const TOUS_PRESENTS = {
  contradicteur: "present",
  batisseur: "present",
  assistant: "present",
  visionnaire: "present",
  disparu: "present",
};

const TOURS_MELANGES = [
  { agent: "contradicteur", termine: false, reponse: "je relis…", raisonnement: "" },
  { agent: "batisseur", termine: true, reponse: "corrigé", raisonnement: "" },
  { agent: "assistant", termine: true, reponse: "", erreur: "le modèle n'a pas répondu" },
];

function sessionEquipe(presence, tours) {
  return {
    id: "s1",
    agent: "contradicteur",
    modele: "claude",
    chantier: "PROJETS/x/carnets/c.md",
    equipe: { nom: "Revue de code", agents: EQUIPE_CINQ },
    tours,
    presence_agents: presence,
  };
}

async function pageDEquipe(presence, tours) {
  return ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") {
      return { statut: 200, corps: sessionEquipe(presence, tours) };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
}

// Lit les lignes d'agents telles qu'elles sont **à l'écran**, sans supposer
// comment elles sont construites : une ligne = un agent, avec ce que l'écran
// affiche de son modèle et de son état.
function lignesDesAgents(page) {
  const html = page.htmlPanneau();
  const lignes = [];
  const motif = /<li class="agent-equipe ([^"]*)" data-agent="([^"]+)">([\s\S]*?)<\/li>/g;
  for (const m of html.matchAll(motif)) {
    const corps = m[3];
    const sur = (corps.match(/<div class="sur">([\s\S]*?)<\/div>/) || [null, ""])[1].trim();
    const etat = (corps.match(/<div class="etat-agent">([\s\S]*?)<\/div>/) || [null, ""])[1].trim();
    lignes.push({ classe: m[1].trim(), agent: m[2], sur, etat });
  }
  return lignes;
}

function etats(lignes) {
  return Object.fromEntries(lignes.map((l) => [l.agent, l.etat]));
}

async function scenarioEquipeChacunSonEtat() {
  const presence = { ...TOUS_PRESENTS, disparu: "manquant" };
  const page = await pageDEquipe(presence, TOURS_MELANGES);
  const lignes = lignesDesAgents(page);
  const dit = etats(lignes);
  const html = page.htmlPanneau();
  const modeleDe = (nom) => (lignes.find((l) => l.agent === nom) || {}).sur || "";
  const distincts = new Set(Object.values(dit));
  return [
    verif(
      "l'équipe affiche chaque agent, un par ligne",
      lignes.length === EQUIPE_CINQ.length,
      "lignes : " + lignes.map((l) => l.agent).join(", "),
    ),
    verif(
      "cinq agents, cinq états différents — pas cinq lignes qui se ressemblent",
      distincts.size === EQUIPE_CINQ.length,
      "états : " + JSON.stringify(dit),
    ),
    verif(
      "celui qui travaille est dit qui travaille",
      (dit["contradicteur"] || "").includes("travaille"),
      "contradicteur : « " + (dit["contradicteur"] || "(rien)") + " »",
    ),
    verif(
      "et il est dit sur **son** modèle (US-10)",
      (dit["contradicteur"] || "").includes("son modèle") && modeleDe("contradicteur").includes("claude"),
      "contradicteur : « " + (dit["contradicteur"] || "") + " » — « " + modeleDe("contradicteur") + " »",
    ),
    verif(
      "celui qui a fini est dit qui a fini",
      (dit["batisseur"] || "").includes("a fini"),
      "batisseur : « " + (dit["batisseur"] || "(rien)") + " »",
    ),
    verif(
      "celui qui a échoué est dit qui a échoué",
      (dit["assistant"] || "").includes("a échoué"),
      "assistant : « " + (dit["assistant"] || "(rien)") + " »",
    ),
    verif(
      "celui à qui rien n'a été confié est dit au repos",
      (dit["visionnaire"] || "").includes("au repos"),
      "visionnaire : « " + (dit["visionnaire"] || "(rien)") + " »",
    ),
    verif(
      "celui qui a disparu du coffre depuis le rappel est dit manquant",
      (dit["disparu"] || "").includes("manque au coffre"),
      "disparu : « " + (dit["disparu"] || "(rien)") + " »",
    ),
    verif(
      "et l'écran le **nomme** au lieu de laisser croire l'équipe entière (US-19)",
      html.includes("disparu") && /plus dans le coffre/.test(html),
      "alerte présente : " + /plus dans le coffre/.test(html),
    ),
    verif(
      "aucun des agents présents n'est dit manquant — pas de fausse alerte",
      ["contradicteur", "batisseur", "assistant", "visionnaire"].every(
        (nom) => !(dit[nom] || "").includes("manque"),
      ),
      JSON.stringify(dit),
    ),
    verif(
      "chacun est affiché avec **son** modèle, pas celui du premier",
      modeleDe("batisseur").includes("qwen3")
        && modeleDe("assistant").includes("gpt-4o")
        && modeleDe("visionnaire").includes("gemma3")
        && modeleDe("contradicteur").includes("claude"),
      [modeleDe("contradicteur"), modeleDe("batisseur"), modeleDe("assistant"), modeleDe("visionnaire")].join(" | "),
    ),
  ];
}

async function scenarioEquipeSansManquant() {
  const page = await pageDEquipe(TOUS_PRESENTS, TOURS_MELANGES);
  const html = page.htmlPanneau();
  const dit = etats(lignesDesAgents(page));
  return [
    verif(
      "équipe entière : l'écran n'annonce personne manquant",
      !/plus dans le coffre/.test(html) && !html.includes("manque au coffre"),
      "alerte : " + /plus dans le coffre/.test(html),
    ),
    verif(
      "et le travail de chacun se voit quand même",
      (dit["contradicteur"] || "").includes("travaille") && (dit["batisseur"] || "").includes("a fini"),
      JSON.stringify(dit),
    ),
  ];
}

async function scenarioEquipeEtatSuitLeTravail() {
  let tours = [];
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") {
      return { statut: 200, corps: sessionEquipe(TOUS_PRESENTS, tours) };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const avant = etats(lignesDesAgents(page))["contradicteur"] || "";
  // Le serveur a bougé : un tour part pour cet agent. La page **relit** (c'est ce
  // que fait chaque évènement du flux) — un état figé au chargement serait un
  // mensonge dès le premier tour.
  tours = [{ agent: "contradicteur", termine: false, reponse: "je relis…", raisonnement: "" }];
  // US-85 : la conversation se rouvre au panneau Conversations.
  await page.evenement("panneau-gauche", "click", { target: { closest: (q) => (q === "button" ? { dataset: { ouvrirSession: "s1" } } : null) } });
  const apres = etats(lignesDesAgents(page))["contradicteur"] || "";
  return [
    verif("un agent sans tour est dit au repos", avant.includes("au repos"), "avant : « " + avant + " »"),
    verif(
      "dès qu'un tour lui est attribué, il est dit qui travaille",
      apres.includes("travaille"),
      "après : « " + apres + " »",
    ),
  ];
}

// La relecture de la PR #34 a relevé ici un défaut **bloquant**. Le nom d'un agent
// part dans un **attribut** (`data-agent`), et un attribut ne s'échappe pas comme du
// texte : un guillemet mal échappé referme l'attribut, et la suite du nom devient du
// balisage. Or ce nom vient d'un fichier du coffre, que cette page ne tient pas — un
// `onmouseover=` posé là s'exécuterait dans la page, qui porte son jeton d'API en
// clair. Ce scénario rappelle une équipe avec **ce** nom-là, et regarde le document.
const NOM_QUI_SORT = 'x" onmouseover="alert(1)';
const NOM_QUI_SORT_ECHAPPE = "x&quot; onmouseover=&quot;alert(1)";

async function scenarioEquipeNomHorsAttribut() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") {
      return {
        statut: 200,
        corps: {
          id: "s1",
          agent: NOM_QUI_SORT,
          modele: "qwen3",
          chantier: "PROJETS/x/carnets/c.md",
          equipe: { nom: "Piège", agents: [{ agent: NOM_QUI_SORT, fournisseur: "openai_compat", modele: "qwen3", role: "piégé" }] },
          tours: [],
          presence_agents: { [NOM_QUI_SORT]: "present" },
        },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const html = page.htmlPanneau();
  const attributLu = (html.match(/data-agent="([^"]*)"/) || [null, "(aucun data-agent)"])[1];
  const ligne = (html.match(/<div class="agent">([\s\S]*?)<\/div>/) || [null, "(aucune ligne d'agent)"])[1];
  return [
    verif(
      "un nom d'agent ne referme pas l'attribut qui le porte",
      attributLu === NOM_QUI_SORT_ECHAPPE,
      "data-agent lu : « " + attributLu + " »",
    ),
    verif(
      "la suite du nom n'est donc pas devenue du balisage",
      !html.includes('data-agent="' + NOM_QUI_SORT + '"'),
      "balisage injecté : " + html.includes('data-agent="' + NOM_QUI_SORT + '"'),
    ),
    verif(
      "et le nom reste lisible à l'écran — on ne cache pas le problème en l'effaçant",
      html.includes("1. " + NOM_QUI_SORT),
      "ligne affichée : « " + ligne + " »",
    ),
  ];
}

// --- La coupure du flux (chantier 2026-11-03) -------------------------------
//
// Un flux SSE ne rejoue pas ce qu'il a manqué. Trois scénarios éprouvent les trois
// rattrapages : la réouverture du flux par le navigateur, le retour de visibilité,
// et le filet périodique pendant un tour en cours.

const REPONSE_DU_TROU = "la réponse arrivée pendant le trou";

// L'état de `s1` pendant (puis après) un tour : le harnais n'envoie **aucun**
// événement de flux, c'est la coupure qu'on veut représenter.
function sessionSansFlux(termine) {
  return {
    id: "s1",
    agent: "assistant",
    modele: "llama3",
    tours: termine ? [{ role: "assistant", reponse: REPONSE_DU_TROU, termine: true }] : [{ role: "user", question: "corrige le bug", termine: false }],
    presence_agents: { assistant: "present" },
    usage_contexte: { caracteres: 4800, tours: termine ? 1 : 1 },
  };
}

function planSansFlux(drapeaux) {
  return (methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") return { statut: 200, corps: sessionSansFlux(drapeaux.termine) };
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
}

async function scenarioFluxCoupe() {
  const drapeaux = { termine: false };
  const page = await ouvrirEtLaisserFaire(planSansFlux(drapeaux), { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  resultats.push(
    verif(
      "le tour est en cours et rien n'est encore affiché",
      !page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 120),
    ),
  );
  // Le réseau lâche pendant le tour, le tour se termine côté serveur, puis le
  // navigateur rouvre seul le flux : `open` est rejoué sur la même source.
  page.casserLeFlux();
  drapeaux.termine = true;
  page.rouvrirLeFlux();
  await laisserFaire();
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "à la réouverture du flux, la conversation se relit et la réponse apparaît",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 200),
    ),
  );
  return resultats;
}

async function scenarioRetourSurLOnglet() {
  const drapeaux = { termine: false };
  const page = await ouvrirEtLaisserFaire(planSansFlux(drapeaux), { stockage: { "obsia.session": "s1" } });
  // L'onglet passe en arrière-plan : plus personne ne regarde, et le flux peut se
  // couper sans que la réouverture soit rattrapée.
  page.changerVisibilite(true);
  drapeaux.termine = true;
  page.changerVisibilite(false);
  await laisserFaire();
  await laisserFaire();
  await laisserFaire();
  return [
    verif(
      "au retour sur l'onglet, la conversation ouverte se relit",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 200),
    ),
  ];
}

async function scenarioFiletPendantUnTour() {
  const drapeaux = { termine: false, lectures: 0 };
  const plan = planSansFlux(drapeaux);
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") drapeaux.lectures += 1;
    return plan(methode, chemin);
  }, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  resultats.push(
    verif(
      "un tour en cours arme le filet",
      page.minuteriesActives().includes(15000),
      "minuteries actives : " + JSON.stringify(page.minuteriesActives()),
    ),
  );
  const avant = drapeaux.lectures;
  page.avancerMinuteurs(15000);
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "le filet relit la conversation pendant le tour",
      drapeaux.lectures > avant,
      `${avant} lectures avant, ${drapeaux.lectures} après`,
    ),
  );
  // Le tour se termine : la relecture suivante le voit et range le filet.
  drapeaux.termine = true;
  page.avancerMinuteurs(15000);
  await laisserFaire();
  await laisserFaire();
  const apresLeTour = drapeaux.lectures;
  page.avancerMinuteurs(15000);
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "le tour fini range le filet",
      !page.minuteriesActives().includes(15000),
      "minuteries actives : " + JSON.stringify(page.minuteriesActives()),
    ),
  );
  resultats.push(
    verif(
      "et plus rien ne se relit ensuite",
      drapeaux.lectures === apresLeTour,
      `${apresLeTour} lectures, puis ${drapeaux.lectures}`,
    ),
  );
  return resultats;
}

// 2026-11-18 (retour de Kev) — **un message envoyé s'affiche même si le flux est
// muet**. Le flux ne rend rien : seul l'envoi peut faire relire la conversation,
// et le tour en cours qu'il fait voir doit armer le filet.
async function scenarioEnvoiSansFlux() {
  const drapeaux = { envoye: false, lectures: 0 };
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1/tours" && methode === "POST") { drapeaux.envoye = true; return { statut: 200, corps: {} }; }
    if (chemin === "/sessions/s1" && methode === "GET") {
      drapeaux.lectures += 1;
      if (drapeaux.envoye) return { statut: 200, corps: sessionSansFlux(false) };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  }, { stockage: { "obsia.session": "s1" } });
  const avant = drapeaux.lectures;
  page.el("instruction").value = "corrige le bug";
  await page.cliquer("bouton-lancer");
  await laisserFaire();
  await laisserFaire();
  return [
    verif("l'envoi relit la conversation sans attendre le flux", drapeaux.lectures > avant,
      `${avant} lectures avant, ${drapeaux.lectures} après`),
    verif("le tour en cours ainsi vu arme le filet", page.minuteriesActives().includes(15000),
      "minuteries actives : " + JSON.stringify(page.minuteriesActives())),
  ];
}

// 2026-11-18 — **un flux mort sans se fermer est rouvert**. Le battement du
// serveur remet la veille à zéro ; sans lui, au troisième passage de 20 s, la
// page rouvre le flux et relit la conversation.
async function scenarioFluxMuet() {
  const drapeaux = { lectures: 0 };
  const page = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (chemin === "/sessions/s1" && methode === "GET") drapeaux.lectures += 1;
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  }, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  const sources0 = page.nombreDeSources();
  page.avancerMinuteurs(20000);
  page.avancerMinuteurs(20000);
  page.battementDuFlux();
  page.avancerMinuteurs(20000);
  page.avancerMinuteurs(20000);
  await laisserFaire();
  resultats.push(verif("un battement remet la veille à zéro : rien n'est rouvert", page.nombreDeSources() === sources0,
    `${sources0} source(s) avant, ${page.nombreDeSources()} après`));
  const lectures = drapeaux.lectures;
  page.avancerMinuteurs(20000);
  await laisserFaire();
  await laisserFaire();
  resultats.push(verif("sans nouvelle au troisième passage, le flux est rouvert", page.nombreDeSources() === sources0 + 1,
    `${sources0} source(s) avant, ${page.nombreDeSources()} après`));
  resultats.push(verif("et la conversation est relue", drapeaux.lectures > lectures,
    `${lectures} lectures avant, ${drapeaux.lectures} après`));
  return resultats;
}

// 2026-11-19 — **le flux du terminal mort sans se fermer est rouvert**, comme
// celui du fil : un battement remet la veille à zéro ; sans lui, au troisième
// passage de 20 s, une nouvelle source part, depuis le début du tampon.
async function scenarioTerminalMuet() {
  const page = await ouvrirEtLaisserFaire((methode, chemin) => ({ statut: 200, corps: donneesPlausibles(methode, chemin) }),
    { stockage: { "obsia.session": "s1" } });
  await page.cliquer("bouton-terminal");
  await laisserFaire();
  const avant = page.sourcesTerminal().length;
  const derniere = () => page.sourcesTerminal()[page.sourcesTerminal().length - 1];
  page.avancerMinuteurs(20000);
  page.avancerMinuteurs(20000);
  const s = derniere();
  if (s && s.ecoutes && s.ecoutes.ping) s.ecoutes.ping({ type: "ping", data: "{}" });
  page.avancerMinuteurs(20000);
  page.avancerMinuteurs(20000);
  await laisserFaire();
  const apresBattement = page.sourcesTerminal().length;
  page.avancerMinuteurs(20000);
  await laisserFaire();
  const rouverte = derniere();
  return [
    verif("le terminal ouvert a son flux", avant === 1, `${avant} source(s) du terminal`),
    verif("un battement remet la veille à zéro : rien n'est rouvert", apresBattement === avant, `${avant} puis ${apresBattement}`),
    verif("sans nouvelle au troisième passage, le flux du terminal est rouvert depuis le début",
      page.sourcesTerminal().length === avant + 1 && String(rouverte && rouverte.url).includes("depuis=0"),
      `${page.sourcesTerminal().length} source(s), dernière : ${rouverte && rouverte.url}`),
  ];
}

// 2026-11-19 (retour de Kev) — **après un redémarrage, rien ne se perd en
// silence** : le dernier tour coupé offre « Reprendre », qui relance la même
// demande en disant ce qui s'est passé ; et une réponse signée d'une autre
// version que celle de la page fait paraître le bandeau « Recharger ».
async function scenarioRedemarrage() {
  const etat = { version: "v1", envoye: null };
  const session = {
    ...donneesPlausibles("GET", "/sessions/s1"),
    tours: [{ id: "t1", instruction: "lis les tests de qwen", termine: true, interrompu: true,
      erreur: "Interrompu par un redémarrage de l'interface : ce qui était en attente (une permission comprise) est abandonné, pas rejoué." }],
  };
  const page = await ouvrirEtLaisserFaire((methode, chemin, options) => {
    const entetes = { "X-Obsia-Version": etat.version };
    if (chemin === "/sessions/s1" && methode === "GET") return { statut: 200, corps: session, entetes };
    if (chemin === "/sessions/s1/tours" && methode === "POST") return { statut: 200, corps: {}, entetes };
    return { statut: 200, corps: donneesPlausibles(methode, chemin), entetes };
  }, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  resultats.push(verif("le dernier tour coupé offre « Reprendre »", page.htmlPanneau().includes("data-reprendre-tour"),
    "panneau : " + page.htmlPanneau().slice(-300)));
  await page.evenement("tache", "click", { target: { closest: (sel) =>
    sel === "[data-reprendre-tour]" ? { dataset: { reprendreTour: "0" }, disabled: false } : null } });
  await laisserFaire();
  const envoi = [...page.appels].reverse().find((a) => a.methode === "POST" && String(a.chemin).endsWith("/tours"));
  const instruction = envoi ? JSON.parse(envoi.corps).instruction : "";
  resultats.push(verif("« Reprendre » relance la même demande, en disant le redémarrage",
    instruction.includes("lis les tests de qwen") && instruction.includes("redémarré"), JSON.stringify(instruction).slice(0, 200)));
  resultats.push(verif("pas de bandeau tant que la version ne change pas", !page.el("bandeau-version"), ""));
  etat.version = "v2";
  page.avancerMinuteurs(60000);
  await laisserFaire();
  await laisserFaire();
  resultats.push(verif("une réponse d'une autre version fait paraître « Recharger la page »",
    !!page.el("bandeau-version") && !!page.el("recharger-la-page"), ""));
  return resultats;
}

// PR #128, relecture du Contradicteur — **une relecture plus ancienne ne doit pas
// écraser une plus récente**. Deux relectures de la même conversation se
// chevauchent (le filet, un `open`, un message du flux) : rien ne garantit que le
// réseau les rende dans l'ordre du départ. Si la vieille réponse s'applique, elle
// réaffiche « en cours » et réarme le filet — le symptôme d'origine, réintroduit
// par la course. C'est un test d'ordre, pas de vitesse.
async function scenarioRelecturesDansLeDesordre() {
  const resultats = [];
  const drapeaux = { termine: false };
  const tenue = { retarder: false };
  const base = planSansFlux(drapeaux);
  const plan = (methode, chemin) => {
    const reponse = base(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1" && tenue.retarder) {
      tenue.retarder = false;
      // Partie maintenant, cette relecture lit « tour en cours » : elle reviendra
      // plus tard, quand la page saura déjà que le tour est fini.
      return { ...reponse, differe: true };
    }
    return reponse;
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  resultats.push(
    verif(
      "un tour en cours arme le filet",
      page.minuteriesActives().includes(15000),
      "filets : " + JSON.stringify(page.minuteriesActives()),
    ),
  );

  // 1) Le filet relit la conversation ; sa réponse est retenue en route.
  tenue.retarder = true;
  page.avancerMinuteurs(15000);
  await laisserFaire();
  resultats.push(
    verif(
      "la relecture du filet est retenue en route",
      page.reponsesEnAttente().length === 1,
      "en vol : " + JSON.stringify(page.reponsesEnAttente()),
    ),
  );

  // 2) Le tour finit côté serveur : une relecture plus récente part, revient tout
  //    de suite et affiche la réponse. Le filet se range. Depuis le 2026-12-16, une
  //    seule relecture part à la fois : la plus récente ne double la vieille que si
  //    celle-ci est restée bloquée assez longtemps — l'horloge le simule. Ce
  //    scénario n'éprouve donc plus que cette voie de secours, seul chevauchement
  //    possible : sur le chemin normal, la relecture suivante part après le retour
  //    de la précédente, et l'ordre tient par construction.
  page.avancerHorloge(RELECTURE_BLOQUEE_MS + 1);
  drapeaux.termine = true;
  page.evenementDuFlux({ type: "tour_termine" });
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "la relecture la plus récente affiche la fin du tour",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 160),
    ),
  );

  // 3) La vieille réponse arrive enfin — après celle qui sait la fin.
  page.libererReponse(0);
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "elle n'écrase pas l'état le plus récent",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 160),
    ),
  );
  resultats.push(
    verif(
      "et elle ne réarme pas le filet",
      !page.minuteriesActives().includes(15000),
      "filets : " + JSON.stringify(page.minuteriesActives()),
    ),
  );
  return resultats;
}

// --- Une rafale d'événements, une relecture (2026-12-16) ----------------------
//
// Constat du 2026-12-16 : 249 `GET /sessions/<id>` en cinq minutes pour une seule
// conversation (530 Ko chacun), jusqu'à figer le navigateur du téléphone. Chaque
// événement du flux qui n'est pas un morceau de texte relisait **toute** la
// conversation, et `rafraichirSeq` n'écartait que la réponse, pas la requête. Ce
// scénario éprouve le regroupement : une relecture en vol au plus, et une seule
// qui la suit pour tous les événements arrivés entre-temps ; une relecture bloquée
// au-delà de `RELECTURE_BLOQUEE_MS` n'empêche pas la suivante de partir.
const RELECTURE_BLOQUEE_MS = 30000;
async function scenarioRafaleDEvenements() {
  const resultats = [];
  const drapeaux = { termine: false, lectures: 0, lecturesS2: 0 };
  const tenue = { retenir: false };
  const base = planSansFlux(drapeaux);
  const plan = (methode, chemin) => {
    const reponse = base(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      drapeaux.lectures += 1;
      if (tenue.retenir) return { ...reponse, differe: true };
    }
    if (methode === "GET" && chemin === "/sessions/s2") {
      drapeaux.lecturesS2 += 1;
      return { statut: 200, corps: { ...sessionSansFlux(true), id: "s2" } };
    }
    return reponse;
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  const avant = drapeaux.lectures;

  // 1) Cinquante événements d'outil pendant qu'une relecture est en route.
  tenue.retenir = true;
  for (let i = 0; i < 50; i++) page.evenementDuFlux({ type: "outil", numero: i });
  await laisserFaire();
  resultats.push(
    verif(
      "pendant la rafale, une seule relecture part",
      drapeaux.lectures - avant === 1,
      `${drapeaux.lectures - avant} relecture(s) parties pour 50 événements`,
    ),
  );

  // 2) La relecture en route revient : une seule autre la suit, pour les 49
  //    événements restés en attente, et c'est elle qui dit l'état d'après.
  tenue.retenir = false;
  drapeaux.termine = true;
  page.libererReponse(0);
  for (let i = 0; i < 4; i++) await laisserFaire();
  resultats.push(
    verif(
      "une seule relecture suit la rafale",
      drapeaux.lectures - avant === 2,
      `${drapeaux.lectures - avant} relecture(s) au total`,
    ),
  );
  resultats.push(
    verif(
      "la relecture qui suit affiche l'état d'après la rafale",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 160),
    ),
  );
  resultats.push(
    verif(
      "et le filet du tour est rangé",
      !page.minuteriesActives().includes(15000),
      "filets : " + JSON.stringify(page.minuteriesActives()),
    ),
  );

  // 3) Une relecture qui ne revient jamais (connexion morte sans se fermer) : passé
  //    le délai, la suivante part quand même au lieu d'attendre sans fin.
  tenue.retenir = true;
  page.evenementDuFlux({ type: "outil" });
  await laisserFaire();
  const bloquee = drapeaux.lectures;
  page.evenementDuFlux({ type: "outil" });
  await laisserFaire();
  resultats.push(
    verif(
      "avant le délai, la relecture bloquée retient la suivante",
      drapeaux.lectures === bloquee,
      `${drapeaux.lectures - bloquee} relecture(s) de plus`,
    ),
  );
  page.avancerHorloge(RELECTURE_BLOQUEE_MS + 1);
  page.evenementDuFlux({ type: "outil" });
  await laisserFaire();
  resultats.push(
    verif(
      "passé le délai, une relecture bloquée n'empêche plus la suivante",
      drapeaux.lectures === bloquee + 1,
      `${drapeaux.lectures - bloquee} relecture(s) de plus`,
    ),
  );

  // 4) On change de conversation pendant que celle qu'on quitte attend encore sa
  //    relecture : l'ouverture de l'autre n'attend pas.
  page.evenementDuFlux({ type: "outil" });
  await laisserFaire();
  await page.evenement("panneau-gauche", "click", { target: { closest: (q) => (q === "button" ? { dataset: { ouvrirSession: "s2" } } : null) } });
  for (let i = 0; i < 3; i++) await laisserFaire();
  resultats.push(
    verif(
      "la relecture de la conversation quittée ne retarde pas celle qu'on ouvre",
      drapeaux.lecturesS2 >= 1,
      `${drapeaux.lecturesS2} relecture(s) de s2`,
    ),
  );
  return resultats;
}

// La relecture adverse de la PR #336 : une demande mise en attente derrière une
// relecture bloquée doit se résoudre par la relecture de secours partie après le
// délai — sinon l'appelant qui l'attend (envoi d'un tour, remise à zéro) reste
// suspendu tant que la vieille ne revient pas, et rien n'expire côté `fetch`. Et
// quand la vieille revient enfin, elle ne relance rien : la demande est servie.
async function scenarioSuivanteDUneRelectureBloquee() {
  const resultats = [];
  const drapeaux = { termine: false, lectures: 0 };
  const tenue = { retenir: false };
  const base = planSansFlux(drapeaux);
  const plan = (methode, chemin) => {
    const reponse = base(methode, chemin);
    if (methode === "GET" && chemin === "/sessions/s1") {
      drapeaux.lectures += 1;
      if (tenue.retenir) return { ...reponse, differe: true };
    }
    return reponse;
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  const resolues = [];
  tenue.retenir = true;
  page.rafraichirCommeUnAppelant();  // part, et ne revient pas
  await laisserFaire();
  page.rafraichirCommeUnAppelant().then(() => resolues.push("en attente"));
  await laisserFaire();
  page.avancerHorloge(RELECTURE_BLOQUEE_MS + 1);
  tenue.retenir = false;
  drapeaux.termine = true;
  page.rafraichirCommeUnAppelant().then(() => resolues.push("secours"));
  for (let i = 0; i < 4; i++) await laisserFaire();
  page.rafraichirCommeUnAppelant().then(() => resolues.push("après"));
  for (let i = 0; i < 4; i++) await laisserFaire();
  resultats.push(
    verif(
      "la demande en attente derrière la relecture bloquée se résout",
      resolues.includes("en attente"),
      "résolues : " + JSON.stringify(resolues),
    ),
  );
  resultats.push(
    verif(
      "une demande faite après la relecture de secours se résout aussi",
      resolues.includes("après"),
      "résolues : " + JSON.stringify(resolues),
    ),
  );
  const avantRetour = drapeaux.lectures;
  page.libererReponse(0);
  for (let i = 0; i < 4; i++) await laisserFaire();
  resultats.push(
    verif(
      "la relecture bloquée qui revient enfin ne relance rien",
      drapeaux.lectures === avantRetour,
      `${drapeaux.lectures - avantRetour} relecture(s) de plus à son retour`,
    ),
  );
  resultats.push(
    verif(
      "et elle n'écrase pas l'état plus récent",
      page.htmlPanneau().includes(REPONSE_DU_TROU),
      "panneau : " + page.htmlPanneau().slice(0, 160),
    ),
  );
  return resultats;
}

// La CI de la PR #336 (`test_disposition_par_chantier_page.py`, 11) : un refus
// annoncé par une relecture doit survivre à la relecture regroupée qui la suit.
// Avant le regroupement, les deux se chevauchaient : la seconde, intérieure à
// l'enchaînement (`tenter`), ne levait pas le refus. Partie après coup comme une
// action à part, elle le levait aussitôt — le refus disparaissait sans être lu.
const REFUS_DE_RELECTURE = "La conversation n'a pas pu être relue.";
async function scenarioRefusDUneRelectureRegroupee() {
  const drapeaux = { termine: false };
  const tenue = { refuser: false };
  const base = planSansFlux(drapeaux);
  const plan = (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1" && tenue.refuser) {
      tenue.refuser = false;
      return { statut: 400, corps: { erreur: REFUS_DE_RELECTURE }, differe: true };
    }
    return base(methode, chemin);
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  tenue.refuser = true;
  page.evenementDuFlux({ type: "outil" });  // part, et sera refusée
  await laisserFaire();
  page.evenementDuFlux({ type: "outil" });  // attend la première
  await laisserFaire();
  page.libererReponse(0);
  for (let i = 0; i < 6; i++) await laisserFaire();
  return [
    verif(
      "le refus d'une relecture survit à la relecture regroupée qui la suit",
      page.refusVisible() && page.texteRefus().includes(REFUS_DE_RELECTURE),
      "refus : " + JSON.stringify(page.texteRefus()),
    ),
  ];
}

// --- Le direct sans relecture (tranche 1 du 2026-11-12) -----------------------
//
// Le flux pousse déjà chaque fragment de réponse (`{"type":"reponse","morceau":…}`)
// et de raisonnement. Relire toute la conversation à chaque fragment, c'est un
// GET complet et un redessin de tous les tours **par fragment** : ce scénario
// éprouve le contrat du direct — le fragment s'ajoute au tour en cours en page,
// et la relecture complète reste réservée à l'ouverture, à la coupure, à la fin
// du tour et au repli quand le fragment ne trouve pas son tour.
async function scenarioMorceauxSansRelecture() {
  const MORCEAUX_REPONSE = ["Voici ", "la réponse ", "synthétique."];
  const MORCEAU_RAISONNEMENT = "(je réfléchis)";
  const drapeaux = { termine: false, reponse: "", raisonnement: "", lectures: 0, octets: 0 };
  const plan = (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      drapeaux.lectures += 1;
      const corps = {
        ...donneesPlausibles(methode, chemin),
        tours: [
          {
            role: "user",
            question: "corrige le bug",
            termine: drapeaux.termine,
            // Comme le vrai serveur : le fragment s'accumule sur le tour au fil
            // du direct (`session.py` ajoute le morceau avant de le publier).
            reponse: drapeaux.reponse,
            raisonnement: drapeaux.raisonnement,
          },
        ],
      };
      drapeaux.octets += JSON.stringify(corps).length;
      return { statut: 200, corps };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  const lecturesOuverture = drapeaux.lectures;
  const octetsOuverture = drapeaux.octets;
  for (const morceau of MORCEAUX_REPONSE) {
    drapeaux.reponse += morceau;
    page.evenementDuFlux({ type: "reponse", morceau });
    await laisserFaire();
  }
  drapeaux.raisonnement += MORCEAU_RAISONNEMENT;
  page.evenementDuFlux({ type: "raisonnement", morceau: MORCEAU_RAISONNEMENT });
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "la réponse s'affiche morceau après morceau",
      page.htmlPanneau().includes(MORCEAUX_REPONSE.join("")),
      "panneau : " + page.htmlPanneau().slice(0, 200),
    ),
    verif(
      "les morceaux du direct s'affichent sans une seule relecture",
      drapeaux.lectures === lecturesOuverture,
      `${drapeaux.lectures} lectures, ${lecturesOuverture} à l'ouverture`,
    ),
    verif(
      "les morceaux n'échangent aucun octet de relecture",
      drapeaux.octets === octetsOuverture,
      `${drapeaux.octets} octets, ${octetsOuverture} à l'ouverture`,
    ),
  );
  // La fin du tour est le moment de la relecture complète : la présence des
  // agents, le niveau et l'usage sont relus, le filet se range.
  drapeaux.termine = true;
  page.evenementDuFlux({ type: "tour_termine" });
  await laisserFaire();
  await laisserFaire();
  const lecturesFin = drapeaux.lectures;
  resultats.push(
    verif(
      "la fin du tour relit la conversation",
      lecturesFin > lecturesOuverture,
      `${lecturesOuverture} lectures au direct, ${lecturesFin} après la fin du tour`,
    ),
    verif(
      "le filet se range à la fin du tour",
      !page.minuteriesActives().includes(15000),
      "filets : " + JSON.stringify(page.minuteriesActives()),
    ),
  );
  // Le repli : un fragment qui arrive sans tour en cours (tour déjà terminé,
  // conversation changée, page ouverte mais jamais relue) ne doit pas se
  // perdre — il retombe sur la relecture complète.
  page.evenementDuFlux({ type: "reponse", morceau: "orphelin" });
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "un morceau sans tour en cours replie sur la relecture",
      drapeaux.lectures > lecturesFin,
      `${lecturesFin} lectures après la fin, ${drapeaux.lectures} après le fragment orphelin`,
    ),
  );
  return resultats;
}

// La course du filet sur un morceau (suite de la tranche 1, relecture adverse,
// axe 1) : un `GET /sessions/<id>` parti **avant** un morceau et revenu
// **après** porte un état plus ancien que l'écran. Appliquer le morceau rend
// caduque toute relecture en vol — c'est la même garde que `rafraichirSeq`
// (PR #128) : sinon, le fragment déjà lu disparaît un instant, jusqu'à la
// relecture de la fin du tour.
async function scenarioCourseDuFiletSurUnMorceau() {
  const MORCEAU_DIRECT = "le fragment du direct";
  const drapeaux = { termine: false, lectures: 0, retarder: false };
  const plan = (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      drapeaux.lectures += 1;
      // L'état que le filet relit : un tour en cours, **sans** le fragment —
      // c'est un état plus ancien que celui que le direct va afficher.
      const corps = {
        ...donneesPlausibles(methode, chemin),
        tours: [{ role: "user", question: "corrige le bug", termine: false, reponse: "", raisonnement: "" }],
      };
      if (drapeaux.retarder) {
        drapeaux.retarder = false;
        return { statut: 200, corps, differe: true };
      }
      return { statut: 200, corps };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  const lecturesOuverture = drapeaux.lectures;
  // 1) Le filet relit la conversation ; sa réponse est retenue en route.
  drapeaux.retarder = true;
  page.avancerMinuteurs(15000);
  await laisserFaire();
  resultats.push(
    verif(
      "la relecture du filet est retenue en route",
      page.reponsesEnAttente().length === 1,
      "en vol : " + JSON.stringify(page.reponsesEnAttente()),
    ),
  );
  const lecturesApresLeFilet = drapeaux.lectures;
  // 2) Pendant qu'elle dort, le direct ajoute son fragment — sans relecture.
  page.evenementDuFlux({ type: "reponse", morceau: MORCEAU_DIRECT });
  await laisserFaire();
  resultats.push(
    verif(
      "le fragment du direct s'affiche pendant qu'elle dort",
      page.htmlPanneau().includes(MORCEAU_DIRECT) && drapeaux.lectures === lecturesApresLeFilet,
      `${drapeaux.lectures} lectures, panneau : ` + page.htmlPanneau().slice(0, 160),
    ),
  );
  // 3) La relecture lente revient enfin — après le fragment. Elle porte un
  //    état plus ancien : l'appliquer ferait disparaître le texte déjà lu.
  page.libererReponse(0);
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "la relecture lente, revenue après le fragment, ne l'écrase plus",
      page.htmlPanneau().includes(MORCEAU_DIRECT),
      "panneau : " + page.htmlPanneau().slice(0, 200),
    ),
  );
  return resultats;
}

// --- La course des deux GET /disposition (tranche 1bis du 2026-11-12) --------
//
// Au démarrage, la page lance DEUX chargements : le défaut global et, quand une
// conversation s'ouvre, sa copie propre. Rien ne rendait caduque le premier
// quand le second était parti : la réponse revenue en retard écrasait la
// disposition la plus récente déjà appliquée. Ce scénario produit la divergence
// DÉTERMINISTEMENT — la réponse globale est retenue en vol, la copie propre
// rendue aussitôt, puis la réponse globale libérée après — et l'état lu par la
// sonde `dansPage` : le faux DOM ne sait pas marquer `aria-pressed`
// (`querySelectorAll` y rend toujours rien).
async function scenarioCourseDesDispositions() {
  const PRESET_COPIE = "trois-egales";
  const PRESET_GLOBAL = "quatre-egales";
  const GLOBAL = { preset: PRESET_GLOBAL, colonnes: [["conversations"], ["fil"], ["equipes"], ["mcp"]] };
  const plan = (methode, chemin) => {
    if (methode === "GET" && chemin === "/disposition") {
      const premier = !plan.vu;
      plan.vu = true;
      return { statut: 200, corps: GLOBAL, differe: premier };
    }
    if (methode === "GET" && chemin.startsWith("/disposition?cible=")) {
      return { statut: 200, corps: { preset: PRESET_COPIE, colonnes: [["conversations"], ["fil"], ["equipes"]], propre: true } };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  // Une conversation mémorisée s'ouvre au démarrage : ses deux chargements se
  // croisent, le global d'abord, la copie propre ensuite.
  const page = await ouvrirEtLaisserFaire(plan, { stockage: { "obsia.session": "s1" } });
  const resultats = [];
  const deLaPage = () => page.dansPage("dispositionCourante ? dispositionCourante.preset : null");
  resultats.push(
    verif(
      "la copie propre de la conversation s'affiche pendant que la réponse globale dort",
      deLaPage() === PRESET_COPIE,
      "preset affiché : " + JSON.stringify(deLaPage()),
    ),
  );
  // La réponse du démarrage revient enfin — après la copie propre. Elle porte
  // le défaut global : l'appliquer ferait dire à la page une autre disposition
  // que celle de la conversation ouverte.
  page.libererReponse(0);
  await laisserFaire();
  await laisserFaire();
  resultats.push(
    verif(
      "la réponse globale, revenue après, ne l'écrase plus",
      deLaPage() === PRESET_COPIE,
      "preset affiché : " + JSON.stringify(deLaPage()),
    ),
  );
  // Au démarrage d'une page dont la conversation s'ouvre aussitôt, le
  // chargement global du script est le seul qui parte : celui de la
  // conversation (sa copie propre) est un autre chargement, pas une relance
  // du global.
  const pageTresTot = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (methode === "GET" && chemin === "/disposition") return { statut: 200, corps: GLOBAL };
    if (methode === "GET" && chemin.startsWith("/disposition?cible=")) {
      return { statut: 200, corps: { preset: PRESET_COPIE, colonnes: [["conversations"], ["fil"], ["equipes"]], propre: true } };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  });
  const globaux = pageTresTot.appels.filter((a) => a.methode === "GET" && a.chemin === "/disposition").length;
  resultats.push(
    verif(
      "au démarrage, un seul chargement global même quand une conversation s'ouvre aussitôt",
      globaux === 1,
      "GET /disposition : " + globaux,
    ),
  );
  return resultats;
}

async function scenarioCourrierTraite() {  // T3b : un message reçu, lu dans un tour, et le geste « Traiter ».
  // La carte ne décide rien : elle nomme le message, dit où il ira, et poste le
  // tour et le nom sur sa propre route. Après le geste, la relecture du serveur
  // doit la faire dire « Traité » — sinon la personne croirait n'avoir rien fait
  // et cliquerait une seconde fois.
  const nom = "2026-11-12-05h51-assistant-controle.md";
  let traite = false;
  const plan = (methode, chemin) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [
            {
              ...TOUR_DU_FIL,
              num: 1,
              instruction: "Message reçu par le courrier d'OBSIA — une donnée\nsujet: contrôle",
              reveil: { courrier: [nom], traites: traite ? [nom] : [] },
            },
            { ...TOUR_DU_FIL, num: 2, instruction: "fais ceci", reveil: null },
          ],
        },
      };
    }
    if (methode === "POST" && chemin === "/sessions/s1/courrier-traite") {
      traite = true;
      return {
        statut: 200,
        corps: { courrier: { nom, statut: "traite", archive: "MEMOIRES/courrier/" + nom } },
      };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const resultats = [];
  const page = await ouvrirEtLaisserFaire(plan);
  const fil = page.htmlPanneau();
  resultats.push(
    verif(
      "la carte du message reçu nomme le message",
      fil.includes(nom),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "elle propose « Traiter », un seul bouton pour ce message",
      (fil.match(/data-courrier-traite=/g) || []).length === 1,
      "boutons : " + JSON.stringify((fil.match(/data-courrier-traite=/g) || []).length),
    ),
    verif(
      "elle dit où le message ira, sans faire semblant d'y être déjà",
      fil.includes("MEMOIRES/courrier") && !fil.includes(">Traité<"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
    verif(
      "et elle ne fait pas de panneau du courrier (Q4 tient)",
      !fil.includes("courrier-panneau"),
      "fil : « " + fil.slice(0, 240) + " »",
    ),
  );
  await page.evenement("tache", "click", {
    // Le bouton ne porte que ses deux attributs : dans la page, `closest` ne
    // rend que celui qu'on a cliqué, pas tous les autres gestes à la fois.
    target: {
      closest: (sel) =>
        sel === "[data-courrier-traite]"
          ? { dataset: { courrierTraite: nom, courrierTour: "t1" } }
          : null,
    },
  });
  const envois = page.appels.filter(
    (a) => a.methode === "POST" && String(a.chemin) === "/sessions/s1/courrier-traite",
  );
  const corps = envois.length ? JSON.parse(envois[envois.length - 1].corps) : {};
  resultats.push(
    verif(
      "le clic « Traiter » part sur sa propre route, et une fois",
      envois.length === 1,
      "envois : " + JSON.stringify(envois.map((a) => a.methode + " " + a.chemin)),
    ),
    verif(
      "et il ne porte que le tour et le nom — la page ne décide rien",
      corps.nom === nom && corps.tour === "t1" && Object.keys(corps).length === 2,
      "corps : " + JSON.stringify(corps),
    ),
  );
  await laisserFaire();
  const apres = page.htmlPanneau();
  resultats.push(
    verif(
      "après le geste, la carte dit « Traité » et ne repropose plus le bouton",
      apres.includes("Traité") && !apres.includes("data-courrier-traite="),
      "fil : « " + apres.slice(0, 240) + " »",
    ),
  );
  return resultats;
}

async function scenarioCarteReseau() {  // T3 de la carte réseau : la carte, ses deux gestes, son expiration.
  // Deux cartes sur le tour : l'une s'autorise (le serveur la rend « autorisée »),
  // l'autre est refusée d'un 409 « expirée » — la page doit relire quand même,
  // et la carte perdre ses boutons (relecture de #293).
  const etat = { c1: "en_attente", c2: "en_attente" };
  const carte = (id, destination) => ({
    id, destination, pont: "direct", outil: "les commandes de l'agent",
    pose: Date.now() / 1000, statut: etat[id],
  });
  const plan = (methode, chemin, corps) => {
    if (methode === "GET" && chemin === "/sessions/s1") {
      return {
        statut: 200,
        corps: {
          ...donneesPlausibles(methode, chemin),
          tours: [{ ...TOUR_DU_FIL, num: 1, id: "t1", instruction: "lis la page",
                    cartes_reseau: [carte("c1", "hf.co:443"), carte("c2", "exemple.org:443"),
                                    // T4 (D9) : la carte d'un sous-agent, déjà autorisée
                                    // (sans bouton : le compte des boutons reste à deux).
                                    { id: "c3", destination: "pypi.org:443", pont: "direct",
                                      outil: "les commandes de l'agent", pose: Date.now() / 1000,
                                      statut: "autorisee", identite: "sa-v1-a1b2c3",
                                      sous_agent: "relecteur" }] }],
        },
      };
    }
    if (methode === "POST" && chemin === "/sessions/s1/carte-reseau") {
      const demande = JSON.parse(corps || "{}");
      if (demande.carte === "c2") {
        etat.c2 = "expiree";
        return { statut: 409, corps: { erreur: "cette carte a expiré", code: "expiree" } };
      }
      etat.c1 = "autorisee";
      return { statut: 200, corps: { carte: carte("c1", "hf.co:443") } };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  const resultats = [];
  const page = await ouvrirEtLaisserFaire(plan);
  const fil = page.htmlPanneau();
  resultats.push(
    verif("la carte réseau nomme la destination, le pont et l'outil",
      fil.includes("Accès réseau demandé") && fil.includes("hf.co:443") && fil.includes("direct")
        && fil.includes("les commandes de l'agent"),
      "fil : « " + fil.slice(0, 300) + " »"),
    verif("la carte d'un sous-agent dit « le sous-agent <nom> demande hôte:port »",
      fil.includes("Le sous-agent relecteur demande pypi.org:443")
        && (fil.match(/Le sous-agent /g) || []).length === 1
        && (fil.match(/Accès réseau demandé/g) || []).length === 2,
      "fil : « " + fil.slice(0, 400) + " »"),
    verif("elle propose « Autoriser une fois » et « Refuser » pour chaque carte",
      (fil.match(/data-reseau-decision="autoriser"/g) || []).length === 2
        && (fil.match(/data-reseau-decision="refuser"/g) || []).length === 2,
      "fil : « " + fil.slice(0, 300) + " »"),
  );
  const cliquer = (id, decision) => page.evenement("tache", "click", {
    target: { closest: (sel) => (sel === "[data-reseau-decision]"
      ? { dataset: { reseauDecision: decision, reseauTour: "t1", reseauCarte: id } } : null) },
  });
  await cliquer("c1", "autoriser");
  await laisserFaire();
  const envois = page.appels.filter((a) => a.methode === "POST" && String(a.chemin) === "/sessions/s1/carte-reseau");
  const corps = envois.length ? JSON.parse(envois[0].corps) : {};
  const apres = page.htmlPanneau();
  resultats.push(
    verif("le clic part sur sa route, avec le tour, la carte et le mot seulement",
      envois.length === 1 && corps.tour === "t1" && corps.carte === "c1" && corps.decision === "autoriser"
        && Object.keys(corps).length === 3,
      "corps : " + JSON.stringify(corps)),
    verif("après l'accord, la carte dit « autorisée une fois » sans bouton",
      apres.includes("autorisée une fois") && (apres.match(/data-reseau-carte="c1"/g) || []).length === 0,
      "fil : « " + apres.slice(0, 400) + " »"),
  );
  await cliquer("c2", "refuser");
  await laisserFaire();
  const fin = page.htmlPanneau();
  resultats.push(
    verif("un 409 « expirée » relit quand même : la carte dit « expirée » sans bouton",
      fin.includes("— expirée") && (fin.match(/data-reseau-carte="c2"/g) || []).length === 0,
      "fil : « " + fin.slice(0, 400) + " »"),
  );
  return resultats;
}

// Cadrage du menu « Mise à jour », U1 : la section en lecture seule. Deux
// serveurs : un clone modifié, en retard et à redémarrer ; puis un refus nommé.
const ETAT_MISE_A_JOUR = {
  refus: null,
  clone: { chemin: "/srv/clones/obsia-ui", nom: "obsia-ui" },
  en_service: "1e6786a0b1c2d3e4f5a6b7c8d9e0f1a2b3c4d5e6",
  disque: "2f0000000000000000000000000000000000000",
  redemarrage_necessaire: true,
  modifiee: true,
  fusions: [
    { commit: "a".repeat(40), date: "2026-11-27T10:00:00+01:00", numero: 297, titre: "Le menu <Mise à jour>" },
    { commit: "b".repeat(40), date: "2026-11-26T10:00:00+01:00", numero: null, titre: "Merge branch 'essai'" },
  ],
  fusions_refus: null,
  disponibilite: { etat: "disponible", branche_suivie: "origin/main", commits: 3, dernier_controle: null },
  interrompue: false,
  budget_secondes: 10,
  redemarrage: { disponible: true, voie: "unite", unite: "obsia-ui.service", raisons: [], echec: null },
  demarre_a: 1000,
  deploiement: { disponible: true, raisons: [], unite: "obsia-ui-deploiement", mode: "auto",
    mode_modifiable: true, raisons_mode: [] },
};

// Un clic sur le bouton Redémarrer, tel que l'écouteur délégué du panneau le reçoit.
const CLIC_REDEMARRER = { target: { closest: (q) => (q === "[data-geste]"
  ? { disabled: false, dataset: { geste: "redemarrage" } } : null) } };

async function scenarioMiseAJour() {
  const servir = (etat) => (methode, chemin) => ({
    statut: 200,
    corps: chemin === "/mise-a-jour" ? etat : donneesPlausibles(methode, chemin),
  });
  const page = await ouvrirEtLaisserFaire(servir(ETAT_MISE_A_JOUR));
  const entree = page.gestes().includes("bouton-mise-a-jour:click");
  await page.cliquer("bouton-mise-a-jour");
  const html = String(page.el("mise-a-jour").innerHTML);
  const lit = page.appels.some((a) => a.methode === "GET" && a.chemin === "/mise-a-jour");

  const refus = await ouvrirEtLaisserFaire(servir({ refus: "pas-de-depot" }));
  await refus.cliquer("bouton-mise-a-jour");
  const htmlRefus = String(refus.el("mise-a-jour").innerHTML);
  const sansSuivi = await ouvrirEtLaisserFaire(servir({
    ...ETAT_MISE_A_JOUR, disponibilite: { etat: "refus", refus: "branche-suivie-introuvable" },
  }));
  await sansSuivi.cliquer("bouton-mise-a-jour");
  const htmlSansSuivi = String(sansSuivi.el("mise-a-jour").innerHTML);
  const illisible = await ouvrirEtLaisserFaire(servir({
    ...ETAT_MISE_A_JOUR, fusions: null, fusions_refus: "fusions-illisibles", interrompue: true, budget_secondes: 10,
    modifiee: null, en_service: null, redemarrage_necessaire: false,
  }));
  await illisible.cliquer("bouton-mise-a-jour");
  const htmlIllisible = String(illisible.el("mise-a-jour").innerHTML);

  return [
    verif("le menu Configuration porte l'entrée « Mise à jour »", entree, "gestes : " + page.gestes().join(", ")),
    verif("l'entrée lit l'état sur le serveur", lit, "aucun GET /mise-a-jour"),
    verif("le clone est nommé, avec son chemin", html.includes("obsia-ui") && html.includes("/srv/clones/obsia-ui"), html.slice(0, 200)),
    verif("le commit en service est montré", html.includes("1e6786a0b1c2"), html.slice(0, 300)),
    verif("« version locale modifiée » est dit", html.includes("Version locale modifiée"), html.slice(0, 400)),
    verif("« redémarrage nécessaire » est dit", html.includes("Redémarrage nécessaire"), html.slice(0, 400)),
    verif("la disponibilité dit le nombre de commits et un contrôle jamais fait",
      html.includes("3 commits") && html.includes("dernier contrôle : jamais"), html),
    verif("une fusion de PR montre son numéro et son titre, échappé",
      html.includes("#297 Le menu &lt;Mise à jour&gt;"), html),
    verif("une fusion sans numéro montre son sujet tel quel", html.includes("Merge branch 'essai'"), html),
    // U1 n'offrait aucun geste ; depuis U2, Redémarrer est le seul.
    // U1 n'offrait aucun geste ; U2 a ajouté Redémarrer, U3 le mode et « Mettre à jour ».
    verif("la section n'offre que ses gestes : le mode, Mettre à jour, Redémarrer",
      (html.match(/<button/g) || []).length === 4 && html.includes('id="bouton-redemarrer"')
      && html.includes('id="bouton-mettre-a-jour"') && html.includes('id="bouton-mode-manuel"'), html.slice(-600)),
    verif("un refus nommé se dit en clair", htmlRefus.includes("ne tourne pas depuis un clone Git"), htmlRefus),
    verif("une branche sans suivi se dit, le reste reste lisible",
      htmlSansSuivi.includes("ne suit aucune branche distante") && htmlSansSuivi.includes("#297"), htmlSansSuivi),
    verif("des fusions illisibles se disent, jamais « 0 dernières fusions »",
      htmlIllisible.includes("n'ont pas pu se lire") && !htmlIllisible.includes("0 dernières"), htmlIllisible),
    verif("une lecture interrompue dit sa limite", htmlIllisible.includes("interrompue au bout de 10 s"), htmlIllisible),
    verif("un arbre et un commit non lus se disent « non lus », jamais « modifiée » ni « redémarrage »",
      htmlIllisible.includes("État de l'arbre non lu") && htmlIllisible.includes("Commit en service : <span class=\"path\">non lu")
      && !htmlIllisible.includes("Version locale modifiée") && !htmlIllisible.includes("Redémarrage nécessaire"), htmlIllisible),
    verif("un seul en-tête de panneau : les fusions ont un sous-titre de section",
      (html.match(/panel-head/g) || []).length === 1 && html.includes("sous-titre-mise-a-jour"), html.slice(0, 300)),
  ];
}

// Tranche U2 : Redémarrer — le bouton, sa raison quand il est grisé, le POST
// confirmé, « Redémarrage… », puis la reconnexion qui réaffiche la section.
async function scenarioRedemarrer() {
  let page = null;
  let echecs = 0;
  let pendant = "";
  const postes = [];
  const plan = (methode, chemin, corps) => {
    if (methode === "POST" && chemin === "/mise-a-jour/redemarrage") {
      postes.push(typeof corps === "string" ? JSON.parse(corps) : corps);
      return { statut: 202, corps: { redemarrage: "en-cours", voie: "unite", unite: "obsia-ui.service" } };
    }
    if (chemin === "/mise-a-jour" && postes.length && echecs < 2) {
      echecs += 1;
      const etat = page && page.el("redemarrage-etat");
      pendant = etat ? String(etat.textContent) : "";
      return { reseau: true };
    }
    // Après la coupure, un processus neuf : sa naissance a changé.
    const neuf = postes.length ? { ...ETAT_MISE_A_JOUR, demarre_a: 2000 } : ETAT_MISE_A_JOUR;
    return { statut: 200, corps: chemin === "/mise-a-jour" ? neuf : donneesPlausibles(methode, chemin) };
  };
  page = await ouvrirEtLaisserFaire(plan);
  await page.cliquer("bouton-mise-a-jour");
  const html = String(page.el("mise-a-jour").innerHTML);
  await page.evenement("mise-a-jour", "click", CLIC_REDEMARRER);
  const apres = String(page.el("mise-a-jour").innerHTML);
  const lectures = page.appels.filter((a) => a.methode === "GET" && a.chemin === "/mise-a-jour").length;

  const servir = (etat) => (methode, chemin) => ({
    statut: 200, corps: chemin === "/mise-a-jour" ? etat : donneesPlausibles(methode, chemin),
  });
  const grise = await ouvrirEtLaisserFaire(servir({ ...ETAT_MISE_A_JOUR, redemarrage: {
    disponible: false, voie: null, unite: null, raisons: ["pas-une-unite-utilisateur", "lanceur-introuvable"] } }));
  await grise.cliquer("bouton-mise-a-jour");
  const htmlGrise = String(grise.el("mise-a-jour").innerHTML);
  // Relecture de #299 (A3) : le même processus répond, avec l'échec du lanceur.
  let postesEchec = 0;
  const echoue = await ouvrirEtLaisserFaire((methode, chemin) => {
    if (methode === "POST") { postesEchec += 1; return { statut: 202, corps: { redemarrage: "en-cours", voie: "lanceur" } }; }
    const etat = postesEchec ? { ...ETAT_MISE_A_JOUR, redemarrage: { ...ETAT_MISE_A_JOUR.redemarrage,
      echec: "sortie en échec (code 3) : le port est pris" } } : ETAT_MISE_A_JOUR;
    return { statut: 200, corps: chemin === "/mise-a-jour" ? etat : donneesPlausibles(methode, chemin) };
  });
  await echoue.cliquer("bouton-mise-a-jour");
  await echoue.evenement("mise-a-jour", "click", CLIC_REDEMARRER);
  const texteEchec = String((echoue.el("redemarrage-etat") || {}).textContent || "");
  const lecturesEchec = echoue.appels.filter((a) => a.chemin === "/mise-a-jour").length;
  const etrangere = await ouvrirEtLaisserFaire(servir({ ...ETAT_MISE_A_JOUR, redemarrage: {
    disponible: false, voie: null, unite: null, raisons: ["unite-etrangere"], echec: null } }));
  await etrangere.cliquer("bouton-mise-a-jour");
  const htmlEtrangere = String(etrangere.el("mise-a-jour").innerHTML);
  const sansDepot = await ouvrirEtLaisserFaire(servir({ refus: "pas-de-depot", redemarrage: ETAT_MISE_A_JOUR.redemarrage }));
  await sansDepot.cliquer("bouton-mise-a-jour");
  const htmlSansDepot = String(sansDepot.el("mise-a-jour").innerHTML);

  return [
    verif("le bouton Redémarrer est offert quand une voie existe, avec la voie",
      /id="bouton-redemarrer"[^>]*>Redémarrer/.test(html) && !/bouton-redemarrer"[^>]*disabled/.test(html)
      && html.includes("par l'unité obsia-ui.service"), html.slice(-400)),
    verif("le clic part en POST, avec la confirmation dans le corps",
      postes.length === 1 && postes[0] && postes[0].confirmation === "redemarrer", JSON.stringify(postes)),
    verif("pendant la coupure, la page dit « Redémarrage… »", pendant.startsWith("Redémarrage…"), pendant),
    verif("elle se reconnecte, puis réaffiche la section",
      echecs === 2 && lectures >= 4 && apres.includes("Commit en service") && apres.includes("bouton-redemarrer"),
      `échecs ${echecs}, lectures ${lectures}`),
    verif("sans voie, le bouton est grisé et la raison dite en clair",
      /bouton-redemarrer"[^>]*disabled/.test(htmlGrise)
      && htmlGrise.includes("ne tourne pas dans une unité systemd utilisateur")
      && htmlGrise.includes("lancer-obsia-ui.sh est introuvable"), htmlGrise.slice(-400)),
    verif("un lanceur en échec : la raison est dite, sans essais à n'en plus finir",
      texteEchec.includes("Le redémarrage a échoué") && texteEchec.includes("le port est pris") && lecturesEchec <= 3,
      `${texteEchec} — ${lecturesEchec} lectures`),
    verif("une unité étrangère : bouton grisé, la raison dite",
      /bouton-redemarrer"[^>]*disabled/.test(htmlEtrangere) && htmlEtrangere.includes("rien ne prouve") && !htmlEtrangere.includes("ne sert pas ce clone"), htmlEtrangere.slice(-300)),
    verif("sans dépôt Git, la section n'offre que le redémarrage",
      htmlSansDepot.includes("ne tourne pas depuis un clone Git") && htmlSansDepot.includes("bouton-redemarrer"), htmlSansDepot),
  ];
}

// Tranche U3 : le mode et « Mettre à jour » — les gestes, leur confirmation
// dans le corps, la demande suivie jusqu'à la ligne de trace qui porte son
// identifiant, et les raisons d'un geste grisé.
const clicGeste = (geste, mode) => ({ target: { closest: (q) => (q === "[data-geste]"
  ? { disabled: false, dataset: { geste, mode } } : null) } });

async function scenarioMettreAJour() {
  const postes = [];
  let lectures = 0;
  let pendant = "";
  let page = null;
  let mode = "auto";
  const verdict = "2026-11-28 10:01:00 demande 0123456789ab : retour arrière b → a (vérification de service échouée)";
  const plan = (methode, chemin, corps) => {
    if (methode === "POST" && chemin === "/mise-a-jour/mode") {
      const c = JSON.parse(corps);
      postes.push(["mode", c]);
      mode = c.mode;
      return { statut: 200, corps: { mode: c.mode, copie: "/x/.env.avant", restauration: "cp -p /x/.env.avant /x/.env" } };
    }
    if (methode === "POST" && chemin === "/mise-a-jour/demande") {
      postes.push(["demande", JSON.parse(corps)]);
      return { statut: 202, corps: { id: "0123456789ab", etat: "en-attente" } };
    }
    if (chemin.startsWith("/mise-a-jour?demande=0123456789ab")) {
      lectures += 1;
      if (lectures === 1) return { reseau: true };  // le service redémarre
      if (lectures === 2) {
        return { statut: 200, corps: { ...ETAT_MISE_A_JOUR, demande: { id: "0123456789ab", ligne: null, en_attente: true } } };
      }
      const etat = page && page.el("demande-etat");
      pendant = etat ? String(etat.textContent) : "";
      return { statut: 200, corps: { ...ETAT_MISE_A_JOUR, demande: { id: "0123456789ab", ligne: verdict, en_attente: false } } };
    }
    if (chemin === "/mise-a-jour") {
      // Après le verdict, le serveur relancé sert un autre commit.
      const servi = lectures >= 3 ? "fedcba9876543210fedcba9876543210fedcba98" : ETAT_MISE_A_JOUR.en_service;
      return { statut: 200, corps: { ...ETAT_MISE_A_JOUR, en_service: servi,
        deploiement: { ...ETAT_MISE_A_JOUR.deploiement, mode } } };
    }
    return { statut: 200, corps: donneesPlausibles(methode, chemin) };
  };
  page = await ouvrirEtLaisserFaire(plan);
  await page.cliquer("bouton-mise-a-jour");
  const html = String(page.el("mise-a-jour").innerHTML);
  await page.evenement("mise-a-jour", "click", clicGeste("mode", "manuel"));
  const apresMode = String(page.el("mise-a-jour").innerHTML);
  await page.evenement("mise-a-jour", "click", clicGeste("demande"));
  const fin = String((page.el("demande-etat") || {}).textContent || "");
  const apresVerdict = String(page.el("mise-a-jour").innerHTML);

  const servir = (deploiement) => (methode, chemin) => ({
    statut: 200, corps: chemin === "/mise-a-jour" ? { ...ETAT_MISE_A_JOUR, deploiement } : donneesPlausibles(methode, chemin),
  });
  const grise = await ouvrirEtLaisserFaire(servir({ disponible: false, raisons: ["timer-absent"], mode: "auto",
    mode_modifiable: false, raisons_mode: ["timer-absent"],
    commande_installation: "/srv/clone/deploiement/deployer.sh installer-timer" }));
  await grise.cliquer("bouton-mise-a-jour");
  const htmlGrise = String(grise.el("mise-a-jour").innerHTML);
  const secret = await ouvrirEtLaisserFaire(servir({ disponible: true, raisons: [], mode: "auto",
    mode_modifiable: false, raisons_mode: ["secret-non-migre"] }));
  await secret.cliquer("bouton-mise-a-jour");
  const htmlSecret = String(secret.el("mise-a-jour").innerHTML);

  return [
    verif("le mode actuel est dit, et seul l'autre mode est offert",
      html.includes("Mode actuel") && /bouton-mode-auto"[^>]*disabled/.test(html) && !/bouton-mode-manuel"[^>]*disabled/.test(html), html.slice(-700)),
    verif("changer de mode part en POST, la confirmation et le mode dans le corps",
      postes[0] && postes[0][0] === "mode" && postes[0][1].confirmation === "changer-de-mode" && postes[0][1].mode === "manuel",
      JSON.stringify(postes)),
    verif("après le changement, la commande de restauration est affichée",
      apresMode.includes("cp -p /x/.env.avant /x/.env") && apresMode.includes("à la main"), apresMode.slice(-600)),
    verif("Mettre à jour part en POST, avec sa confirmation",
      postes[1] && postes[1][0] === "demande" && postes[1][1].confirmation === "mettre-a-jour", JSON.stringify(postes)),
    verif("l'écran dit « demande enregistrée, en attente » pendant le suivi",
      pendant.startsWith("Demande enregistrée, en attente"), pendant),
    verif("puis il affiche la ligne de trace qui porte son identifiant — un retour arrière compris",
      apresVerdict.includes(`Verdict : ${verdict}`), fin + " — " + apresVerdict.slice(-400)),
    verif("après le verdict, la section se relit (le commit servi) et le verdict reste affiché",
      apresVerdict.includes("fedcba987654") && apresVerdict.includes(verdict), apresVerdict.slice(-800)),
    verif("sans timer, les deux gestes sont grisés, et la raison est dite",
      /bouton-mettre-a-jour"[^>]*disabled/.test(htmlGrise) && /bouton-mode-manuel"[^>]*disabled/.test(htmlGrise)
      && htmlGrise.includes("le suivi automatique n'est pas installé"), htmlGrise.slice(-700)),
    // Relecture de #301 (C, G) : la commande d'installation, et un suivi plus
    // long qu'un passage du timer, qui dit où le verdict se lira ensuite.
    verif("une raison qui se règle en réinstallant le timer affiche la commande",
      htmlGrise.includes("/srv/clone/deploiement/deployer.sh installer-timer"), htmlGrise.slice(-700)),
    verif("le suivi d'une demande dure au moins 15 min (plus qu'un passage du timer)",
      (() => { try { return page.dansPage("DUREE_SUIVI_DEMANDE_MS") >= 15 * 60 * 1000; } catch (e) { return false; } })(), ""),
    verif("au-delà, l'écran dit que le verdict s'affichera à la prochaine ouverture",
      (() => { try { return String(page.dansPage("MESSAGE_ATTENTE_EPUISEE")).includes("prochaine ouverture de la section"); }
        catch (e) { return false; } })(), ""),
    verif("un secret non migré grise le mode seul, et dit de le migrer",
      /bouton-mode-manuel"[^>]*disabled/.test(htmlSecret) && !/bouton-mettre-a-jour"[^>]*disabled/.test(htmlSecret)
      && htmlSecret.includes("migrez-le d'abord"), htmlSecret.slice(-700)),
  ];
}

async function main() {
  const resultats = [];
  const scenarios = [
    ["tour refusé", scenarioTourRefuse],
    ["tour accepté", scenarioTourAccepte],
    ["refus levé", scenarioRefusLeve],
    ["refus d'équipe", scenarioRefusEquipe],
    ["réseau injoignable", scenarioReseauInjoignable],
    ["corps non JSON", scenarioCorpsNonJson],
    ["enchaînement", scenarioEnchainement],
    ["état vide", scenarioEtatVide],
    ["tous les gestes", scenarioTousLesGestes],
    ["chargement", scenarioChargement],
    ["équipe — chacun son état", scenarioEquipeChacunSonEtat],
    ["équipe — personne ne manque", scenarioEquipeSansManquant],
    ["équipe — l'état suit le travail", scenarioEquipeEtatSuitLeTravail],
    ["équipe — un nom ne sort pas de son attribut", scenarioEquipeNomHorsAttribut],
    ["saisie multi-lignes", scenarioSaisieMultiLignes],
    ["jauge et seuil", scenarioJaugeEtSeuil],
    ["repartir à zéro", scenarioRepartirAZero],
    ["la réouverture", scenarioReouverture],
    ["serveurs MCP", scenarioServeursMcp],
    ["fichiers du coffre", scenarioFichiersCoffre],
    ["flux coupé", scenarioFluxCoupe],
    ["retour sur l'onglet", scenarioRetourSurLOnglet],
    ["filet pendant un tour", scenarioFiletPendantUnTour],
    ["envoi sans flux", scenarioEnvoiSansFlux],
    ["flux muet", scenarioFluxMuet],
    ["redémarrage", scenarioRedemarrage],
    ["terminal muet", scenarioTerminalMuet],
    ["relectures dans le désordre", scenarioRelecturesDansLeDesordre],
    ["rafale d'événements", scenarioRafaleDEvenements],
    ["suivante d'une relecture bloquée", scenarioSuivanteDUneRelectureBloquee],
    ["refus d'une relecture regroupée", scenarioRefusDUneRelectureRegroupee],
    ["morceaux sans relecture", scenarioMorceauxSansRelecture],
    ["course du filet sur un morceau", scenarioCourseDuFiletSurUnMorceau],
    ["course des deux dispositions", scenarioCourseDesDispositions],
    ["délégation non conduite", scenarioDelegationNonConduite],
    ["rattachement", scenarioRattachement],
    ["file des sous-agents", scenarioFileSousAgents],
    ["bac selon le niveau", scenarioBacSelonNiveau],
    ["niveau sur la carte", scenarioEcritureParCarte],
    ["écriture demandée", scenarioEcritureDemandee],
    ["réveil d'un sous-agent", scenarioReveilSousAgent],
    ["courrier traité", scenarioCourrierTraite],
    ["carte réseau", scenarioCarteReseau],
    ["mise à jour", scenarioMiseAJour],
    ["redémarrer", scenarioRedemarrer],
    ["mettre à jour", scenarioMettreAJour],
  ];
  for (const [nom, scenario] of scenarios) {
    // Le nom du scénario part avec chaque vérification : un comparateur peut
    // exiger **ses** scénarios, et retirer un scénario se voit au lieu de passer
    // pour un silence.
    for (const resultat of await scenario()) resultats.push({ ...resultat, scenario: nom });
  }
  await laisserFaire();
  // Deux vérifications portent sur **tous** les scénarios à la fois : elles ne
  // peuvent pas être rangées sous un seul. Leur scénario est dit tel quel, pour
  // qu'aucune vérification ne circule sans dire d'où elle vient.
  resultats.push({
    ...verif("aucun refus ne produit un rejet non attrapé", rejets.length === 0, rejets.join(" ; ")),
    scenario: "bilan de tous les scénarios",
  });
  resultats.push({
    ...verif(
      "aucun geste ne laisse échapper une exception qui n'atteint pas l'écran",
      erreursDesGestes.length === 0,
      erreursDesGestes.join(" ; "),
    ),
    scenario: "bilan de tous les scénarios",
  });

  // Une page de plus, seulement pour lire ses gestes et les balises de son document —
  // mais servie par un serveur plausible : avec des corps vides, le chargement lève
  // et la trace s'imprime après un rapport tout vert.
  const page = ouvrirPage((methode, chemin) => ({ statut: 200, corps: donneesPlausibles(methode, chemin) }));
  await laisserFaire();
  process.stdout.write(
    JSON.stringify(
      {
        page: cheminPage,
        scenarios: scenarios.map(([nom]) => nom),
        gestes: page.gestes(),
        // La balise de chaque identifiant du document : `<input>` et `<textarea>` ne
        // sont pas interchangeables, et un comparateur doit pouvoir le dire.
        balises: page.balises(),
        verifications: resultats,
      },
      null,
      2,
    ),
  );
}

main().catch((e) => {
  console.error("le harnais a échoué :", e && e.stack ? e.stack : e);
  process.exit(2);
});
