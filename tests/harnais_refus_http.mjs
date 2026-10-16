// Harnais — exécute le script de la page réellement servie dans un DOM simulé,
// sous `node`, et rapporte sur la sortie standard ce qu'il observe de l'écran.
//
// Ce harnais ne juge **rien** : aucun « attendu » n'est écrit ici. Il rejoue des
// gestes et rend l'état de l'écran — le texte du refus, ce qui reste dans le champ
// d'instruction, le HTML du panneau, les requêtes réellement parties. C'est
// `tests/test_refus_http.py` qui compare, parce que c'est là que vivent les
// critères d'acceptation.
//
// Pourquoi exécuter la page plutôt que lire son source : le défaut qu'on répare
// n'est pas visible dans le texte de `appel` — il est dans ce qui arrive *après*
// le refus, à l'écran. Un test qui cherche `if (!rep.ok)` dans un fichier ne
// prouve pas qu'on ne perd plus ce qu'on a tapé. Celui-ci le prouve.
//
// Usage : node tests/harnais_refus_http.mjs obsia_ui/static/app.html

import fs from "node:fs";
import vm from "node:vm";

const cheminPage = process.argv[2];
const html = fs.readFileSync(cheminPage, "utf8");
const extrait = html.match(/<script>([\s\S]*?)<\/script>/);
if (!extrait) {
  console.error("aucun <script> dans " + cheminPage);
  process.exit(2);
}
const scriptPage = extrait[1];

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
    addEventListener(type, f) {
      this.handlers[type] = f;
    },
    closest() {
      return null;
    },
  };
}

class FauxEventSource {
  constructor(url) {
    this.url = url;
    this.onmessage = null;
  }
  close() {}
}

// Les réponses plausibles : une route qu'un geste ne vise pas doit répondre
// quelque chose d'utilisable, sinon le geste échouerait pour une raison qu'on n'a
// pas choisie — et le test prouverait autre chose que ce qu'il annonce.
function donneesPlausibles(methode, chemin) {
  if (chemin === "/sessions" && methode === "GET") {
    return { sessions: [{ id: "s1", agent: "assistant", modele: "llama3" }] };
  }
  if (chemin === "/sessions/s1" && methode === "GET") {
    return { id: "s1", agent: "assistant", modele: "llama3", tours: [] };
  }
  if (chemin === "/sessions" && methode === "POST") return { id: "s1" };
  if (chemin === "/chantiers") {
    return {
      chantiers: [{ nom: "Un chantier", carnet: "c.md", agent: "assistant", dossier: "0-PROJETS/x" }],
      courant: "c.md",
    };
  }
  if (chemin === "/equipes") {
    return {
      equipes: [
        {
          nom: "Revue de code",
          chantier: "c.md",
          agents: [{ agent: "contradicteur", fournisseur: "acp", modele: "claude", role: "relire" }],
        },
      ],
    };
  }
  if (chemin === "/agents") return { agents: [{ nom: "assistant" }] };
  if (chemin === "/agents-cli") return { agents: [] };
  if (chemin === "/appairage") {
    return { url: "http://127.0.0.1:8000/?token=x", qr_data_uri: "data:image/png;base64,AA" };
  }
  return {};
}

