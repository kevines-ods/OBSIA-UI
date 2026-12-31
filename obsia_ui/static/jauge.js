// --- la jauge et le seuil (US-25, US-26, US-34 ; critères 11 et 14) ---------
// Le **compte** vient du serveur (`usage_contexte`) : c'est lui qui sait ce que la
// session porte, et il le recalcule à chaque lecture plutôt que de le ranger. Le
// **seuil**, lui, ne quitte jamais cet appareil : c'est une décision de la personne
// devant l'écran, pas de la machine qui héberge la session.
const CLE_SEUIL = "obsia.seuil";
// Le mode simple est supprimé (phase 20, tranche A) : la clé qu'il rangeait sur
// l'appareil est effacée au chargement, pour qu'aucun reste ne survive.
try { localStorage.removeItem("obsia.mode"); } catch (_) { /* rien à effacer */ }
// Le fil qu'on rouvre : le dernier ouvert. Rangé sur l'appareil — c'est une
// commodité de cet appareil, pas une donnée du coffre (docs/DESIGN.md §10).
const CLE_SESSION = "obsia.session";
// À partir de quelle part du seuil on prévient. Prévenir *à* la limite serait
// prévenir trop tard : le critère 11 demande l'alerte **avant**.
const PART_DE_L_ALERTE = 0.8;

function sessionMemorisee() {
  try {
    return localStorage.getItem(CLE_SESSION);
  } catch (_) {
    return null;
  }
}

function memoriserSession(id) {
  try {
    if (id) localStorage.setItem(CLE_SESSION, id);
    else localStorage.removeItem(CLE_SESSION);
  } catch (_) { /* tant pis : on rouvrira le premier fil */ }
}


// Le seuil se compte en **tokens** (2026-12-06). Un seuil rangé avant, en
// caractères et sans marque d'unité, est converti une fois (÷ 4), au chargement.
const CLE_UNITE_SEUIL = "obsia.seuil.unite";
const CARACTERES_PAR_TOKEN = 4;
try {
  const ancien = localStorage.getItem(CLE_SEUIL);
  if (ancien !== null && ancien !== "" && localStorage.getItem(CLE_UNITE_SEUIL) !== "tokens") {
    const n = Number(ancien);
    if (Number.isFinite(n) && n > 0) {
      localStorage.setItem(CLE_SEUIL, String(Math.max(1, Math.floor(n / CARACTERES_PAR_TOKEN))));
    }
    localStorage.setItem(CLE_UNITE_SEUIL, "tokens");
  }
} catch (_) { /* un stockage refusé n'a rien à convertir */ }

function seuilFixe() {
  try {
    const brut = localStorage.getItem(CLE_SEUIL);
    if (brut === null || brut === "") return null;
    const n = Number(brut);
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : null;
  } catch (_) {
    return null; // un stockage refusé ne fait pas un seuil
  }
}

function rangerSeuil(valeur) {
  try {
    if (valeur === null) localStorage.removeItem(CLE_SEUIL);
    else {
      localStorage.setItem(CLE_SEUIL, String(valeur));
      localStorage.setItem(CLE_UNITE_SEUIL, "tokens");
    }
  } catch (_) { /* tant pis pour la persistance : le reste de l'écran tient */ }
}

// « 12 340 » — l'espace fine insécable sépare les milliers sans couper la lecture.
function grouper(n) {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
}

// Ce que la jauge compte (2026-12-04) : les **tokens** rapportés par le
// fournisseur quand il y en a, sinon une estimation (caractères ÷ 4), marquée
// « ≈ ». La limite : la fenêtre du modèle quand le fournisseur la donne —
// propre à chaque modèle —, sinon le seuil fixé sur cet appareil, en tokens.
// Sans aucune des deux, le compte seul.
function mesureDuContexte(usage) {
  if (!usage) return null;
  const tokens = Number.isInteger(usage.tokens) && usage.tokens >= 0;
  if (!tokens && (usage.caracteres === null || usage.caracteres === undefined)) return null;
  const valeur = tokens ? usage.tokens : Math.round(usage.caracteres / CARACTERES_PAR_TOKEN);
  const fenetre = tokens && Number.isInteger(usage.fenetre) && usage.fenetre > 0 ? usage.fenetre : null;
  const seuil = seuilFixe();
  return {
    valeur,
    unite: "tokens",
    estime: !tokens,
    limite: fenetre || seuil,
    nomLimite: fenetre ? "la fenêtre du modèle" : "le seuil fixé",
  };
}

