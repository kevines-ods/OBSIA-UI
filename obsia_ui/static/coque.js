// --- La coque grand écran (phase 18, tranche F, US-48) ---------------------
// Le panneau de gauche : les sessions et les chantiers en cours, ensemble.
// La version du fil courant (US-59) : on sait sur quoi l'on travaille — et donc
// ce que l'on paie en outils. Elle se lit dans l'invite de la zone de message,
// pas sous le fil, qui ne garde que le contexte et ↻ (US-50).
function afficherVersionCourante() {
  const zone = document.getElementById("instruction");
  const s = derniereListeSessions.find((x) => x.id === idSessionCourante);
  zone.placeholder = !s ? "Lancer une tâche…"
    : s.version ? `Lancer une tâche — version ${s.version}…`
    : `Lancer une tâche — ${s.agent}, sans version, aucun MCP…`;
}

// Le choix de version de la conversation courante (sous « Envoyer », à côté
// du niveau d'autorisation) suit l'état de la session : `dernierEtat` — relu
// à chaque événement SSE par `rafraichir` — est prioritaire, la liste des
// sessions est le repli (relecture PR #88, MOYEN 3).
function afficherChoixVersionCourante() {
  const s = (dernierEtat && dernierEtat.id === idSessionCourante)
    ? dernierEtat
    : derniereListeSessions.find((x) => x.id === idSessionCourante);
  // La ligne « Modèle » suit le même état (cadrage des versions d'agent), après
  // les versions : elle lit la version courante pour griser ce qui ouvrirait
  // un terminal à un MCP réservé.
  return Promise.resolve(afficherChoixVersion(s)).finally(() => afficherChoixModele());
}

// La liste des agents du coffre, pour grouper le sous-menu (lue une fois, comme
// les versions ; remise à zéro avec elles).
let agentsConnus = null;

// 2026-12-06 : le « + » d'Envoyer porte le sous-menu agents → versions (le même
// que « Nouvelle session », #318) — toutes les versions utilisables de tous
// les agents du coffre, groupées par agent. Une version du même agent que la
// conversation change celle-ci sur place (US-78, US-82) ; une version d'un
// autre agent ouvre une session neuve. Les versions dont l'outil a disparu ou
// orphelines ne sont pas proposées.
async function afficherChoixVersion(s) {
  const menu = document.getElementById("menu-versions-session");
  if (!menu) return;
  if (!s) { menu.hidden = true; menu.innerHTML = ""; menu.dataset.signature = ""; return; }
  if (versionsConnues === null) {
    // Une lecture en échec laisse le cache vide (null) : elle sera retentée au
    // rendu suivant, au lieu de figer « aucune version » (relecture PR #99).
    try { const r = await appel("GET", "/versions"); versionsConnues = (Array.isArray(r && r.versions) ? r.versions : []).filter((v) => (v.catalogue || "agent") !== "sous-agent"); } catch (e) { menu.hidden = true; return; }
    // Une réponse arrivée après un changement de conversation ne s'affiche pas.
    if (s.id !== idSessionCourante) return;
  }
  if (agentsConnus === null) {
    // Une lecture en échec garde la dernière liste connue (relecture 2026-12-06) ;
    // sans aucune liste encore lue, on retombe sur la liste vide.
    try { const r = await appel("GET", "/agents"); agentsConnus = (Array.isArray(r && r.agents) ? r.agents : []).map((a) => a.nom); } catch (e) { agentsConnus = agentsConnus || []; }
    if (s.id !== idSessionCourante) return;
  }
  const utilisables = (versionsConnues || []).filter((v) => !v.outil_disparu && !v.orpheline);
  if (!utilisables.length) { menu.hidden = true; menu.innerHTML = ""; menu.dataset.signature = ""; return; }
  // Relecture 2026-12-06 : un re-rendu (SSE, relecture des listes) ne réécrit le
  // menu que si quelque chose a changé ; sinon le groupe déplié et le focus
  // restent tels quels. S'il réécrit, il restaure les deux.
  const signature = JSON.stringify([s.id, s.version_id, agentsConnus, utilisables.map((v) => v.id)]);
  if (!menu.hidden && menu.dataset.signature === signature) return;
  const ouverts = new Set([...menu.querySelectorAll("[data-groupe-agent][aria-expanded='true']")].map((b) => b.dataset.groupeAgent));
  const ligneDepliee = (menu.querySelector("[data-deplier-agents]") || { getAttribute: () => "false" }).getAttribute("aria-expanded") === "true";
  const focus = menu.contains(document.activeElement) && document.activeElement.dataset
    ? (document.activeElement.dataset.choisirVersion || document.activeElement.dataset.groupeAgent
      || (document.activeElement.id === "titre-agents-session" ? "titre-agents-session" : "")) : "";
  const groupes = groupesParAgent(utilisables, agentsConnus);
  menu.dataset.signature = signature;
  // 2026-12-12 (retour de test) : les agents ne s'étalent plus au premier niveau
  // du « + » — une seule ligne « Agent : <agent> — <version> ▾ », comme la
  // ligne « Modèle », déplie la liste agents → versions.
  const enCours = utilisables.find((v) => v.id === s.version_id);
  // 2026-12-13 : la ligne commune du « + » — libellé, valeur, chevron. La
  // version porte déjà le nom de l'agent : une ligne au lieu de deux.
  menu.innerHTML = `<button type="button" class="ligne-plus" id="titre-agents-session" data-deplier-agents aria-expanded="${ligneDepliee}" aria-controls="liste-agents-session">${ligneDuPlus("Agent", enCours ? enCours.nom : `${s.agent || ""} — sans version`)}</button>`
    + `<ul class="serveurs-mcp sous-liste-plus" id="liste-agents-session"${ligneDepliee ? "" : " hidden"}>${menuAgentsVersions(groupes, (v) =>
    `<button type="button" class="nom-version" data-choisir-version="${attribut(v.id)}" data-agent-version="${attribut(v.agent)}" aria-pressed="${v.id === s.version_id}">${echapper(v.nom)}</button>`)}</ul>`;
  for (const g of menu.querySelectorAll("[data-groupe-agent]")) {
    if (ouverts.has(g.dataset.groupeAgent)) deplierGroupeAgent(g);
  }
  if (focus) {
    const b = [...menu.querySelectorAll("[data-choisir-version], [data-groupe-agent], [data-deplier-agents]")]
      .find((x) => (x.dataset.choisirVersion || x.dataset.groupeAgent || x.id) === focus);
    if (b) b.focus();
  }
  menu.hidden = false;
}

// La charpente d'une ligne du « + » (2026-12-13) : libellé à gauche, valeur en
// gris à droite, chevron au bord — la même pour chaque réglage.
function ligneDuPlus(libelle, valeur) {
  return `<span class="ligne-libelle">${echapper(libelle)}</span><span class="ligne-valeur">${echapper(valeur || "")}</span><span class="ligne-chevron" aria-hidden="true">▸</span>`;
}

// La ligne « Agent ▾ » du « + » (2026-12-12) : déplie ou replie la liste.
function deplierAgentsSession(ligne) {
  const liste = document.getElementById("liste-agents-session");
  if (!liste) return;
  liste.hidden = !liste.hidden;
  ligne.setAttribute("aria-expanded", liste.hidden ? "false" : "true");
}

