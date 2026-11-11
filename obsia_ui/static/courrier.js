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
  if (c.apercu) html += `<pre class="action-apercu">${echapper(c.apercu)}</pre>`;
  if (statut === "en_attente") {
    html += `<div>
      <button data-courrier-decision="renoncer" data-courrier-tour="${attribut(tourId)}">Ne pas envoyer</button>
      <button class="accent" data-courrier-decision="envoyer" data-courrier-tour="${attribut(tourId)}">Envoyer</button>
    </div>`;
  }
  html += `</div>`;
  return html;
}