// Un compte inconnu (`null`) ne se remplace pas par un zéro : un zéro se lirait
// « contexte vide » et n'avertirait jamais. On dit qu'on ne sait pas.
function afficherJauge(usage) {
  const jauge = document.getElementById("jauge");
  if (!jauge) return;
  afficherJaugeTexte(jauge, usage);
  // Le menu « + » du téléphone reprend le même texte (2026-12-10).
  const menu = document.getElementById("jauge-menu");
  // 2026-12-13 : la ligne dit déjà « Contexte » ; sa valeur commence à « ≈ ».
  if (menu) menu.textContent = (jauge.textContent || "").replace(/^\s*contexte\s*/i, "").trim();
  afficherJaugeFine(mesureDuContexte(usage));
}

// La fine jauge colorée au-dessus de la saisie, au téléphone (2026-12-10) :
// la part de la limite, en couleur — accent, puis avertissement dès
// l'alerte, puis erreur une fois la limite atteinte. Sans limite connue,
// elle se cache : un trait vide se lirait « contexte vide ».
function afficherJaugeFine(mesure) {
  const fine = document.getElementById("jauge-fine");
  if (!fine) return;
  if (!mesure || mesure.limite === null) { fine.hidden = true; return; }
  const part = mesure.valeur / mesure.limite;
  fine.hidden = false;
  if (fine.dataset) fine.dataset.niveau = part >= 1 ? "atteint" : part >= PART_DE_L_ALERTE ? "alerte" : "normal";
  const remplie = typeof fine.querySelector === "function" ? fine.querySelector(".jauge-fine-remplie") : null;
  if (remplie && remplie.style) remplie.style.width = `${Math.min(100, Math.max(0, Math.round(part * 100)))}%`;
  fine.title = `Contexte : ${mesure.estime ? "≈ " : ""}${Math.round(part * 100)} % de ${mesure.nomLimite}`;
}

function afficherJaugeTexte(jauge, usage) {
  const mesure = mesureDuContexte(usage);
  if (!mesure) {
    jauge.innerHTML = `<span class="aide">contexte</span> <span class="part">—</span>`;
    return;
  }
  const suffixe = " tokens";
  const environ = mesure.estime ? "≈ " : "";
  if (mesure.limite === null) {
    // « elle existe sans que l'utilisateur ait fixé de seuil, et n'avertit de rien »
    // (critère 14) : le nombre, pas de pourcentage qu'on ne saurait pas calculer.
    jauge.innerHTML = `<span class="aide">contexte</span> <span class="part">${environ}${grouper(mesure.valeur)}${suffixe}</span>`;
    return;
  }
  const part = mesure.valeur / mesure.limite;
  const pleines = Math.min(5, Math.round(part * 5));
  const barre = "▓".repeat(pleines) + "░".repeat(5 - pleines);
  jauge.innerHTML = `<span class="aide">contexte</span> `
    + `<span class="barre" aria-hidden="true">${barre}</span> `
    + `<span class="part" title="${environ}${grouper(mesure.valeur)} tokens sur ${grouper(mesure.limite)}">${environ}${Math.round(part * 100)} %</span>`;
}