// Un clic sur une version : même agent, la conversation change sur place (la
// route de US-78, avec sa question de reprise) ; autre agent, une session neuve
// s'ouvre — avec le chantier de la session ouverte quand il y en a un (mécanisme
// de #318) — et l'écran bascule dessus.
document.getElementById("menu-versions-session").addEventListener("click", (e) => {
  const ligne = e.target.closest ? e.target.closest("[data-deplier-agents]") : null;
  if (ligne) { deplierAgentsSession(ligne); return; }
  const groupe = e.target.closest ? e.target.closest("[data-groupe-agent]") : null;
  if (groupe) { deplierGroupeAgent(groupe); return; }
  const bouton = e.target.closest ? e.target.closest("[data-choisir-version]") : null;
  if (!bouton) return;
  const s = (dernierEtat && dernierEtat.id === idSessionCourante)
    ? dernierEtat
    : derniereListeSessions.find((x) => x.id === idSessionCourante);
  const v = (versionsConnues || []).find((x) => x.id === bouton.dataset.choisirVersion);
  if (!s || !v) return;
  if (v.agent === s.agent) {
    // Relecture 2026-12-06 : comme l'ancien onchange de #choix-version, le
    // changement est enveloppé dans `tenter` — un échec s'affiche, et la
    // demande est remise à zéro.
    return tenter(async () => {
      try { await demanderChangementVersion(v.id, v.nom); }
      catch (e) { versionDemandee = null; sessionDemandee = null; throw e; }
    });
  }
  return tenter(async () => {
    // Relecture 2026-12-06 : le chantier ne vient que de l'état de la session
    // courante (dernierEtat), jamais d'un état d'une autre conversation.
    const chantier = s.chantier;
    const session = await appel("POST", "/sessions", { version: v.id, agent: v.agent, ...(chantier ? { chantier } : {}) });
    // Les listes ont changé : versions et agents seront relus au prochain rendu.
    versionsConnues = null;
    agentsConnus = null;
    await chargerSessions();
    choisirSession(session.id);
  });
});
// US-83 : le changement attend la réponse à « continuer ou repartir à vide »
// quand le fil a déjà des échanges ; sur un fil vide, il part tout de suite.
// La conversation visée est figée au moment du choix : un changement de
// conversation pendant la question ne la déplace pas (relecture PR #101).
function fermerReprise(rendreFocus) {
  document.getElementById("reprise-version").hidden = true;
  const depuisModele = modeleDemande !== null;
  versionDemandee = null;
  modeleDemande = null;
  sessionDemandee = null;
  // Depuis un modèle, le focus revient au titre « Modèle » : les flèches
  // repartent de là (relecture M2, n° 8).
  if (rendreFocus) (document.getElementById(depuisModele ? "titre-modeles-session" : "menu-versions-session")
    || document.getElementById("menu-modeles-session")).focus();
}
function changerVersion(reprise) {
  const id = sessionDemandee || idSessionCourante;
  const version = versionDemandee;
  const modele = modeleDemande;
  fermerReprise(true);
  return tenter(async () => {
    if (!id || (!version && !modele)) return;
    try {
      if (modele) await appel("POST", `/sessions/${id}/modele`, { ...modele, reprise });
      else await appel("POST", `/sessions/${id}/version`, { version, reprise });
    } finally {
      // Les versions ont pu changer au panneau Agents : relues au prochain rendu.
      versionsConnues = null;
      rafraichir();
    }
  });
}
// Le changement sur place d'une version du MÊME agent (US-78), demandé depuis
// le sous-menu du « + » d'Envoyer.
async function demanderChangementVersion(version, nom) {
  if (!idSessionCourante || !version) return;
  versionDemandee = version;
  // Un modèle choisi avant, resté en attente, ne part pas à la place de la
  // version annoncée (relecture M2, n° 1).
  modeleDemande = null;
  sessionDemandee = idSessionCourante;
  // Un fil inconnu n'est pas un fil vide : on le relit avant de décider de ne
  // rien demander (relecture PR #101, FAIBLE 3).
  let fil = dernierFil && dernierFil.id === sessionDemandee ? dernierFil.tours : null;
  if (!Array.isArray(fil)) {
    const vise = sessionDemandee;
    fil = (await appel("GET", `/sessions/${vise}`)).tours || [];
    // Une lecture revenue après un changement de conversation ne pose rien.
    if (vise !== idSessionCourante || sessionDemandee !== vise) return;
  }
  if (!fil.length) { await changerVersion("vierge"); return; }
  document.getElementById("reprise-version-question").textContent =
    `Passer à « ${nom} » : la nouvelle version reprend-elle la conversation ? Continuer lui transmet la transcription des derniers échanges (sans le raisonnement).`;
  document.getElementById("reprise-version").hidden = false;
  document.getElementById("reprise-continuer").focus();
}
// --- Le modèle de la conversation (cadrage des versions d'agent, 2026-12-09) --
// Une ligne « Modèle : … » dans le « + », dépliable : les favoris choisis au
// panneau Fournisseurs. Choisir change le seul moteur — la version et sa
// configuration (MCP, effort, terminal, niveau) restent —, avec la même
// question de reprise qu'une version.

// Le moteur d'une session, dit comme un favori : `{outil, modele}`. Pour un
// pont, `modele` porte l'agent lancé et `modele_outil` le modèle.
function moteurDeSession(s) {
  return s.fournisseur === "acp"
    ? { outil: `acp:${s.modele}`, modele: s.modele_outil || "" }
    : { outil: s.fournisseur, modele: s.modele || "" };
}

function nomDuMoteur(s) {
  const m = moteurDeSession(s);
  return m.modele || (s.fournisseur === "acp" ? `défaut de ${s.modele}` : "défaut de l'outil");
}

// Pourquoi un favori ne se choisit pas, ou rien. Les MCP réservés sans shell
// viennent du serveur, jamais d'une liste écrite ici.
// La liste des MCP réservés sans shell, telle que le serveur la tient
// (`GET /favoris`) : la même que `reserves_coches`, y compris pour une
// version orpheline (relecture M2, n° 6).
let reservesSansShell = [];

function raisonModeleIndisponible(f, version) {
  if (!f.disponible) return "outil absent de cette machine";
  if (!version) return "";
  const coches = (version.mcp || []).filter((m) => reservesSansShell.includes(m));
  const shell = f.outil.startsWith("acp:") || version.outils_harnais === true;
  return coches.length && shell
    ? `${coches.join(", ")} est réservé à une session sans terminal, et ce modèle en ouvrirait un`
    : "";
}

function afficherChoixModeleCourant() {
  return afficherChoixModele();
}

// L'état complet de la conversation courante (`GET /sessions/<id>`), ou rien :
// l'entrée de la liste des conversations ne porte ni la version, ni le modèle
// d'un pont, ni l'équipe (relecture M2, n° 2).
function etatCompletCourant() {
  return dernierEtat && dernierEtat.id === idSessionCourante ? dernierEtat : null;
}

