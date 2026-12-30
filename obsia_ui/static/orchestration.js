// O4a (US-123) : l'interrupteur de l'orchestration, une entrée du menu
// Configuration. Un vrai interrupteur, pas un panneau : un toucher suffit, le
// menu reste ouvert et le dit. Il se relit à chaque ouverture du menu, un autre
// appareil a pu le changer.
const boutonOrchestration = document.createElement("button");
boutonOrchestration.id = "bouton-orchestration";
boutonOrchestration.type = "button";
boutonOrchestration.setAttribute("role", "switch");
document.getElementById("groupe-reglages").appendChild(boutonOrchestration);
// `null` : pas encore lue, ou illisible par le réseau. On ne prétend alors rien.
let orchestrationConnue = null;
let demandeOrchestration = null;
let ecritureOrchestration = false;

function montrerOrchestration({ active, erreur }) {
  orchestrationConnue = active;
  boutonOrchestration.setAttribute("aria-checked", String(active));
  boutonOrchestration.removeAttribute("aria-disabled");
  // Le nom reste fixe : l'état est dit par `aria-checked`, pas deux fois.
  boutonOrchestration.setAttribute("aria-label", "Orchestration" + (erreur ? " (réglage illisible)" : ""));
  boutonOrchestration.textContent = `Orchestration : ${active ? "activée" : "éteinte"}${erreur ? " (réglage illisible)" : ""}`;
  boutonOrchestration.title = erreur || (active
    ? "Éteindre l'orchestration de tous les projets. Leurs réglages restent."
    : "Rallumer l'orchestration. Les réglages des projets reprennent.");
}

function orchestrationInconnue(texte) {
  orchestrationConnue = null;
  boutonOrchestration.setAttribute("aria-checked", "false");
  boutonOrchestration.setAttribute("aria-disabled", "true");
  boutonOrchestration.removeAttribute("aria-label");
  boutonOrchestration.textContent = texte;
  boutonOrchestration.title = "";
}
orchestrationInconnue("Orchestration : lecture…");

// Une demande à la fois, dans l'ordre : un toucher pendant une lecture attend
// sa réponse au lieu de se perdre.
function demanderOrchestration(methode, corps) {
  const precedente = demandeOrchestration;
  const demande = tenter(async () => {
    await precedente;
    try {
      montrerOrchestration(await appel(methode, "/orchestration", corps));
    } catch (e) {
      // Une écriture sans réponse a pu passer : son effet n'est pas connu non plus.
      orchestrationInconnue("Orchestration : état inconnu");
      throw e;
    }
  });
  demandeOrchestration = demande;
  return demande;
}

document.getElementById("bouton-configuration").addEventListener("click", () => {
  if (!document.getElementById("menu-configuration").hidden) demanderOrchestration("GET");
});
boutonOrchestration.addEventListener("click", (e) => {
  e.stopPropagation();
  // État inconnu : le toucher relit, il ne bascule pas à l'aveugle.
  if (orchestrationConnue === null) return demanderOrchestration("GET");
  // Un double toucher ne vaut qu'un geste.
  if (ecritureOrchestration) return undefined;
  ecritureOrchestration = true;
  return demanderOrchestration("POST", { active: !orchestrationConnue })
    .then(relireEtatsEnFond)
    .finally(() => { ecritureOrchestration = false; });
});

// --- O4b (US-116) : le module « Orchestrateur » -------------------------------
let outilsOrchestrateur = [];
let moteurOrchestrateur = { outil: "", modele: "" };
const elementOrchestrateur = (nom) => document.getElementById(`orchestrateur-${nom}`);
const EVENEMENTS_ORCHESTRATEUR = { etape: "étape commitée", attente: "conversation en attente", erreur: "conversation en erreur", question: "question de l'agent", carnet_clos: "carnet clos" };

function chargerOrchestrateur() {
  return tenter(async () => {
    montrerOrchestrateur(await appel("GET", "/orchestrateur"), true);
    await chargerModelesOrchestrateur();
  });
}