// L'alerte vit **dans le fil** : c'est un fait de la session, pas un ornement du
// cadre. Sans limite connue elle n'existe pas — et ce n'est pas un oubli, c'est le
// cadrage : « tant qu'aucun seuil n'est fixé, aucune alerte n'a lieu » ; la
// fenêtre rapportée par le modèle est une limite connue.
// Elle ne promet rien : elle constate un compte, elle ne commande pas de geste.
// O3b (US-114) : passé le seuil du projet, elle dit aussi ce qui va se passer.
function alerteDeContexte(usage) {
  const mesure = mesureDuContexte(usage);
  if (!mesure || mesure.limite === null) return "";
  const projet = !mesure.estime && usage.fenetre && usage.seuil_projet
    && mesure.valeur * 100 >= usage.seuil_projet * usage.fenetre;
  if (!projet && mesure.valeur < mesure.limite * PART_DE_L_ALERTE) return "";
  const depasse = mesure.valeur >= mesure.limite;
  const tete = projet
    ? `Le contexte a passé le seuil du projet (${usage.seuil_projet} %). L'agent repartira en session neuve à la fin d'un tour, dès que le dernier commit de son carnet, fait après ce passage, portera « Étape en cours ».`
    : depasse
    ? `Le contexte a atteint ${mesure.nomLimite}.`
    : `Le contexte approche ${mesure.nomLimite === "le seuil fixé" ? "du seuil fixé" : "de la fenêtre du modèle"}.`;
  return `<div class="alerte-contexte" id="alerte-contexte" role="status">`
    + `<p>${tete}</p>`
    + `<p class="compte">${mesure.estime ? "environ " : ""}${grouper(mesure.valeur)} tokens sur ${mesure.nomLimite === "le seuil fixé" ? "un seuil" : "une fenêtre"} de ${grouper(mesure.limite)}.</p>`
    + `</div>`;
}

// Le seuil se fixe à la main, ou s'efface à la main. Aucun seuil par défaut : une
// valeur inventée alerterait pour une limite que personne n'a choisie.
document.getElementById("bouton-seuil").addEventListener("click", () => {
  const champ = document.getElementById("seuil");
  const brut = (champ.value || "").trim();
  if (brut === "") {
    rangerSeuil(null);
  } else {
    const n = Number(brut);
    if (Number.isFinite(n) && n > 0) rangerSeuil(Math.floor(n));
  }
  const seuil = seuilFixe();
  champ.value = seuil === null ? "" : String(seuil);
  if (dernierEtat) rendreTache(dernierEtat);
});

// Réinitialiser le contexte (phase 12, US-27, critère 11) : le fil s'efface, la
// session reste — même identifiant, même agent, même chantier, mêmes droits ; seul
// le contexte repart de zéro. Depuis la phase 19 (retour n°11), une question est
// posée avant : le bouton est devenu une petite icône, et un appui malencontreux
// effaçait le fil. Un refus du serveur — un tour tourne encore — n'est pas avalé :
// `appel` lève, et la zone de refus le dit.
document.getElementById("bouton-reinitialiser").onclick = () => {
  if (!idSessionCourante) return;
  if (!confirm("Êtes-vous sûr de vouloir réinitialiser le contexte ?")) return;
  return tenter(async () => {
    await appel("POST", `/sessions/${idSessionCourante}/reinitialisation`);
    oublierPlis(idSessionCourante);
    await rafraichir();
  });
};

// Le même geste depuis le menu « + » du téléphone (2026-12-10) : même
// question avant d'agir, même route.
document.getElementById("bouton-reinitialiser-menu").onclick = () => {
  const menu = document.getElementById("menu-options");
  if (menu && !menu.hidden) {
    menu.hidden = true;
    document.getElementById("bouton-options")?.setAttribute("aria-expanded", "false");
  }
  return document.getElementById("bouton-reinitialiser").onclick();
};

// Le seuil rangé se relit dans le champ : ce qui est affiché est ce qui s'applique.
const seuilRanger = seuilFixe();
if (seuilRanger !== null) document.getElementById("seuil").value = String(seuilRanger);