async function afficherChoixModele() {
  const menu = document.getElementById("menu-modeles-session");
  if (!menu) return;
  const cacher = () => { menu.hidden = true; menu.innerHTML = ""; menu.dataset.signature = ""; };
  if (!etatCompletCourant()) { cacher(); return; }
  if (favorisConnus === null) {
    try {
      const r = await appel("GET", "/favoris");
      favorisConnus = Array.isArray(r && r.favoris) ? r.favoris : [];
      reservesSansShell = Array.isArray(r && r.reserves_sans_shell) ? r.reserves_sans_shell : [];
    } catch (e) { cacher(); return; }
  }
  // Relu après l'attente : une réponse arrivée tard dessine l'état d'alors,
  // jamais celui capturé à l'appel.
  const s = etatCompletCourant();
  if (!s) { cacher(); return; }
  const version = (versionsConnues || []).find((v) => v.id === s.version_id) || null;
  const courant = moteurDeSession(s);
  // Relecture de M1 (n° 6) : le menu se redessine quand le moteur change.
  const signature = JSON.stringify([s.id, s.version_id, s.fournisseur, s.modele, s.modele_outil,
    s.moteur_libre, favorisConnus, version && [version.mcp, version.outils_harnais]]);
  if (!menu.hidden && menu.dataset.signature === signature) return;
  // `querySelectorAll` : le harnais de page n'a pas `querySelector` sur un élément.
  const titreAvant = menu.querySelectorAll("[data-deplier-modeles]")[0];
  const deplie = !!titreAvant && titreAvant.getAttribute("aria-expanded") === "true";
  const dedans = typeof menu.contains === "function" && menu.contains(document.activeElement);
  const focus = dedans && document.activeElement.dataset
    ? (document.activeElement.dataset.cleModele || (document.activeElement.dataset.deplierModeles !== undefined ? "titre" : "")) : "";
  menu.dataset.signature = signature;
  const libre = s.moteur_libre ? ` <span class="aide">(changé, la version garde ses réglages)</span>` : "";
  // Une version au modèle vide tourne sur « le défaut de l'outil », même si la
  // session a retenu au premier tour le nom de ce défaut : le favori « défaut »
  // est alors le courant, quand aucun favori ne nomme ce modèle (relecture M2, n° 7).
  const exact = favorisConnus.some((f) => f.outil === courant.outil && f.modele === courant.modele);
  const modeleDeVersion = version ? version.modele || "" : null;
  const defautCourant = !exact && version && version.outil === courant.outil && modeleDeVersion === "" && !s.moteur_libre;
  const items = favorisConnus.length ? favorisConnus.map((f, i) => {
    const raison = raisonModeleIndisponible(f, version);
    const choisi = f.outil === courant.outil && (f.modele === courant.modele || (defautCourant && f.modele === ""));
    const cle = `${f.outil}\u0000${f.modele}`;
    return `<li>
          <button type="button" class="nom-version" data-choisir-modele data-outil="${attribut(f.outil)}" data-modele="${attribut(f.modele)}" data-cle-modele="${attribut(cle)}" aria-pressed="${choisi}"${raison ? ` aria-disabled="true" aria-describedby="raison-modele-${i}"` : ""}>${echapper(f.modele || "défaut de l'outil")} <span class="outil-du-modele">· ${echapper(f.nom_outil)}</span></button>
          ${raison ? `<div class="aide" id="raison-modele-${i}">${echapper(raison)}</div>` : ""}
        </li>`;
  }).join("") : `<li><div class="ou">Aucun favori.</div> <button type="button" class="nom-version" data-ouvrir-favoris>Choisir des favoris (Fournisseurs)</button></li>`;
  // Même charpente que le sous-menu des versions juste au-dessus : le titre
  // s'aligne sur « agent ▾ », les favoris en retrait dessous.
  // 2026-12-13 : la ligne commune du « + », sans liste autour (elle décalait
  // « Modèle » vers la droite).
  menu.innerHTML = `<button type="button" class="ligne-plus" id="titre-modeles-session" data-deplier-modeles aria-expanded="${deplie}" aria-controls="liste-modeles-session">${ligneDuPlus("Modèle", nomDuMoteur(s))}</button>${libre}
      <ul class="serveurs-mcp sous-liste-plus" id="liste-modeles-session"${deplie ? "" : " hidden"}>${items}</ul>`;
  if (focus) {
    const b = focus === "titre" ? menu.querySelectorAll("[data-deplier-modeles]")[0]
      : [...menu.querySelectorAll("[data-cle-modele]")].find((x) => x.dataset.cleModele === focus);
    if (b) b.focus();
  }
  menu.hidden = false;
}

document.getElementById("menu-modeles-session").addEventListener("click", (e) => {
  const titre = e.target.closest ? e.target.closest("[data-deplier-modeles]") : null;
  if (titre) {
    const liste = document.getElementById("liste-modeles-session");
    liste.hidden = !liste.hidden;
    titre.setAttribute("aria-expanded", String(!liste.hidden));
    return undefined;
  }
  if (e.target.closest && e.target.closest("[data-ouvrir-favoris]")) {
    document.getElementById("bouton-options").click();
    return basculerModule("fournisseurs");
  }
  const bouton = e.target.closest ? e.target.closest("[data-choisir-modele]") : null;
  if (!bouton || bouton.getAttribute("aria-disabled") === "true" || bouton.getAttribute("aria-pressed") === "true") return undefined;
  const nom = bouton.dataset.modele || "défaut de l'outil";
  return tenter(async () => {
    try { await demanderChangementModele({ outil: bouton.dataset.outil, modele: bouton.dataset.modele }, nom); }
    catch (err) { modeleDemande = null; sessionDemandee = null; throw err; }
  });
});

// Même parcours qu'une version : sur un fil vide, tout de suite ; sinon la
// question de reprise, qui dit ce que la version garde.
async function demanderChangementModele(moteur, nom) {
  if (!idSessionCourante) return;
  modeleDemande = moteur;
  versionDemandee = null;
  sessionDemandee = idSessionCourante;
  let fil = dernierFil && dernierFil.id === sessionDemandee ? dernierFil.tours : null;
  if (!Array.isArray(fil)) {
    const vise = sessionDemandee;
    fil = (await appel("GET", `/sessions/${vise}`)).tours || [];
    if (vise !== idSessionCourante || sessionDemandee !== vise) return;
  }
  if (!fil.length) { await changerVersion("vierge"); return; }
  const s = (dernierEtat && dernierEtat.id === sessionDemandee) ? dernierEtat : null;
  const version = s && (versionsConnues || []).find((v) => v.id === s.version_id);
  // Relecture de M1 (n° 10) : la configuration reste, outils compris.
  const outils = version && (version.outils_harnais || version.acces_distant)
    ? ` La version garde ${[version.outils_harnais && "son terminal", version.acces_distant && "son accès distant"].filter(Boolean).join(" et ")} : le nouveau modèle les recevra.`
    : "";
  document.getElementById("reprise-version-question").textContent =
    `Passer au modèle « ${nom} » : reprend-il la conversation ? Continuer lui transmet la transcription des derniers échanges (sans le raisonnement).${outils}`;
  document.getElementById("reprise-version").hidden = false;
  document.getElementById("reprise-continuer").focus();
}

document.getElementById("reprise-continuer").onclick = () => changerVersion("continuer");
document.getElementById("reprise-vierge").onclick = () => changerVersion("vierge");
function annulerReprise() {
  fermerReprise(true);
  versionsConnues = null;
  afficherChoixVersionCourante();
}
document.getElementById("reprise-annuler").onclick = annulerReprise;
// Échap referme la question comme « Annuler » (relecture PR #101, FAIBLE 7).
document.getElementById("reprise-version").onkeydown = (e) => {
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); annulerReprise(); }
};

// US-69 (phase 24, tranche E4) : le module Conversations est rétractable.
// Le bouton ▾ dans l'en-tête cache/rappelle le contenu ; le bouton « + » suit
// le module et disparaît avec lui. La rétraction est un état local (pas
// enregistré au serveur) : le module reste dans la disposition, seul son
// contenu est caché. Quand le module est rétracté et que sa colonne ne
// contient que lui, le fil prend la première colonne — sauf si d'autres
// modules y sont placés. Le drapeau `conversationsRetractees` est déclaré
// plus haut (avec `dispositionCourante`) pour être dans la portée de
// `appliquerDisposition`, appelée au chargement.
function basculerConversations() {
  conversationsRetractees = !conversationsRetractees;
  const panneau = document.getElementById("panneau-gauche");
  const bouton = document.getElementById("bouton-retracter-conversations");
  if (conversationsRetractees) {
    panneau.classList.add("retracte");
    bouton.setAttribute("aria-expanded", "false");
    bouton.setAttribute("aria-label", "Déplier les conversations");
    bouton.title = "Déplier les conversations";
  } else {
    panneau.classList.remove("retracte");
    bouton.setAttribute("aria-expanded", "true");
    bouton.setAttribute("aria-label", "Rétracter les conversations");
    bouton.title = "Rétracter / déplier les conversations";
  }
  // Réapplique la disposition courante : appliquerDisposition réduit la
  // colonne de « conversations » à 48 px quand il est rétracté (si elle ne
  // contient que lui), libérant visuellement la première colonne pour le fil.
  appliquerDisposition(dispositionCourante);
}