// `choix` : reprendre aussi le modèle réglé ; sinon, ce qui est en cours de
// saisie reste.
function montrerOrchestrateur(vu, choix) {
  outilsOrchestrateur = vu.outils;
  moteurOrchestrateur = vu.moteur;
  const { outil, modele, raison } = vu.moteur;
  elementOrchestrateur("etat").textContent = vu.erreur || raison
    || (!outil ? "Aucun modèle choisi : l'orchestrateur ne tourne pas."
      : !vu.active ? "Orchestration éteinte au menu Configuration : l'orchestrateur ne tourne pas."
        : vu.en_cours ? `Un cycle tourne sur ${modele}.` : `Modèle : ${modele}.`);
  if (choix) {
    elementOrchestrateur("outil").innerHTML = `<option value="">Aucun — l'orchestrateur ne tourne pas</option>`
      + vu.outils.map((o) => `<option value="${attribut(o.id)}">${echapper(o.nom)}${o.en_ligne ? " (en ligne)" : " (local)"}</option>`).join("");
    elementOrchestrateur("outil").value = vu.outils.some((o) => o.id === outil) ? outil : "";
    elementOrchestrateur("accords-texte").value = vu.accords.join("\n");
  }
  montrerMessagesOrchestrateur(vu.messages);
  montrerAValider(vu.active ? vu.messages.filter((m) => m.statut === "en_attente").length : 0);
  montrerSuiviOrchestrateur(vu);
  elementOrchestrateur("journal").innerHTML = vu.journal.map(ligneOrchestrateur).join("")
    || `<li class="aide">Rien encore.</li>`;
}

// O4c (US-117) : les projets suivis et la file d'attente, dans l'ordre du cycle.
const ETATS_DE_LA_FILE = { attend: "attend votre décision", echec: "en erreur", travaille: "l'agent travaille", nouvelle: "au repos, réponse non lue", repos: "au repos", "": "aucune conversation ouverte" };

function montrerSuiviOrchestrateur({ projets, projets_erreur, file, file_erreur, file_max }) {
  const ligne = (donnee, nom, detail) => `<li>${donnee ? `<button type="button" class="ligne-suivi" ${donnee}>` : `<div class="ligne-suivi">`}<span class="nom">${echapper(nom)}</span><span class="aide">${echapper(detail)}</span>${donnee ? "</button>" : "</div>"}</li>`;
  elementOrchestrateur("projets").innerHTML = projets.map((p) => ligne(`data-projet-suivi="${attribut(p.projet)}"`, p.projet, [
    NIVEAUX_ORCHESTRATEUR[p.niveau] || p.niveau, `priorité ${p.priorite}`,
    p.carnets_actifs_max === null ? "sans limite de carnets actifs" : `${p.carnets_actifs_max} carnet${p.carnets_actifs_max > 1 ? "s actifs" : " actif"} au plus`].join(" · "))).join("")
    || `<li class="aide">${echapper(projets_erreur || "Aucun projet suivi : ouvrez la page d'un projet, « Orchestrateur », et choisissez « Observateur » ou « Prudent ».")}</li>`;
  elementOrchestrateur("file-etat").textContent = file.length > file_max
    ? `Le modèle ne reçoit que les ${file_max} premiers carnets sur ${file.length}.` : "";
  elementOrchestrateur("file").innerHTML = file.map((f) => ligne(f.conversation && `data-conversation-suivie="${attribut(f.conversation)}"`, f.titre, [
    f.projet, f.agent, ETATS_DE_LA_FILE[f.etat] || f.etat, f.actif ? "" : "en retrait : limite de carnets actifs du projet atteinte"].filter(Boolean).join(" · "))).join("")
    || `<li class="aide">${echapper(file_erreur || (projets_erreur ? "La file attend des réglages lisibles." : "Aucun carnet en cours dans un projet suivi."))}</li>`;
}

elementOrchestrateur("projets").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-projet-suivi]");
  return b ? ouvrirPageProjet(b.dataset.projetSuivi, { equipe: true, section: "orchestrateur" }) : undefined;
});
elementOrchestrateur("file").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-conversation-suivie]");
  if (!b) return undefined;
  // Au téléphone, le module couvre le fil qu'on vient d'ouvrir.
  if (matchMedia("(max-width: 899px)").matches) fermerTiroir();
  return choisirSession(b.dataset.conversationSuivie);
});