// --- les bornes de sortie (tranche 2b du carnet bornes) ---------------------
// Contrairement au seuil, ce réglage vit **côté serveur** (`bornes.json`, dans
// le dossier de données) : il vaut pour tout le service, et prend effet au
// tour suivant — jamais au milieu d'un tour. Ce que l'écran affiche est ce que
// le serveur vient de dire, jamais ce qu'on a tapé en dernier.
function afficherBornes(reglage) {
  if (!reglage) return;
  const choix = document.getElementById("choix-bornes");
  const regle = reglage.source === "fichier";
  choix.value = reglage.niveau || "";
  // « défaut » ne se choisit que tant qu'aucun réglage n'existe : le serveur
  // n'a pas de route qui l'efface, et un choix qui ne ferait rien mentirait.
  choix.querySelector('option[value=""]').disabled = regle;
  document.getElementById("bornes-personnalise").hidden = reglage.niveau !== "personnalise";
  if (reglage.niveau === "personnalise") {
    document.getElementById("bornes-mcp").value = reglage.mcp;
    document.getElementById("bornes-sous-agent").value = reglage.sous_agent;
  }
  document.getElementById("bornes-valeurs").textContent =
    `${grouper(reglage.mcp)} / ${grouper(reglage.sous_agent)}`;
  document.getElementById("reglage-bornes").title =
    `Bornes de sortie : résultats MCP ${grouper(reglage.mcp)}, comptes rendus `
    + `de sous-agent ${grouper(reglage.sous_agent)} (${regle ? "réglé" : "défaut"}) `
    + `— effectif au tour suivant.`;
}

function relireBornes() {
  // Un écran sans réglage tient : la jauge et le fil n'attendent pas les bornes.
  return appel("GET", "/bornes").then(afficherBornes).catch(() => { /* la barre reste */ });
}

document.getElementById("choix-bornes").addEventListener("change", () => {
  const niveau = document.getElementById("choix-bornes").value;
  document.getElementById("bornes-personnalise").hidden = niveau !== "personnalise";
  if (!niveau) return relireBornes();
  tenter(async () => {
    afficherBornes(await appel("POST", "/bornes", { niveau }));
  });
});

// Personnalisé : les deux bornes se tapent, puis « Fixer ». Le serveur valide
// la plage (1 000 – 64 000) et refuse le reste en le disant.
document.getElementById("bouton-bornes").addEventListener("click", () => {
  const mcp = Number(document.getElementById("bornes-mcp").value);
  const sousAgent = Number(document.getElementById("bornes-sous-agent").value);
  tenter(async () => {
    afficherBornes(await appel("POST", "/bornes", {
      niveau: "personnalise",
      mcp: Math.floor(mcp),
      sous_agent: Math.floor(sousAgent),
    }));
  });
});

relireBornes();

// `aucuneSession` distingue deux situations que la même phrase servait à tort :
// il n'y a **aucune** session (US-6, l'état vide prévu), ou il y a une session
// ouverte qui n'a simplement pas encore de tour. Dans le second cas, dire
// « Aucune session en cours » est faux — et c'est exactement ce qu'on lisait après
// un envoi refusé, quand rien n'avait été créé.
// US-77 : l'étiquette du projet dans la barre du haut. Une conversation d'avant
// la phase 27 n'a pas de `projet` rangé : le dossier de son carnet le dit.
function afficherProjet(etat) {
  const etiquette = document.getElementById("projet-courant");
  const projet = etat && (etat.projet || (etat.chantier ? dossierDeCarnet(etat.chantier).split("/").pop() : ""));
  // US-85 : l'étiquette est le seul repère de la conversation ouverte dans la
  // barre — le projet, suivi du nom de la conversation s'il en diffère ; sans
  // projet, le nom seul.
  const listee = etat && derniereListeSessions.find((s) => s.id === etat.id);
  const nom = (listee && listee.nom) || (etat && etat.nom) || "";
  // Le nom n'est ajouté que s'il dit quelque chose de plus que le projet : ni
  // le projet lui-même, ni le nom automatique « agent — jj/mm hh:mm ».
  const automatique = etat && nom.startsWith(`${etat.agent} — `);
  const parle = nom && nom !== projet && !automatique;
  // Sans projet, seul un nom choisi s'affiche (relecture PR #103, FAIBLE 2).
  const texte = projet ? (parle ? `${projet} · ${nom}` : projet) : (parle ? nom : "");
  etiquette.hidden = !texte;
  // O1 (US-111) : le dossier du projet — la page qu'ouvre l'étiquette.
  const dossier = etat ? (etat.chantier ? projetDeCarnet(etat.chantier) : etat.projet || "") : "";
  if (etiquette.dataset && (etiquette.dataset.projet || "") !== dossier) {
    if (dossier) etiquette.dataset.projet = dossier; else delete etiquette.dataset.projet;
  }
  etiquette.textContent = texte;
  const dit = projet ? `Projet : ${projet}${parle ? ` — conversation : ${nom}` : ""}` : (texte ? `Conversation : ${nom}` : "");
  if (dit) etiquette.setAttribute("aria-label", dit); else etiquette.removeAttribute("aria-label");
  etiquette.title = dit;
}