// Le dossier d'un carnet relatif : « PROJETS/x/carnets/y.md » →
// « PROJETS/x » — le chantier, tel que `GET /chantiers` le rend. Partagé
// par « Chantiers en cours » (indexer les sessions par dossier) et
// « Sessions » (détecter les sessions dont le chantier n'est plus en cours).
function dossierDeCarnet(carnet) {
  const parties = (carnet || "").split("/");
  return parties.length >= 3 ? parties.slice(0, -2).join("/") : "";
}

// O1 : le projet d'un carnet, par le **dossier** de premier niveau de
// `PROJETS/` — la clé de sa configuration. Le champ `projet:` du carnet peut
// s'écrire autrement.
function projetDeCarnet(carnet) {
  const parties = (carnet || "").split("/");
  return parties.length > 2 && parties[0] === "PROJETS" ? parties[1] : "";
}

// US-68 (phase 24, tranche E3) : la section « Sessions » liste les sessions
// **sans chantier**, plus — depuis la correction de la relecture PR #93 —
// les sessions dont le chantier n'est **plus en cours** (carnet passé à
// `clos`, dossier renommé) : elles ne sont dans aucune des deux sections
// sinon, et une session ouverte ne doit pas disparaître du panneau.
// Les sessions sous chantier en cours sont regroupées dans
// « Chantiers en cours » — une ligne par chantier, la dernière session ouverte.
// La date et l'heure, au format local « jj/mm/aaaa hh:mm » — formaté à la
// main, pour ne pas dépendre des réglages régionaux du navigateur. Commun aux
// sessions (US-109) et aux chantiers.
function formaterDate(instant) {
  const d = new Date(instant * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

// M2 (US-101) : un symbole, le plus urgent, à gauche du nom — sa forme dit
// l'état autant que sa couleur (DESIGN, « Un symbole d'état, une forme »). Au
// repos, la place reste réservée : les noms restent alignés.
const ORDRE_DES_ETATS = ["attend", "echec", "travaille", "nouvelle", "repos"];
const SYMBOLES = {
  attend: ["t'attend", '<circle cx="8" cy="8" r="7" fill="currentColor"/><path d="M8 4v5M8 11.2v.6" stroke="var(--surface)" stroke-width="2" stroke-linecap="round"/>'],
  echec: ["a échoué", '<path d="M8 1.5L15 14H1z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M8 6v3.5M8 11.6v.4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>'],
  travaille: ["travaille", '<circle cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-opacity=".25" stroke-width="2"/><path d="M8 2a6 6 0 0 1 6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>'],
  nouvelle: ["nouvelle réponse", '<circle cx="8" cy="8" r="4" fill="currentColor"/>'],
};
function symboleEtat(etat) {
  const s = SYMBOLES[etat];
  if (!s) return '<span class="etat" aria-hidden="true"></span>';
  return `<span class="etat ${etat}" role="img" aria-label="${s[0]}" title="${s[0]}"><svg data-etat="${etat}" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false">${s[1]}</svg></span>`;
}
// US-103 : la ligne d'un chantier montre le plus urgent de ses conversations.
function plusUrgent(sessions) {
  return sessions.reduce((meilleur, s) => {
    const e = ORDRE_DES_ETATS.includes(s.etat) ? s.etat : "repos";
    return ORDRE_DES_ETATS.indexOf(e) < ORDRE_DES_ETATS.indexOf(meilleur) ? e : meilleur;
  }, "repos");
}

function rendreConversations() {
  afficherVersionCourante();
  afficherChoixVersionCourante();
  const liste = document.getElementById("liste-sessions");
  // M3 (US-104) : une conversation vit sous son carnet s'il est ouvert ; sans
  // carnet, ou carnet introuvable, elle reste dans « Sessions » — carnet clos,
  // elle va dans « Conversations closes » (M6, US-107).
  const carnetsOuverts = carnetsEnCours();
  const sansChantier = derniereListeSessions.filter((s) => (!s.chantier || !carnetsOuverts.has(s.chantier)) && !s.carnet_clos);
  const avecChantier = derniereListeSessions.some((s) => s.chantier);
  liste.innerHTML = sansChantier.length
    ? sansChantier.map(ligneDeSession).join("")
    // US-68 (relecture PR #89, FAIBLE 1) : quand toutes les sessions sont sous
    // chantier, « Sessions » est vide mais « Chantiers en cours » ne l'est pas —
    // le message ne doit pas dire « aucune session » (ce serait contradictoire).
    : `<li><span class="aide">${avecChantier ? "Aucune session simple — les sessions de chantier sont en dessous." : "Aucune session — « + » pour en ouvrir une."}</span></li>`;
}

// Une conversation hors chantier : son symbole, son nom, sa date, renommer et
// supprimer — dans « Sessions » comme dans « Conversations closes ».
function ligneDeSession(s) {
  return `
      <li>
        ${symboleEtat(s.etat)}
        <div class="bloc-nom">
          <button type="button" class="nom-conv" data-ouvrir-session="${attribut(s.id)}"${s.id === idSessionCourante ? ' aria-current="true"' : ""}>${echapper(s.nom || `${s.agent} · ${s.modele}`)}</button>
          <span class="sous">${formaterDate(s.cree || 0)}</span>
        </div>
        <button type="button" class="geste" data-renommer-session="${attribut(s.id)}" aria-label="Renommer « ${attribut(s.nom || s.agent)} »" title="Renommer">${ICONE_RENOMMER}</button>
        <button type="button" class="geste" data-supprimer-session="${attribut(s.id)}" aria-label="Supprimer « ${attribut(s.nom || s.agent)} »" title="Supprimer">${ICONE_SUPPRIMER}</button>
      </li>`;
}

// US-107 (M6) : « Conversations closes » — les conversations dont le carnet
// est clos, à sa place ou gelé sous `MEMOIRES/` (le serveur le dit), la plus
// récente d'abord ; la section est repliée par défaut et absente quand il n'y
// en a aucune. On y relit, renomme, supprime, et l'on peut y écrire : la
// conversation garde son carnet (M4) et reste ici. Un carnet rouvert la rend
// à « Chantiers en cours ».
let conversationsClosesOuvertes = false;
function rendreConversationsCloses() {
  const titre = document.getElementById("titre-conversations-closes");
  const bouton = document.getElementById("bouton-conversations-closes");
  const liste = document.getElementById("liste-conversations-closes");
  if (!titre || !bouton || !liste) return;
  const ouverts = carnetsEnCours();
  const closes = derniereListeSessions.filter((s) => s.carnet_clos && !ouverts.has(s.chantier))
    .sort((a, b) => (b.cree || 0) - (a.cree || 0));
  titre.hidden = !closes.length;
  bouton.setAttribute("aria-expanded", conversationsClosesOuvertes ? "true" : "false");
  bouton.innerHTML = `<span class="chevron" aria-hidden="true">${conversationsClosesOuvertes ? "▾" : "▸"}</span>Conversations closes <span class="compte">${closes.length}</span>`;
  liste.hidden = !closes.length || !conversationsClosesOuvertes;
  liste.innerHTML = closes.map(ligneDeSession).join("");
}
document.getElementById("bouton-conversations-closes").onclick = () => {
  conversationsClosesOuvertes = !conversationsClosesOuvertes;
  rendreConversationsCloses();
};

// Les carnets ouverts de tous les projets de « Chantiers en cours ».
function carnetsEnCours() {
  const ouverts = new Set();
  for (const c of derniereListeChantiers) for (const k of c.carnets || []) ouverts.add(k.carnet);
  return ouverts;
}

const ICONE_RENOMMER = '<svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M11.5 1.5l3 3L5 14H2v-3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>';
const ICONE_SUPPRIMER = '<svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.8 9.5h6.4L12 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>';
// O1 (US-111) : deux curseurs — régler un projet, sans l'engrenage de Configuration.
const ICONE_REGLER = '<svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M1.5 5h7M12.5 5h2M1.5 11h2M7.5 11h7" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/><circle cx="10.5" cy="5" r="2" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="5.5" cy="11" r="2" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';
const ICONE_CARNET = '<svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M4 1.5h5.5L13 5v9.5H4z M9.5 1.5V5H13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>';

// M3 (US-104) : « Chantiers en cours » range **une ligne par carnet ouvert**
// sous le nom de son projet — une conversation par carnet, le dossier n'étant
// que son contexte (cadrage, « Le menu Conversations »). La ligne du projet :
// son nom, le nombre de carnets ouverts, le symbole le plus urgent de ses
// conversations (US-103) ; elle n'ouvre aucune conversation, elle replie ou
// déplie ses carnets (US-110) — replié par défaut, l'état venant du serveur
// pour tous les appareils. Chaque carnet :
// le symbole de sa conversation, son titre, « agent · date » de la
// conversation ou « agent · aucune session ». Un clic sur le titre rouvre sa
// conversation, ou en ouvre une neuve sur ce carnet ; l'icône du carnet ouvre
// sa lecture (US-87) ; renommer et supprimer visent sa conversation, s'il en a
// une.
// Tri : le projet dont une conversation est la plus récente en premier ; les
// projets sans conversation ensuite, par `modifie_le` (l'ordre de
// `GET /chantiers`). Sous un projet, même règle pour ses carnets.
function rendreChantiersEnCours() {
  const liste = document.getElementById("liste-chantiers-gauche");
  // La conversation de chaque carnet — la plus récente, s'il en restait deux
  // d'avant M3.
  const parCarnet = new Map();
  for (const s of derniereListeSessions) {
    if (!s.chantier) continue;
    const courant = parCarnet.get(s.chantier);
    if (!courant || (s.cree || 0) > (courant.cree || 0)) parCarnet.set(s.chantier, s);
  }
  const ordre = (a, b) => {
    const sa = parCarnet.get(a.carnet), sb = parCarnet.get(b.carnet);
    if (sa && !sb) return -1;
    if (!sa && sb) return 1;
    if (sa && sb) return (sb.cree || 0) - (sa.cree || 0);
    return (b.modifie_le || 0) - (a.modifie_le || 0);
  };
  const projets = derniereListeChantiers.map((c) => {
    const carnets = [...(c.carnets && c.carnets.length ? c.carnets : [{ carnet: c.carnet, titre: c.nom, agent: c.agent, modifie_le: c.modifie_le }])].sort(ordre);
    return { c, carnets, tete: carnets[0] };
  }).sort((a, b) => ordre(a.tete, b.tete));
  liste.innerHTML = projets.length
    ? projets.map(({ c, carnets }, rang) => {
      const siennes = carnets.map((k) => parCarnet.get(k.carnet)).filter(Boolean);
      const lignes = carnets.map((k) => {
        const s = parCarnet.get(k.carnet);
        const titre = k.titre || k.carnet.split("/").pop();
        return `
          <li>${symboleEtat(s ? s.etat : "repos")}<div class="bloc-nom"><button type="button" class="nom-conv" data-chantier="${attribut(k.carnet)}"${s ? ` data-ouvrir-session="${attribut(s.id)}"` : ""}${s && s.id === idSessionCourante ? ' aria-current="true"' : ""} title="${attribut(k.carnet)}">${echapper(titre)}</button>
          <span class="sous">${echapper(k.agent || "")} · ${s ? formaterDate(s.cree || 0) : "aucune session"}</span></div>
          <button type="button" class="geste" data-lire-carnet="${attribut(k.carnet)}"${k.carnet === carnetAffiche ? ' aria-current="true"' : ""} aria-label="Lire le carnet « ${attribut(titre)} »" title="Lire le carnet">${ICONE_CARNET}</button>${s ? `
          <button type="button" class="geste" data-renommer-session="${attribut(s.id)}" aria-label="Renommer « ${attribut(s.nom || s.agent)} »" title="Renommer">${ICONE_RENOMMER}</button>
          <button type="button" class="geste" data-supprimer-session="${attribut(s.id)}" aria-label="Supprimer « ${attribut(s.nom || s.agent)} »" title="Supprimer">${ICONE_SUPPRIMER}</button>` : ""}</li>`;
      }).join("");
      const id = `carnets-du-projet-${rang}`;
      return `
      <li class="projet">
        <div class="tete-projet"><button type="button" class="ligne-projet" data-deplier-projet="${attribut(c.carnet)}" aria-expanded="${c.deplie ? "true" : "false"}" aria-controls="${id}"><span class="chevron" aria-hidden="true">${c.deplie ? "▾" : "▸"}</span>${symboleEtat(plusUrgent(siennes))}<span class="bloc-projet"><span class="nom-projet" title="${attribut(c.dossier)}">${echapper(c.nom)}</span>
          <span class="sous">${carnets.length} carnet${carnets.length > 1 ? "s" : ""} ouvert${carnets.length > 1 ? "s" : ""}</span></span></button>
          <button type="button" class="geste" data-regler-projet="${attribut(projetDeCarnet(c.carnet))}" aria-label="Régler le projet « ${attribut(projetDeCarnet(c.carnet))} »" title="Régler le projet">${ICONE_REGLER}</button></div>
        <ul class="carnets-du-projet" id="${id}" aria-label="Carnets ouverts de ${attribut(c.nom)}"${c.deplie ? "" : " hidden"}>${lignes}
        </ul>
      </li>`;
    }).join("")
    : `<li><span class="aide">Aucun chantier en cours.</span></li>`;
}

// US-110 : replier ou déplier un projet. L'écran suit tout de suite ; le
// serveur le retient pour les autres appareils, et un refus remet l'écran
// comme il était. Le projet se désigne par son carnet, comme partout.
function basculerProjet(carnet) {
  const c = derniereListeChantiers.find((x) => x.carnet === carnet);
  if (!c) return undefined;
  const voulu = !c.deplie;
  const remettre = (etat) => {
    c.deplie = etat;
    rendreChantiersEnCours();
    const b = [...document.querySelectorAll("#liste-chantiers-gauche button[data-deplier-projet]")].find((x) => x.dataset.deplierProjet === carnet);
    if (b && document.activeElement === document.body) b.focus();
  };
  remettre(voulu);
  return appel("POST", "/chantiers/deplie", { carnet, deplie: voulu }).catch(() => remettre(!voulu));
}

// US-106 (M5) : « Projets en attente » — les projets du coffre sans carnet
// ouvert, par leur nom seul, la section repliée par défaut et absente quand il
// n'y en a aucun. Un projet ouvre sa page (M7, `projet.js`).
let derniersProjetsEnAttente = [];
let projetsAttenteOuverts = false;
async function chargerVersionsEtAgents() {
  if (versionsConnues === null) {
    const r = await appel("GET", "/versions");
    versionsConnues = (Array.isArray(r && r.versions) ? r.versions : []).filter((v) => (v.catalogue || "agent") !== "sous-agent");
  }
  if (agentsConnus === null) {
    try { const r = await appel("GET", "/agents"); agentsConnus = (Array.isArray(r && r.agents) ? r.agents : []).map((a) => a.nom); } catch (e) { agentsConnus = agentsConnus || []; }
  }
}
function rendreProjetsEnAttente() {
  const titre = document.getElementById("titre-projets-attente");
  const bouton = document.getElementById("bouton-projets-attente");
  const liste = document.getElementById("liste-projets-attente");
  if (!titre || !bouton || !liste) return;
  const projets = derniersProjetsEnAttente || [];
  titre.hidden = !projets.length;
  bouton.setAttribute("aria-expanded", projetsAttenteOuverts ? "true" : "false");
  // Le bouton se réécrit entier : chevron, libellé, compte.
  bouton.innerHTML = `<span class="chevron" aria-hidden="true">${projetsAttenteOuverts ? "▾" : "▸"}</span>Projets en attente <span class="compte">${projets.length}</span>`;
  liste.hidden = !projets.length || !projetsAttenteOuverts;
  liste.innerHTML = projets.map((nom) => `
      <li><button type="button" class="nom-projet-attente" data-projet-attente="${attribut(nom)}">${echapper(nom)}</button></li>`).join("");
}
document.getElementById("bouton-projets-attente").onclick = () => {
  projetsAttenteOuverts = !projetsAttenteOuverts;
  rendreProjetsEnAttente();
};
function chargerChantiersGauche() {
  // US-73 : la liste des chantiers est relue par chargerSessions() (qui met à
  // jour `derniereListeChantiers`) — le rendu se fait à partir de ce cache.
  return Promise.resolve(rendreChantiersEnCours());
}

// Le tiroir temporaire (phase 20, US-55) se ferme d'un geste — son bouton ✕ ou
// Échap — sans toucher la disposition : chacun de ses modules ouverts est
// refermé, et le tiroir disparaît avec le dernier. Le terminal se range comme
// les autres — par `rangerModule`, comme depuis son entrée : son flux est
// coupé, son shell reste vivant et l'écran se rejouera ; son propre « Fermer »
// tue le shell, lui (phase 15).
function fermerTiroir() {
  const tiroirs = document.getElementById("tiroirs");
  let ferme = false;
  for (const p of [...tiroirs.children]) {
    if (p.classList.contains("poignee") || p.classList.contains("tiroir-tete") || p.style.display === "none") continue;
    const module = MODULES.find((m) => m.element === p.id);
    if (module) rangerModule(module);
    else p.style.display = "none";
    ferme = true;
  }
  return ferme;
}
document.getElementById("fermer-tiroir").onclick = (e) => {
  // M7 : au téléphone, ‹ depuis la page d'un projet rend la liste d'où l'on
  // vient. Le clic s'arrête ici : au document, il la refermerait (« à côté »).
  const versLaListe = document.getElementById("page-projet").style.display === "block" && !pageProjetDepuisLeFil && matchMedia("(max-width: 899px)").matches;
  fermerTiroir();
  if (!versLaListe) return;
  if (e && e.stopPropagation) e.stopPropagation();
  tiroirConversations(true);
};
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  // Le menu Configuration et le tiroir des conversations gèrent leur propre Échap.
  if (!document.getElementById("menu-configuration").hidden) return;
  if (document.getElementById("panneau-gauche").classList.contains("ouvert-mobile")) return;
  // Échap tapé dans le terminal appartient au shell — y annuler une commande :
  // le tiroir ne se referme pas sous les mains de qui tape.
  if (e.target && e.target.closest && e.target.closest("#terminal")) return;
  if (fermerTiroir()) e.preventDefault();
});