// O6 (US-118) : les messages à valider. Rien n'est coché d'avance ; une case ou
// un texte en cours de saisie survit à l'actualisation.
const RESULTATS_ORCHESTRATEUR = { valide: "validé", refuse: "refusé", non_remis: "non remis", en_attente: "toujours à valider", deja_tranche: "déjà tranché" };
const lignesDeMessage = () => [...elementOrchestrateur("messages-liste").querySelectorAll("li[data-message]")];
const dateOrchestrateur = (instant) => new Date((instant || 0) * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

function montrerMessagesOrchestrateur(messages) {
  const saisis = new Map(lignesDeMessage().map((li) => [li.dataset.message, { coche: li.querySelector("input").checked, texte: li.querySelector("textarea").value, origine: li.querySelector("textarea").defaultValue }]));
  elementOrchestrateur("messages-liste").innerHTML = messages.map((m) => {
    const detail = `<p class="aide">Pourquoi : ${echapper(m.cause)}</p>
      <p class="aide">${echapper([dateOrchestrateur(m.instant), EVENEMENTS_ORCHESTRATEUR[m.evenement] || m.evenement, m.projet, m.modele].join(" · "))}</p>`;
    if (m.statut === "valide") return `<li><strong>Pour « ${echapper(m.titre)} »</strong><p class="texte">${echapper(m.texte)}</p>${detail}<p class="aide">Validé : il part dès que la conversation est libre.</p></li>`;
    return `<li data-message="${attribut(m.id)}"><label class="case-message"><input type="checkbox"> <strong>Pour « ${echapper(m.titre)} »</strong></label>
      <textarea rows="3" maxlength="2000" aria-label="${attribut(`Message pour « ${m.titre} »`)}">${echapper(m.texte)}</textarea>
      ${m.note ? `<p class="note-message">Pas encore envoyé : ${echapper(m.note)}</p>` : ""}${detail}</li>`;
  }).join("") || `<li class="aide">Aucun message à valider.</li>`;
  for (const li of lignesDeMessage()) {
    const saisi = saisis.get(li.dataset.message);
    if (!saisi) continue;
    li.querySelector("input").checked = saisi.coche;
    if (saisi.texte !== saisi.origine) li.querySelector("textarea").value = saisi.texte;
  }
  const aTrancher = lignesDeMessage().length;
  elementOrchestrateur("gestes").hidden = !aTrancher;
  elementOrchestrateur("tous-ligne").hidden = aTrancher < 2;
  accorderSelectionOrchestrateur();
}

function accorderSelectionOrchestrateur() {
  const cases = lignesDeMessage().map((li) => li.querySelector("input"));
  const coches = cases.filter((c) => c.checked).length;
  elementOrchestrateur("tous").checked = coches > 0 && coches === cases.length;
  elementOrchestrateur("tous").indeterminate = coches > 0 && coches < cases.length;
}

elementOrchestrateur("messages").addEventListener("change", (e) => {
  if (e.target.id === "orchestrateur-tous") lignesDeMessage().forEach((li) => { li.querySelector("input").checked = e.target.checked; });
  accorderSelectionOrchestrateur();
});

let decisionOrchestrateurEnCours = false;
elementOrchestrateur("messages").addEventListener("submit", (e) => {
  e.preventDefault();
  if (decisionOrchestrateurEnCours) return undefined;
  const decision = e.submitter?.value;
  const etat = elementOrchestrateur("messages-etat");
  const choisis = lignesDeMessage().filter((li) => li.querySelector("input").checked);
  if (!["envoyer", "refuser"].includes(decision) || !choisis.length) {
    etat.textContent = "Cochez au moins un message, puis choisissez d'envoyer ou de refuser.";
    return undefined;
  }
  const vide = decision === "envoyer" && choisis.find((li) => !li.querySelector("textarea").value.trim());
  if (vide) {
    etat.textContent = "Un message coché est vide : écrivez-le, ou refusez-le.";
    vide.querySelector("textarea").focus();
    return undefined;
  }
  const decisions = choisis.map((li) => {
    const champ = li.querySelector("textarea");
    return { id: li.dataset.message, decision, ...(decision === "envoyer" && champ.value !== champ.defaultValue ? { texte: champ.value } : {}) };
  });
  decisionOrchestrateurEnCours = true;
  etat.textContent = "";
  return tenter(async () => {
    try {
      const vu = await appel("POST", "/orchestrateur/messages", { decisions });
      montrerOrchestrateur(vu, false);
      const compte = {};
      for (const { statut, raison } of vu.resultats) {
        const dit = (RESULTATS_ORCHESTRATEUR[statut] || statut) + (raison ? ` (${raison})` : "");
        compte[dit] = (compte[dit] || 0) + 1;
      }
      etat.textContent = Object.entries(compte).map(([dit, n]) => `${n} ${dit}`).join(" · ");
    } finally {
      decisionOrchestrateurEnCours = false;
    }
  });
});

const TITRES_DU_JOURNAL = { propose: "Pour", envoye: "Envoyé à", refuse: "Refusé, pour", ecarte: "Écarté, pour", remplace: "Remplacé par un plus récent, pour", non_remis: "Non remis à" };

function ligneOrchestrateur(l) {
  const quand = dateOrchestrateur(l.decide_le || l.instant);
  const carnet = String(l.carnet || "").split("/").pop().replace(/\.md$/, "");
  const titre = TITRES_DU_JOURNAL[l.statut] ? `${TITRES_DU_JOURNAL[l.statut]} « ${l.titre || carnet} »` : l.statut === "echec" ? "Cycle en échec" : "Rien à envoyer";
  return `<li data-statut="${attribut(l.statut || "")}"><strong>${echapper(titre)}</strong>
    ${l.texte ? `<p class="texte">${echapper(l.texte)}</p>` : ""}
    ${l.texte_propose ? `<p class="aide">Réécrit par vous. Proposé : ${echapper(l.texte_propose)}</p>` : ""}
    ${l.raison ? `<p class="aide">${echapper(l.raison)}</p>` : ""}
    <p class="aide">${echapper(l.cause || "")}</p>
    <p class="aide">${echapper([quand, EVENEMENTS_ORCHESTRATEUR[l.evenement] || l.evenement, l.projet, carnet, l.modele].filter(Boolean).join(" · "))}</p></li>`;
}

// La liste vient du fournisseur choisi, comme à la création d'une version.
async function chargerModelesOrchestrateur() {
  const outil = elementOrchestrateur("outil").value;
  const choix = elementOrchestrateur("choix");
  const libre = elementOrchestrateur("libre");
  const etat = elementOrchestrateur("modeles-etat");
  const regle = outil && outil === moteurOrchestrateur.outil ? moteurOrchestrateur.modele : "";
  elementOrchestrateur("en-ligne").hidden = !outilsOrchestrateur.some((o) => o.id === outil && o.en_ligne);
  choix.innerHTML = "";
  choix.disabled = true;
  choix.hidden = false;
  libre.hidden = true;
  libre.value = regle;
  etat.textContent = outil ? "Interrogation du fournisseur…" : "";
  if (!outil) return;
  let rep;
  try {
    rep = await appel("GET", `/outils/modeles?outil=${encodeURIComponent(outil)}`);
  } catch (e) {
    rep = { expose: false, repond: false, erreur: e.message };
  }
  // Un autre fournisseur a pu être choisi pendant l'attente.
  if (elementOrchestrateur("outil").value !== outil) return;
  if (!rep.expose) {
    choix.hidden = true;
    libre.hidden = false;
    etat.textContent = `${rep.repond === false ? rep.erreur : "Ce fournisseur n'annonce aucun modèle."} Vous pouvez écrire le nom du modèle.`;
    return;
  }
  // Un modèle réglé que le fournisseur n'annonce plus reste visible.
  const noms = regle && !rep.modeles.includes(regle) ? [regle, ...rep.modeles] : rep.modeles;
  choix.innerHTML = `<option value="">Choisir un modèle</option>` + noms.map((m) => `<option value="${attribut(m)}">${echapper(m)}</option>`).join("");
  choix.value = regle;
  choix.disabled = false;
  etat.textContent = `${rep.modeles.length} modèle(s) proposé(s).`;
}

elementOrchestrateur("outil").addEventListener("change", () => tenter(chargerModelesOrchestrateur));
elementOrchestrateur("relire").addEventListener("click", () => tenter(async () => montrerOrchestrateur(await appel("GET", "/orchestrateur"), false)));
elementOrchestrateur("modele").addEventListener("submit", (e) => {
  e.preventDefault();
  const outil = elementOrchestrateur("outil").value;
  const modele = elementOrchestrateur("choix").hidden ? elementOrchestrateur("libre").value : elementOrchestrateur("choix").value;
  return tenter(async () => montrerOrchestrateur(await appel("POST", "/orchestrateur", { outil, modele: outil ? modele : "" }), false));
});
elementOrchestrateur("accords").addEventListener("submit", (e) => {
  e.preventDefault();
  const champ = elementOrchestrateur("accords-texte");
  return tenter(async () => {
    const vu = await appel("POST", "/orchestrateur", { accords: champ.value.split("\n") });
    montrerOrchestrateur(vu, false);
    champ.value = vu.accords.join("\n");
  });
});
