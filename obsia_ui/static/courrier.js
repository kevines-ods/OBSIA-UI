// --- le courrier inter-agents, tranche 2 : la carte d'un message ------------
//
// Un agent peut proposer d'envoyer un message en écrivant un bloc ```message
// dans sa réponse (annexe `contrat-courrier.md`). Le serveur retire ce bloc du
// fil, le relit, et pose ici tout ce qu'il en a compris : les cinq champs, le
// nom du fichier, et l'aperçu **complet** du fichier. Cette carte n'affiche que
// cela — elle ne décide rien, ne devine rien, n'écrit rien. Les deux boutons
// disent seulement quelle décision la personne prend, et sur quel tour ; c'est
// le routeur de gestes (jauge.js) qui poste, et le serveur qui relit le bloc et
// pose le `de:` depuis la conversation — jamais l'écran, jamais le bloc.
function carteDeMessage(courrier, tourId) {
  const c = courrier || {};
  const statut = c.statut || "";
  const champs = [["De", c.de], ["À", c.pour], ["Projet", c.projet], ["Sujet", c.sujet], ["Date", c.date]];
  let html = `<div class="action-card courrier" role="group" aria-label="message annoncé">`;
  html += `<div class="courrier-titre">Un message à envoyer${
    statut === "envoye" ? " — envoyé" : statut === "renonce" ? " — pas envoyé" : ""}</div>`;
  html += `<dl class="courrier-champs">`;
  for (const [nom, valeur] of champs) {
    if (!String(valeur || "").trim()) continue;
    html += `<dt>${echapper(nom)}</dt><dd>${echapper(String(valeur))}</dd>`;
  }
  html += `</dl>`;
  // Un bloc refusé n'a jamais de bouton : il n'y a rien à envoyer, et la carte
  // dit seulement pourquoi (les onze refus du cadrage, chacun en une phrase).
  if (c.refus && c.refus.motif) {
    html += `<div class="action-motif">⚠ ${echapper(c.refus.motif)}</div></div>`;
    return html;
  }
  if (c.chemin) {
    html += `<div>Fichier : <span class="path">${echapper(c.chemin)}</span></div>`;
  }
  // 2026-11-17 : l'aperçu complet du fichier devient un pli d'information —
  // il peut compter des dizaines de lignes et c'est lui qui polluait le fil.
  if (c.apercu) html += pliInfos(`m${tourId}`, "Aperçu du message",
    `<pre class="action-apercu">${echapper(c.apercu)}</pre>`, c.apercu);
  if (statut === "en_attente") {
    html += `<div>
      <button data-courrier-decision="renoncer" data-courrier-tour="${attribut(tourId)}">Ne pas envoyer</button>
      <button class="accent" data-courrier-decision="envoyer" data-courrier-tour="${attribut(tourId)}">Envoyer</button>
    </div>`;
  }
  html += `</div>`;
  return html;
}

// --- le courrier inter-agents, tranche 3b : le message reçu, et le geste -----
//
// Un message reçu est injecté dans un tour (« Courrier reçu · N messages ») : pas
// de panneau, la carte vit sous la bulle qui l'a reçu (cadrage T3, décision Q4).
// Elle nomme le message et dit ce que le geste fera ; elle ne décide rien et
// n'écrit rien. Le routeur de gestes (jauge.js) poste le tour et le nom, et
// `courrier.py` fait la loi : marque `traité:` datée et signée de la personne,
// puis rangement dans `MEMOIRES/courrier/` selon §7.4.
//
// Un message déjà traité le dit et n'a plus de bouton : la personne ne peut pas
// cliquer deux fois sur un geste qui a réussi.
function carteDeCourrierRecu(noms, traites, tourId) {
  const recus = (noms || []).filter((nom) => String(nom || "").trim());
  if (!recus.length) return "";
  const faits = traites || [];
  const lignes = recus
    .map((nom) => {
      const fait = faits.includes(nom);
      const geste = fait
        ? `<span class="courrier-recu-etat">Traité</span>`
        : `<button data-courrier-traite="${attribut(nom)}" data-courrier-tour="${attribut(tourId)}">Traiter</button>`;
      return `<li class="courrier-recu-ligne"><span class="path courrier-recu-nom">${echapper(nom)}</span>${geste}</li>`;
    })
    .join("");
  return `<div class="action-card courrier-recu" role="group" aria-label="courrier reçu">
    <div class="courrier-titre">${recus.length > 1 ? "Messages reçus" : "Message reçu"}</div>
    <p class="courrier-recu-dit">« Traiter » pose <code>traité:</code> et range le message dans <code>MEMOIRES/courrier/</code>.</p>
    <ul class="courrier-recu-liste">${lignes}</ul>
  </div>`;
}