// Sur téléphone : le tiroir des conversations, ouvert par ☰, fermé par Échap
// ou un clic à côté.
function tiroirConversations(ouvrir) {
  const gauche = document.getElementById("panneau-gauche");
  gauche.classList.toggle("ouvert-mobile", ouvrir);
  // Ouvert, il passe au-dessus du tiroir et reprend ses clics ; refermé sous un
  // tiroir plein écran, il redevient recouvert (T2 carnets).
  if (ouvrir) gauche.removeAttribute("inert");
  else if (document.getElementById("tiroirs").classList.contains("ouvert") && matchMedia("(max-width: 899px)").matches) gauche.setAttribute("inert", "");
  document.getElementById("bouton-conversations").setAttribute("aria-expanded", ouvrir ? "true" : "false");
}
document.getElementById("bouton-conversations").onclick = (e) => {
  if (e && e.stopPropagation) e.stopPropagation();
  tiroirConversations(!document.getElementById("panneau-gauche").classList.contains("ouvert-mobile"));
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.getElementById("panneau-gauche").classList.contains("ouvert-mobile")) {
    tiroirConversations(false);
    // Fermé au clavier, le focus revient au bouton qui l'avait ouvert : ☰,
    // ou l'onglet Conversations au téléphone (DESIGN §1 bis).
    boutonVisible("bouton-conversations", "onglet-conversations").focus();
  }
});
// « À côté » se juge sur le chemin du clic à son départ : un geste du tiroir
// qui redessine sa liste (le repli d'un projet, US-110) laisse une cible
// détachée, sans ancêtre — elle n'est pas pour autant à côté.
document.addEventListener("click", (e) => {
  const gauche = document.getElementById("panneau-gauche");
  if (!gauche.classList.contains("ouvert-mobile")) return;
  const chemin = typeof e.composedPath === "function" ? e.composedPath() : [];
  const dedans = chemin.length ? chemin.includes(gauche) : !!(e.target && e.target.closest && e.target.closest("#panneau-gauche"));
  if (!dedans) tiroirConversations(false);
});