function rendreTache(etat, aucuneSession = false) {
  suivreArret(aucuneSession ? null : etat);
  sessionRendue = (etat && etat.id) || "";
  const zone = document.getElementById("tache");
  // Ce que le fil rendu contient, pour que « Écouter » retrouve le texte du
  // tour par son index sans le recopier dans le HTML.
  dernierFil = etat;
  afficherProjet(aucuneSession ? null : etat);
  // La jauge est rafraîchie à chaque rendu, et recalculée depuis ce que le serveur
  // vient de dire : elle ne peut pas afficher un compte plus vieux que l'écran.
  afficherJauge(etat.usage_contexte);
  // L'alerte du seuil, elle, entre dans le fil.
  const alerteContexte = alerteDeContexte(etat.usage_contexte) + mentionDeVersion(etat);
  if (!etat.tours || etat.tours.length === 0) {
    const vide = aucuneSession
      ? "Aucune session en cours. Démarrez-en une pour voir son état ici."
      : `Session ouverte — aucun tour pour l'instant. Écrivez ce que vous voulez `
        + `confier à <strong>${echapper(etat.agent)}</strong> : ça s'affichera ici.`
        // US-81 : sans version, la conversation part sur le modèle annoncé par
        // le serveur — on dit comment en choisir un.
        + (!etat.version_id
          ? `<br>Aucune version de <strong>${echapper(etat.agent)}</strong> n'est disponible : créez-en une au panneau Agents (${typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(max-width: 899px)").matches ? "onglet Réglages" : "menu Configuration"}) pour choisir son outil et son modèle.`
          : "");
    // L'icône d'OBSIA accueille le fil vide (2026-12-10).
    zone.innerHTML = alerteContexte + `<div class="panel"><div class="etat-vide"><img class="logo-accueil" src="./icone.svg" alt="" width="64" height="64" aria-hidden="true">${vide}</div></div>`;
    return;
  }
  // tous les tours, dans l'ordre (US-9) — une session à un seul tour
  // produit exactement le même rendu qu'avant (une seule itération)
  zone.innerHTML = alerteContexte + etat.tours.map((tour, index) => rendreTour(tour, index, etat.agent)).join("");
}

// délégation d'évènements : les boutons Accepter/Refuser se recréent à
// chaque rendu (potentiellement plusieurs par écran, un par tour), donc
// un seul écouteur ici plutôt que d'en reposer un par bouton à chaque fois.
// La décision part avec l'IDENTIFIANT de la demande, pas un index de tour :
// avec plusieurs tours en parallèle, un index désignerait le mauvais.
document.getElementById("tache").addEventListener("change", (e) => {
  // Depuis la décision du 2026-11-14, le niveau de la version est l'unique
  // réglage de permission : plus de radio « lecture seule / écriture validée ».
  const relance = e.target.closest("[data-relancer-version]");
  if (relance && relance.dataset.relancerVersion) {
    // R3 : la carte redit ce que peut la version qui reprendrait le ticket.
    choixRelance[relance.dataset.relancerVersion] = relance.value;
    if (dernierEtat) rendreTache(dernierEtat);
    return;
  }
  const choix = e.target.closest("[data-sous-agent-version]");
  if (!choix || !choix.dataset.sousAgentVersion) return;
  const id = choix.dataset.sousAgentVersion;
  choixSousAgent[id] = choix.value;
  if (dernierEtat) rendreTache(dernierEtat);
});