// --- une tâche planifiée proposée (`carte_tache.py`) --------------------------
//
// Deux accords : l'écrire au registre, puis l'activer sur cette machine. Rien n'est
// replié ni coupé : ce qui sera lancé plus tard se lit en entier avant le premier clic.
function carteDeTache(tache, tourId) {
  const t = tache || {};
  const bouton = (decision, libelle, accent) =>
    `<button${accent ? ' class="accent"' : ""} data-tache-decision="${decision}" data-tache-tour="${attribut(tourId)}">${libelle}</button>`;
  const titre = t.geste === "suspendre" ? "Suspendre une tâche planifiée"
    : t.nouvelle === false ? "Modifier une tâche planifiée" : "Une nouvelle tâche planifiée";
  const suite = { ecrite: " — enregistrée", renonce: " — refusée" }[t.statut] || "";
  let html = `<div class="action-card courrier" role="group" aria-label="tâche planifiée proposée">
    <div class="courrier-titre">${titre}${suite}</div><dl class="courrier-champs">`;
  const champs = [["Nom", t.nom], ["But", t.description], ["Horaire", t.quand && `${t.quand} (${t.fuseau})`],
    ["Agent déclaré", t.execute],
    ["Proposée par", t.de], ["Fichier", t.chemin]];
  for (const [nom, valeur] of champs) {
    if (valeur) html += `<dt>${nom}</dt><dd>${echapper(String(valeur))}</dd>`;
  }
  html += `</dl>`;
  if (t.refus && t.refus.motif) return `${html}<div class="action-motif">⚠ ${echapper(t.refus.motif)}</div></div>`;
  if (t.statut === "en_attente") {
    html += `<div>${t.mode === "agent" ? "L'instruction que l'agent recevra" : "Ce qui sera lancé"} :</div>
      <pre class="action-apercu">${echapper(t.lance || "")}</pre>
      ${t.mode === "agent" ? "<div>Elle partira avec la commande d'agent réglée sur cette machine : l'agent déclaré n'est pas imposé.</div>" : ""}
      <div>${t.nouvelle ? "Le fichier entier" : "Ce qui change"} :</div>
      <pre class="action-apercu">${echapper(t.apercu || "")}</pre>
      <div>${bouton("renoncer", "Refuser")} ${bouton("ecrire", "Enregistrer la tâche", true)}</div>`;
  }
  const activer = bouton("activer", t.actif ? "Activer sur cette machine" : "Retirer le déclencheur", true);
  if (t.instance === "en_attente") {
    html += `<div>${t.actif ? "La tâche est enregistrée, mais son déclenchement n'est pas encore à jour sur cette machine."
      : "La tâche est suspendue au registre, mais son déclencheur peut encore tourner."}</div>
      <div>${bouton("plus_tard", "Plus tard")} ${activer}</div>`;
  } else if (t.instance) {
    const dits = { faite: t.actif ? "Déclencheur en place." : "Déclencheur retiré.",
      echec: "⚠ Le déclencheur n'a pas été mis à jour.", renonce: "Déclencheur laissé en l'état." };
    html += `<div>${dits[t.instance] || ""}</div>${t.instance === "faite" ? "" : `<div>${activer}</div>`}`;
  }
  if (t.sortie) html += `<pre class="action-apercu">${echapper(t.sortie)}</pre>`;
  return `${html}</div>`;
}

// --- la carte réseau, tranche 3 (docs/CADRAGE-identite-session-relais.md) ---
//
// Une destination hors de la liste blanche d'un pont, demandée aux niveaux
// Confiance et Autonome, devient une carte : elle nomme la destination, le pont
// et l'outil qui sort. « Autoriser une fois » vaut ce tour et le suivant, trente
// minutes au plus ; rien n'entre dans la liste blanche. La carte ne décide
// rien : le routeur de gestes (jauge.js) poste le tour, la carte et le mot.
function cartesReseau(cartes, tourId) {
  let html = "";
  for (const c of cartes || []) {
    // Le délai de l'accord (30 min) se lit aussi ici : une carte affichée
    // longtemps sans relecture ne propose plus un geste qui serait refusé.
    const vieille = typeof c.pose === "number" && Date.now() / 1000 - c.pose > 30 * 60;
    const statut = vieille && (c.statut === "en_attente" || c.statut === "autorisee") ? "expiree" : (c.statut || "");
    const suite = { autorisee: " — autorisée une fois", refusee: " — refusée", expiree: " — expirée" }[statut] || "";
    html += `<div class="action-card carte-reseau" role="group" aria-label="accès réseau demandé">`;
    // T4 (D9) : la carte d'un sous-agent se pose dans le fil de la
    // conversation parente — elle dit qui demande.
    const titre = c.sous_agent
      ? `Le sous-agent ${echapper(String(c.sous_agent))} demande ${echapper(String(c.destination || ""))}`
      : "Accès réseau demandé";
    html += `<div class="courrier-titre"${c.sous_agent ? ` data-reseau-sous-agent="${attribut(String(c.sous_agent))}"` : ""}>${titre}${suite}</div>`;
    html += `<dl class="courrier-champs"><dt>Destination</dt><dd>${echapper(String(c.destination || ""))}</dd>`;
    html += `<dt>Pont</dt><dd>${echapper(String(c.pont || ""))}</dd>`;
    html += `<dt>Outil</dt><dd>${echapper(String(c.outil || ""))}</dd></dl>`;
    if (statut === "en_attente") {
      const attrs = `data-reseau-tour="${attribut(tourId)}" data-reseau-carte="${attribut(c.id || "")}"`;
      html += `<div>
      <button data-reseau-decision="refuser" ${attrs}>Refuser</button>
      <button class="accent" data-reseau-decision="autoriser" ${attrs}>Autoriser une fois</button>
    </div>`;
    }
    html += `</div>`;
  }
  return html;
}