document.getElementById("bouton-plus-session").onclick = () => {
  const bloc = document.getElementById("nouvelle-session");
  tiroirConversations(false);
  if (bloc.style.display !== "block") return document.getElementById("bouton-nouvelle").onclick();
  return undefined;
};

// US-69 (phase 24, tranche E4) : le bouton de rétraction du module Conversations.
document.getElementById("bouton-retracter-conversations").onclick = () => basculerConversations();

document.getElementById("panneau-gauche").addEventListener("click", (e) => {
  // US-73 : les gestes renommer/supprimer sont des boutons — traités en
  // premier, ils ne doivent pas déclencher l'ouverture du chantier.
  // US-87, M3 : l'icône d'un carnet ouvre sa lecture.
  const lire = e.target.closest ? e.target.closest("button[data-lire-carnet]") : null;
  if (lire) return lireCarnet(lire.dataset.lireCarnet);
  // US-106, M7 : un projet en attente ouvre sa page.
  const attente = e.target.closest ? e.target.closest("button[data-projet-attente]") : null;
  if (attente) return ouvrirPageProjet(attente.dataset.projetAttente);
  // O1 (US-111) : le réglage d'un projet en cours, sans déplier ses carnets.
  const regler = e.target.closest ? e.target.closest("button[data-regler-projet]") : null;
  if (regler) return ouvrirPageProjet(regler.dataset.reglerProjet, { equipe: true });
  const projet = e.target.closest ? e.target.closest("button[data-deplier-projet]") : null;
  if (projet) return basculerProjet(projet.dataset.deplierProjet);
  const geste = e.target.closest ? e.target.closest("button[data-renommer-session], button[data-supprimer-session]") : null;
  if (geste) {
    if (geste.dataset.renommerSession) return renommerSession(geste.dataset.renommerSession);
    return supprimerSession(geste.dataset.supprimerSession);
  }
  // US-73 : tout le bloc-nom est cliquable (titre, date, zone à droite) —
  // le clic est transmis au bouton principal, d'un chantier ou, depuis US-109,
  // d'une session.
  const bloc = e.target.closest ? e.target.closest(".bloc-nom") : null;
  if (bloc) {
    const b = bloc.querySelector("button.nom-conv");
    if (b) {
      tiroirConversations(false);
      if (b.dataset.ouvrirSession) return choisirSession(b.dataset.ouvrirSession);
      return ouvrirChantier(b.dataset.chantier);
    }
    return undefined;
  }
  // Le reste : les autres boutons du panneau (sessions sans chantier, etc.).
  const cible = e.target.closest ? e.target.closest("button") : null;
  if (!cible || !cible.dataset) return undefined;
  if (cible.dataset.ouvrirSession) { tiroirConversations(false); return choisirSession(cible.dataset.ouvrirSession); }
  if (cible.dataset.renommerSession) return renommerSession(cible.dataset.renommerSession);
  if (cible.dataset.supprimerSession) return supprimerSession(cible.dataset.supprimerSession);
  if (cible.dataset.chantier) { tiroirConversations(false); return ouvrirChantier(cible.dataset.chantier); }
  return undefined;
});