// Le presse-papiers moderne d'abord ; sur une adresse http du réseau privé, où
// il n'existe pas, la sélection d'un champ caché et l'ordre de copie.
function copierCode(texte) {
  return copieParApi(texte).then((ok) => {
    if (ok) return true;
    if (typeof document.execCommand !== "function" || typeof document.createElement !== "function") return false;
    try {
      const zone = document.createElement("textarea");
      zone.value = texte;
      zone.setAttribute("readonly", "");
      zone.style.position = "fixed";
      zone.style.opacity = "0";
      document.body.appendChild(zone);
      zone.select();
      const fait = document.execCommand("copy") === true;
      zone.remove();
      return fait;
    } catch (erreur) {
      return false;
    }
  });
}

document.getElementById("tache").addEventListener("click", (e) => {
  // Le résumé d'un pli, et seulement le sien : un clic dans le corps ne
  // bascule rien.
  const pli = e.target.closest("details[data-pli]");
  const resume = e.target.closest("summary");
  if (pli && resume && resume.parentElement === pli) return basculerPli(pli);
  // 2026-12-11 : « Copier » d'un bloc de code — la commande telle quelle, sans
  // l'invite `$ ` qu'un agent met parfois devant chaque ligne.
  const copier = e.target.closest("[data-copier-code]");
  if (copier && copier.dataset && copier.dataset.copierCode) {
    const bloc = copier.closest(".bloc-code");
    const code = bloc && bloc.querySelector("code");
    let texte = code ? code.textContent : "";
    const lignes = texte.split("\n");
    if (lignes.every((l) => !l.trim() || /^\$ /.test(l))) texte = lignes.map((l) => l.replace(/^\$ /, "")).join("\n");
    copierCode(texte).then((ok) => {
      copier.textContent = ok ? "Copié ✓" : "Copie impossible";
      setTimeout(() => { copier.textContent = "Copier"; }, 1800);
    });
    return;
  }
  // 2026-12-11 : un choix proposé par l'agent va dans la zone de saisie, sans
  // partir : la personne relit, complète au besoin, et envoie.
  const choix = e.target.closest("[data-choix]");
  if (choix && choix.dataset && choix.dataset.choix !== undefined) {
    const champ = document.getElementById("instruction");
    champ.value = choix.dataset.choix;
    if (typeof Event === "function") champ.dispatchEvent(new Event("input"));
    if (typeof champ.focus === "function") champ.focus();
    return;
  }
  // T3b : la personne tranche une écriture proposée. Ce bouton-là ne porte pas
  // `data-sous-agent` : il ne décide pas de la délégation, il répond à une
  // question du sous-agent — deux gestes, deux routes.
  const ecriture = e.target.closest("[data-ecriture-cle]");
  if (ecriture && ecriture.dataset.ecritureCle) {
    const carte = ecriture.dataset.ecritureCarte;
    const cle = ecriture.dataset.ecritureCle;
    const accorde = ecriture.dataset.ecritureAccord === "1";
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${carte}/ecritures/${cle}`, { accorde });
      await rafraichir();
    });
    return;
  }
  // Réveil général : trancher ou arrêter une commande longue. Le fil se relit même
  // sur un refus : la commande a pu finir juste avant le clic.
  const longue = e.target.closest("[data-commande-longue]");
  if (longue && longue.dataset && longue.dataset.commandeLongue) {
    const { commandeLongue: id, geste } = longue.dataset;
    longue.disabled = true;
    tenter(async () => {
      try {
        await (geste === "arreter"
          ? appel("POST", `/sessions/${idSessionCourante}/commande-longue/${id}/arret`, {})
          : appel("POST", `/sessions/${idSessionCourante}/commande-longue/${id}`, { accorde: geste === "accepter" }));
      } finally {
        await rafraichir();
      }
    });
    return;
  }
  const sous = e.target.closest("[data-sous-agent]");
  if (sous && sous.dataset.sousAgent) {
    const id = sous.dataset.sousAgent;
    const geste = sous.dataset.geste;
    tenter(async () => {
      if (geste === "arreter") {
        await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${id}/arret`, {});
      } else {
        const corps = { decision: geste };
        if (choixSousAgent[id]) corps.version = choixSousAgent[id];
        // Décision 2026-11-14 : la décision ne porte plus de choix d'écriture —
        // le **niveau** de la version choisie dit seul le droit du sous-agent.
        await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${id}`, corps);
      }
      await rafraichir();
    });
    return;
  }
  // R3 (quotas et relais) : relancer un sous-agent à sa limite sur une autre
  // version. Le bouton se désactive au premier clic ; un second est refusé (409).
  // Le fil est relu dans tous les cas : un refus qui ne publie rien rend la main.
  const relance = e.target.closest("[data-relancer-sous-agent]");
  if (relance && relance.dataset && relance.dataset.relancerSousAgent) {
    const carte = relance.dataset.relancerSousAgent;
    const bloc = relance.closest(".relayer-tour");
    const version = ((bloc && bloc.querySelector("[data-relancer-version]")) || {}).value;
    if (!version || relance.disabled) return;
    for (const b of (bloc ? bloc.querySelectorAll("button, select") : [])) b.disabled = true;
    const id = idSessionCourante;
    tenter(async () => {
      try {
        await appel("POST", `/sessions/${id}/sous-agent/${encodeURIComponent(carte)}/relance`, { version });
      } finally {
        await rafraichir();
      }
    });
    return;
  }
  // R1 (quotas et relais) : relayer le dernier tour en erreur, puis renvoyer
  // sa demande — deux gestes du serveur pour un clic de la personne. Les
  // boutons se désactivent au premier clic. Le tour vu est envoyé : un écran
  // en retard sur la conversation est refusé (409) au lieu de rejouer une
  // demande déjà traitée. Le fil est relu dans tous les cas.
  const relayer = e.target.closest("[data-relayer]");
  if (relayer && relayer.dataset && relayer.dataset.relayer) {
    const tour = dernierEtat && (dernierEtat.tours || [])[Number(relayer.dataset.relayerTour)];
    const bloc = relayer.closest(".relayer-tour");
    const version = relayer.dataset.relayer === "meme"
      ? dernierEtat && dernierEtat.version_id
      : ((bloc && bloc.querySelector("[data-relayer-version]")) || {}).value;
    if (!tour || !version || relayer.disabled) return;
    for (const b of (bloc ? bloc.querySelectorAll("button, select") : [])) b.disabled = true;
    const id = idSessionCourante;
    tenter(async () => {
      try {
        await appel("POST", `/sessions/${id}/relais`, { version, tour: tour.id });
        await appel("POST", `/sessions/${id}/tours`, { instruction: String(tour.instruction || "") });
      } finally {
        await rafraichir();
      }
    });
    return;
  }
  // 2026-11-19 : « Reprendre » un tour coupé par un redémarrage — un tour
  // neuf, sur la même demande, que la personne a décidé.
  const reprise = e.target.closest("[data-reprendre-tour]");
  if (reprise && reprise.dataset && reprise.dataset.reprendreTour !== undefined) {
    const tour = dernierEtat && (dernierEtat.tours || [])[Number(reprise.dataset.reprendreTour)];
    if (!tour) return;
    reprise.disabled = true;
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/tours`, { instruction: instructionDeReprise(tour) });
      await rafraichir();
    });
    return;
  }
  // H5 : « continuer » après le plafond — un tour neuf ; la réponse du tour
  // arrêté (liste des appels faits) est dans l'historique du modèle.
  const continuer = e.target.closest("[data-continuer-harnais]");
  if (continuer && continuer.dataset && continuer.dataset.continuerHarnais) {
    continuer.disabled = true;
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/tours`, {
        instruction: "Continue là où tu t'es arrêté : la garde d'outils du tour précédent (plafond ou boucle) l'avait arrêté. Ne répète pas le même appel.",
      });
      await rafraichir();
    });
    return;
  }
  // H4 : arrêter la commande du harnais — le tour continue, le modèle
  // apprend que la personne l'a arrêtée.
  const arretCommande = e.target.closest("[data-arreter-commande]");
  if (arretCommande && arretCommande.dataset && arretCommande.dataset.arreterCommande) {
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/arret-commande`, {});
      await rafraichir();
    });
    return;
  }
  const bouton = e.target.closest("[data-decision]");
  if (bouton) {
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/permission`, {
        id: bouton.dataset.permission,
        accepte: bouton.dataset.decision === "accepter",
      });
      await rafraichir();
    });
    return;
  }
  // « Écouter » (phase 16) passe par **ce** routeur, pas par un second
  // écouteur : la liste des tours est reconstruite à chaque rendu, et deux
  // écouteurs sur la même zone finiraient par se contredire.
  const ecoute = e.target.closest("[data-ecouter]");
  if (ecoute) ecouter(Number(ecoute.dataset.ecouter));
  // T2 du courrier : la personne tranche l'envoi d'un message. La carte
  // n'envoie rien elle-même — elle dit la décision et le tour, le serveur relit
  // le bloc et pose le `de:` depuis la conversation. Ce geste arrive **en
  // dernier**, après tous ceux d'avant : chaque bouton ne porte qu'un attribut
  // de geste, et l'ordre établi du routeur ne bouge pas pour une carte de plus.
  const envoi = e.target.closest("[data-courrier-decision]");
  if (envoi) {
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/courrier`, {
        tour: envoi.dataset.courrierTour,
        decision: envoi.dataset.courrierDecision,
      });
      await rafraichir();
    });
  }
  // Une tâche planifiée proposée : deux accords, sur la même route. Relue même sur un refus.
  const tache = e.target.closest("[data-tache-decision]");
  if (tache) {
    tenter(async () => {
      try {
        await appel("POST", `/sessions/${idSessionCourante}/tache`, {
          tour: tache.dataset.tacheTour,
          decision: tache.dataset.tacheDecision,
        });
      } finally {
        await rafraichir();
      }
    });
  }
  // T3b du courrier : la personne traite un message qu'elle a reçu. Le geste
  // n'envoie que le tour et le nom ; le serveur vérifie que ce tour a bien reçu
  // ce message, puis pose `traité:` et range le fichier (§7.4). Un refus (déjà
  // traité, nom absent de la boîte, archive occupée) remonte comme les autres :
  // la bannière dit la phrase du serveur, et la carte ne prétend rien.
  // T3 de la carte réseau : autoriser une fois, ou refuser, une destination.
  const reseau = e.target.closest("[data-reseau-decision]");
  if (reseau) {
    tenter(async () => {
      // Relu même sur un refus (409 « expirée », « déjà tranchée ») : la
      // carte doit perdre ses boutons et dire son état (relecture de #293).
      try {
        await appel("POST", `/sessions/${idSessionCourante}/carte-reseau`, {
          tour: reseau.dataset.reseauTour,
          carte: reseau.dataset.reseauCarte,
          decision: reseau.dataset.reseauDecision,
        });
      } finally {
        await rafraichir();
      }
    });
  }
  const traite = e.target.closest("[data-courrier-traite]");
  if (traite) {
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/courrier-traite`, {
        tour: traite.dataset.courrierTour,
        nom: traite.dataset.courrierTraite,
      });
      await rafraichir();
    });
  }
});