// Ouvre la page. `plan(methode, chemin)` décide de chaque réponse :
//   { statut, corps }      une réponse HTTP
//   { statut, brut }       un corps qui n'est **pas** du JSON
//   { reseau: true }       la requête ne part pas du tout
function ouvrirPage(plan) {
  // Les éléments que le **document** porte : c'est ce qu'un navigateur trouverait.
  // Un identifiant absent du document reste donc absent ici — c'est ainsi qu'on
  // mesure, sur la page d'avant, qu'il n'existe aucune zone où annoncer un refus.
  // Les `style="…"` écrits dans le document sont repris tels quels : plusieurs
  // gestes de la page lisent `bloc.style.display` pour savoir s'ils ouvrent ou
  // ferment un panneau, et ignorer l'attribut ferait mentir toute la simulation.
  const elements = {};
  for (const trouve of html.matchAll(/<[^>]*\bid="([^"]+)"[^>]*>/g)) {
    const el = elementVide(trouve[1]);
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
  const bac = vm.createContext({
    console,
    URLSearchParams,
    setTimeout,
    clearTimeout,
    location: { search: "?token=jeton-de-test" },
    localStorage: {
      _d: {},
      getItem(k) {
        return k in this._d ? this._d[k] : null;
      },
      setItem(k, v) {
        this._d[k] = String(v);
      },
    },
    document: {
      getElementById(id) {
        if (!elements[id]) elements[id] = elementVide(id);
        return elements[id];
      },
      createElement() {
        return {
          _t: "",
          set textContent(v) {
            this._t = v;
          },
          get textContent() {
            return this._t;
          },
          get innerHTML() {
            return echapperHtml(this._t);
          },
        };
      },
      addEventListener() {},
    },
    fetch: async (chemin, options = {}) => {
      const methode = options.method || "GET";
      const reponse = plan(methode, chemin);
      appels.push({ methode, chemin, corps: options.body, statut: reponse.reseau ? "réseau" : reponse.statut });
      if (reponse.reseau) throw new TypeError("fetch failed");
      return {
        ok: reponse.statut >= 200 && reponse.statut < 300,
        status: reponse.statut,
        json: async () => {
          if (reponse.brut !== undefined) throw new SyntaxError("Unexpected token B in JSON");
          return reponse.corps;
        },
      };
    },
    EventSource: FauxEventSource,
  });

  vm.runInContext(scriptPage, bac, { filename: cheminPage });

  return {
    // Ne crée rien : `#refus` absent doit rester absent, c'est justement ce qu'on
    // mesure sur la page d'avant.
    el(id) {
      return elements[id];
    },
    appels,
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

async function ouvrirEtLaisserFaire(plan) {
  const page = ouvrirPage(plan);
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
  const page = await ouvrirEtLaisserFaire(() => ({ statut: 200, corps: {} }));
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

// Tous les gestes de l'interface, refusés un par un. C'est ce qui donne un sens à
// « tous les chemins » : le refus doit atteindre l'écran **et nommer la route
// refusée**, geste après geste. La liste ci-dessous est confrontée à celle que la
// page porte réellement (`gestes`), pour qu'un geste ajouté demain ne passe pas
// entre les mailles sans qu'on s'en aperçoive.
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
  { geste: "bouton-appairer:click", cible: "GET /appairage", declencher: (p) => p.cliquer("bouton-appairer") },
  {
    geste: "selecteur-sessions:change",
    cible: "GET /sessions/s1",
    declencher: (p) => p.evenement("selecteur-sessions", "change", { target: { value: "s1" } }),
  },
  {
    geste: "chantiers:click",
    cible: "POST /sessions",
    declencher: (p) =>
      p.evenement("chantiers", "click", { target: { closest: () => ({ dataset: { chantier: "c.md" } }) } }),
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
];

async function scenarioTousLesGestes() {
  const resultats = [];
  for (const { geste, cible, declencher } of GESTES) {
    const attendu = "refus : " + cible;
    const page = await ouvrirEtLaisserFaire((methode, chemin) => {
      if (methode + " " + chemin === cible) return { statut: 400, corps: { erreur: attendu } };
      return { statut: 200, corps: donneesPlausibles(methode, chemin) };
    });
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
  ];
  for (const [, scenario] of scenarios) {
    resultats.push(...(await scenario()));
  }
  await laisserFaire();
  resultats.push(
    verif("aucun refus ne produit un rejet non attrapé", rejets.length === 0, rejets.join(" ; ")),
  );
  resultats.push(
    verif(
      "aucun geste ne laisse échapper une exception qui n'atteint pas l'écran",
      erreursDesGestes.length === 0,
      erreursDesGestes.join(" ; "),
    ),
  );

  const page = ouvrirPage(() => ({ statut: 200, corps: {} }));
  await laisserFaire();
  process.stdout.write(JSON.stringify({ gestes: page.gestes(), verifications: resultats }, null, 2));
}

main().catch((e) => {
  console.error("le harnais a échoué :", e && e.stack ? e.stack : e);
  process.exit(2);
});