// Enquête du filet (2026-11-13) : la relecture de la disposition de la session
// peut revenir et s'appliquer avant que cette ligne ne cours (la charge décale
// l'ordre des scripts au démarrage) — le défaut écrasait alors la disposition
// affichée sans re-marquer le menu, et le bouton coché contredisait l'écran.
// La garde d'identité : cette ligne n'est l'amorçage du défaut que si aucune
// autre disposition n'a parlé depuis (l'identité — pas le contenu — distingue
// l'amorçage d'un retour au défaut qui, lui, passe par le serveur).
if (dispositionCourante === DISPOSITION_PAR_DEFAUT) appliquerDisposition(DISPOSITION_PAR_DEFAUT);
// Une disposition reçue avant `equipes.js` s'est interrompue à mi-chemin (réseau
// lent, CI de la #385) : tous les scripts sont là, elle se reprend.
if (dispositionCourante !== DISPOSITION_PAR_DEFAUT && dispositionPosee !== dispositionCourante) appliquerDisposition(dispositionCourante);
chargerChantiersGauche();

chargerSessions();

// --- La barre d'onglets du téléphone (DESIGN §1 bis, 2026-12-08) -----------
// Trois gestes, à portée du pouce : Fil, Conversations, Réglages. Les chantiers
// vivent dans Conversations (sessions et chantiers en cours, une seule liste —
// décision du 2026-12-08, qui garde celle du 2026-10-20 : pas de doublon).
// Elle ne crée aucun écran : elle ouvre ceux qui existent déjà (le panneau des
// conversations, la liste de Configuration), que le CSS du téléphone pose en
// plein écran. Le geste « retour » du téléphone referme l'écran ouvert et rend
// le fil ; le titre de la barre du haut ouvre la liste d'un toucher.
(() => {
  const barre = document.getElementById("barre-onglets");
  if (!barre) return;
  const gauche = document.getElementById("panneau-gauche");
  const tiroirs = document.getElementById("tiroirs");
  const menu = document.getElementById("menu-configuration");
  // Les écrans qu'on atteint depuis Conversations, et non depuis Réglages :
  // « Nouvelle session » s'ouvre du « + » de la liste (vu le 2026-12-10).
  const depuisConversations = ["chantiers", "carnet", "page-projet", "nouvelle-session"];
  const enTelephone = () => typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(max-width: 899px)").matches;

  // Le menu ⋯ de la saisie se ferme d'un clic à côté ; le clic d'un onglet
  // ne descend pas jusqu'au document, il faut donc le fermer ici.
  const fermerOptions = () => {
    const options = document.getElementById("menu-options");
    if (options && !options.hidden) {
      options.hidden = true;
      document.getElementById("bouton-options")?.setAttribute("aria-expanded", "false");
    }
  };
  const fermerMenus = () => {
    if (!menu.hidden) {
      menu.hidden = true;
      document.getElementById("bouton-configuration").setAttribute("aria-expanded", "false");
    }
    const apparence = document.getElementById("menu-apparence");
    if (apparence && !apparence.hidden) {
      apparence.hidden = true;
      document.getElementById("bouton-apparence")?.setAttribute("aria-expanded", "false");
    }
    fermerOptions();
  };
  // Le focus revient à l'onglet Fil après coup : le tiroir qui se referme le
  // rend d'abord à l'onglet qui l'avait ouvert.
  // Au téléphone seulement : au bureau, l'onglet n'est pas affiché.
  const focusAuFil = () => {
    if (!enTelephone()) return;
    setTimeout(() => {
      const onglet = document.getElementById("onglet-fil");
      if (onglet && typeof onglet.focus === "function") onglet.focus();
    }, 0);
  };
  // Revenir au fil : tout écran plein se referme.
  const allerAuFil = () => {
    fermerMenus();
    if (gauche.classList.contains("ouvert-mobile")) tiroirConversations(false);
    fermerTiroir();
  };
  const gestes = {
    fil: () => { allerAuFil(); focusAuFil(); },
    conversations: () => { fermerMenus(); tiroirConversations(true); },
    reglages: () => {
      // Depuis Apparence, l'onglet Réglages rend la liste.
      fermerMenus();
      if (gauche.classList.contains("ouvert-mobile")) tiroirConversations(false);
      fermerTiroir();
      if (menu.hidden) document.getElementById("bouton-configuration").click();
    },
  };
  barre.addEventListener("click", (e) => {
    const onglet = e.target.closest ? e.target.closest("button[data-onglet]") : null;
    if (!onglet) return;
    // Le clic ne descend pas jusqu'au document : il y fermerait aussitôt
    // l'écran qu'il vient d'ouvrir (« clic à côté »).
    e.stopPropagation();
    gestes[onglet.dataset.onglet]();
  });

  // L'onglet actif suit l'écran réellement ouvert, quel que soit le chemin
  // qui l'a ouvert (onglet, lien d'un chantier, Échap…).
  const ecranOuvert = () => {
    if (gauche.classList.contains("ouvert-mobile")) return "conversations";
    if (!menu.hidden) return "reglages";
    // Apparence est un écran des Réglages (2026-12-10).
    const apparence = document.getElementById("menu-apparence");
    if (apparence && !apparence.hidden) return "reglages";
    if (tiroirs.classList.contains("ouvert")) {
      const vu = (id) => { const e = document.getElementById(id); return !!e && getComputedStyle(e).display !== "none"; };
      return depuisConversations.some(vu) ? "conversations" : "reglages";
    }
    return "fil";
  };
  let dansHistorique = false;
  const accorder = () => {
    const actif = ecranOuvert();
    for (const b of barre.querySelectorAll("button[data-onglet]")) {
      if (b.dataset.onglet === actif) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
      if (b.getAttribute("aria-controls") !== null) b.setAttribute("aria-expanded", String(b.dataset.onglet === actif));
    }
    // Un écran plein ouvert au téléphone pose une entrée d'historique, une
    // seule : le geste « retour » la consomme et rend le fil.
    if (actif !== "fil" && enTelephone() && !dansHistorique && typeof history !== "undefined" && history.pushState) {
      history.pushState({ obsiaEcran: true }, "");
      dansHistorique = true;
    }
  };
  if (typeof window !== "undefined" && window.addEventListener) {
    window.addEventListener("popstate", (e) => {
      // On revient *sur* notre entrée (geste « avancer ») : on ne rouvre rien.
      // Si rien n'est ouvert, l'entrée est neutralisée, sans quoi le retour
      // suivant ne ferait que rebondir dessus.
      if (e.state && e.state.obsiaEcran) {
        if (ecranOuvert() === "fil") { history.replaceState(null, ""); dansHistorique = false; }
        else dansHistorique = true;
        return;
      }
      // On quitte une entrée qui n'est pas la nôtre (ancre, bureau) : rien à faire.
      if (!dansHistorique) return;
      dansHistorique = false;
      if (!enTelephone()) return;
      if (ecranOuvert() !== "fil") { allerAuFil(); focusAuFil(); }
      // Rien d'ouvert : l'entrée restait d'un écran refermé autrement (✕,
      // onglet Fil) ; le retour continue alors son chemin hors de la page.
      else history.back();
    });
  }
  // Le titre de la conversation (et « OBSIA » quand il n'y en a pas) ouvre la
  // liste d'un toucher, au téléphone seulement : au bureau, la liste est déjà là.
  // O1 (US-111) : quand la conversation a un projet, son nom ouvre la page du
  // projet, au téléphone comme au bureau ; l'onglet Conversations garde la liste.
  const etiquette = document.getElementById("projet-courant");
  const projetDuTitre = (el) => (el === etiquette && el.dataset && el.dataset.projet) || "";
  const parTitre = (e) => {
    const projet = projetDuTitre(e.currentTarget);
    if (!projet && !enTelephone()) return;
    if (e.type === "keydown" && e.key !== "Enter" && e.key !== " ") return;
    if (e.preventDefault) e.preventDefault();
    if (e.stopPropagation) e.stopPropagation();
    if (projet) { fermerMenus(); ouvrirPageProjet(projet, { equipe: true, depuisLeFil: true }); return; }
    gestes.conversations();
  };
  const titres = [document.getElementById("titre-app"), etiquette].filter(Boolean);
  for (const el of titres) {
    el.addEventListener("click", parTitre);
    el.addEventListener("keydown", parTitre);
  }
  // Au téléphone, le titre est un bouton : on l'atteint au clavier et un
  // lecteur d'écran le dit. Au bureau, seul le nom d'un projet en est un.
  const roleDesTitres = () => {
    for (const el of titres) {
      if (enTelephone() || projetDuTitre(el)) {
        el.setAttribute("role", "button");
        el.setAttribute("tabindex", "0");
        // L'étiquette reste celle de la page (« Projet : … ») : on dit le
        // geste à côté, sans la remplacer.
        el.setAttribute("aria-description", projetDuTitre(el) ? "Règle le projet" : "Ouvre les conversations");
      } else {
        el.removeAttribute("role");
        el.removeAttribute("tabindex");
        el.removeAttribute("aria-description");
      }
    }
  };
  roleDesTitres();
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    const telephone = window.matchMedia("(max-width: 899px)");
    if (telephone.addEventListener) telephone.addEventListener("change", roleDesTitres);
  }
  // Le projet change avec la conversation (`afficherProjet`).
  if (etiquette) new MutationObserver(roleDesTitres).observe(etiquette, { attributes: true, attributeFilter: ["data-projet"] });
  const observateur = new MutationObserver(accorder);
  observateur.observe(gauche, { attributes: true, attributeFilter: ["class"] });
  // La liste des Réglages et Apparence vivent toutes deux dans cette zone.
  observateur.observe(document.getElementById("zone-configuration") || menu, { attributes: true, subtree: true, attributeFilter: ["hidden"] });
  observateur.observe(tiroirs, { attributes: true, subtree: true, attributeFilter: ["class", "style"] });
  accorder();
})();

// Au téléphone, la saisie part sur une ligne et grandit en écrivant, jusqu'à
// son plafond (30 % de l'écran), puis défile (2026-12-10). Au bureau, elle
// garde ses trois lignes.
(() => {
  const champ = document.getElementById("instruction");
  if (!champ || typeof window === "undefined" || typeof window.matchMedia !== "function") return;
  const telephone = window.matchMedia("(max-width: 899px)");
  const ajuster = () => {
    if (!telephone.matches) { champ.style.height = ""; return; }
    // À zéro d'abord : `min-height` le retient à une ligne, et `scrollHeight`
    // dit alors la hauteur du texte seul, pas celle des trois lignes de `rows`.
    champ.style.height = "0px";
    const bord = champ.offsetHeight - champ.clientHeight;
    champ.style.height = `${champ.scrollHeight + bord}px`;
  };
  champ.addEventListener("input", ajuster);
  if (telephone.addEventListener) telephone.addEventListener("change", ajuster);
  ajuster();
})();

// Sans jeton (DESIGN §1 bis, étape 4, 2026-12-09) : la page le dit et propose
// d'appairer cet appareil. On ne garde du texte collé **que le jeton**, et
// seulement une fois que **le serveur l'a accepté** : un collage faux ou
// tronqué rangé tel quel cachait le panneau et enfermait l'application
// installée (relecture 2026-12-09). La page ne suit jamais l'adresse collée :
// elle recharge sa propre racine.
(() => {
  const bloc = document.getElementById("sans-jeton");
  if (!bloc) return;
  const champ = document.getElementById("lien-appairage");
  const aide = document.getElementById("aide-appairage");
  const raison = document.getElementById("raison-appairage");
  const montrer = (texte) => {
    bloc.hidden = false;
    if (texte) { raison.textContent = texte; raison.hidden = false; }
  };
  // Le serveur accepte-t-il ce jeton ? Une lecture légère qui l'exige.
  const accepte = async (candidat) => {
    const rep = await fetch("/sessions", { headers: { "Authorization": "Bearer " + candidat } });
    if (rep.status === 401) return false;
    if (!rep.ok) throw new Error(`le serveur a répondu ${rep.status}`);
    return true;
  };
  if (!jeton) montrer("");
  else {
    // Un jeton rangé que le serveur refuse (jeton changé, collage d'avant) :
    // on l'oublie et on redemande l'appairage, sans quoi l'application
    // installée n'aurait plus aucune issue.
    accepte(jeton).then((ok) => {
      if (ok) return;
      localStorage.removeItem("obsia_ui_token");
      montrer("Le jeton gardé sur cet appareil n'est plus accepté par ce serveur : il a peut-être changé.");
    }).catch(() => {});
  }
  const dire = (texte) => {
    // Vider puis réécrire : un même message redit après un second échec est
    // annoncé de nouveau par le lecteur d'écran.
    aide.textContent = "";
    champ.setAttribute("aria-invalid", texte ? "true" : "false");
    setTimeout(() => { aide.textContent = texte; }, 30);
    if (texte && typeof champ.focus === "function") champ.focus();
  };
  document.getElementById("form-appairage").addEventListener("submit", async (e) => {
    if (e.preventDefault) e.preventDefault();
    const colle = champ.value.trim();
    // Le jeton d'un lien (ou de « token=… » seul), sinon le texte entier, s'il
    // n'a ni espace ni adresse.
    const dansLien = /(?:^|[?&#\s])token=([^&#\s]+)/.exec(colle);
    let candidat = "";
    try { candidat = dansLien ? decodeURIComponent(dansLien[1]) : (/^\S+$/.test(colle) && !colle.includes("://") ? colle : ""); }
    catch { candidat = ""; }
    if (!candidat) { dire("Ce texte ne porte pas de jeton : collez le lien affiché par Réglages → Appairer."); return; }
    let ok;
    try { ok = await accepte(candidat); }
    catch (err) { dire(`Impossible de vérifier ce jeton (${err.message}) : réessayez.`); return; }
    if (!ok) { dire("Ce jeton est refusé par ce serveur : il est peut-être incomplet. Recopiez le lien en entier."); return; }
    dire("");
    localStorage.setItem("obsia_ui_token", candidat);
    location.replace("/");
  });
})();
