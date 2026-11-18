// Les plis d'information du fil (2026-11-17) : Commande du harnais, outils
// appelés, aperçu d'une demande, suivi d'un sous-agent, diffs d'écriture — et
// la passe du même soir : avis et erreurs longs, aperçu d'un message à
// envoyer (courrier), et les « où vit ce sous-agent » de la carte proposée.
// Repliables d'un clic, repliés par défaut quand ils sont longs, ouverts quand
// ils sont courts, et leur état survit aux rendus.
// Usage : node tests/plis_information.mjs <url> <id de conversation>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);

// Quatre tours. Le premier porte ce qui prend le plus de place sur un fil :
// une commande et sa sortie (longues), huit appels d'outils (longs), et une
// demande d'action dont l'aperçu est court. Le deuxième porte un sous-agent en
// cours, son suivi de deux événements (court) et une écriture constatée avec
// son diff — le diff est un pli depuis la T3b, il ne doit pas régresser. Le
// troisième porte un avis long (<b> inclus : le libellé du pli doit être
// échappé — dette relevée par le contradicteur), une erreur longue, et une
// carte de courrier dont l'aperçu du fichier dépasse l'écran. Le quatrième
// porte la carte d'un sous-agent proposé, dont les lignes MCP/droit/bac
// forment un pli — Valider/Refuser restent hors du pli.
const sortieLongue = Array.from({ length: 12 }, (_, i) => `ligne ${i + 1} de la sortie`).join("\n");
const appels = Array.from({ length: 8 }, (_, i) => ({ nom: `outil ${i + 1}`, cible: `chemin/${i}`, issue: "fait" }));
const avisLong = `MCP « coffre-parent » non envoyé : <b>ceci n'est pas du gras</b> — ` + Array.from({ length: 40 }, (_, i) => `raison ${i + 1}`).join(", ");
const commandeLongue = `cd "/srv/mon-coffre"; f="0-PROJETS/x/carnets/c.md"; echo '- 2026-11-18 — résumé mis à jour' >> "$f"; git add "$f"; git commit -q -m "consigne" && git log -1 --format=%h; git status --short | grep -i optimisation`;
const tacheLongue = "Lecture seule : les 88 % de M0 sont-ils des jetons ou du coût facturé ? " + Array.from({ length: 30 }, (_, i) => `ligne ${i + 1} du journal brut de M0 recopié dans la consigne`).join(" ");
const etat = JSON.stringify({
  id: idSession, agent: "assistant", tours: [
    { agent: "assistant", instruction: "lance", reponse: "voilà", termine: true,
      terminal: { en_cours: false, code: 0, commande: "gcc --version", sortie: sortieLongue },
      appels_harnais: appels,
      permission: { id: "p1", statut: "en_attente", genre: "ecriture_zone", titre: "Écrire une note",
        chemins: ["0-EN-VRAC/note.md"], niveau: "prudent", apercu: "ligne 1\nligne 2" },
      avis: ["tour terminé sans erreur"] },
    { agent: "assistant", instruction: "délègue", reponse: "…", termine: false,
      sous_agent: { id: "sa1", statut: "en_cours", appelant: "assistant", tache: "lire pour moi", niveau: "prudent",
        evenements: [{ title: "lecture", chemin: "0-SAVOIRS/note.md", status: "completed" },
                     { title: "outil", chemin: "0-EN-VRAC/note.md", status: "completed" }],
        ecritures: [{ id: "e1", chemin: "0-EN-VRAC/note.md", zone: "0-EN-VRAC", plus: 2, moins: 1,
                      diff: "> du texte ajouté", etat: "constatee" }] } },
    { agent: "assistant", instruction: "envoie", reponse: "voilà", termine: true,
      raisonnement: "je pèse les deux options avant d'envoyer",
      avis: [avisLong],
      erreur: Array.from({ length: 10 }, (_, i) => `trace ${i + 1} de l'erreur`).join("\n"),
      courrier: { statut: "en_attente", de: "assistant", pour: "contradicteur", projet: "OBSIA-UI",
        sujet: "Relecture", date: "2026-11-17", chemin: "0-MEMOIRES/courrier/message.md",
        apercu: Array.from({ length: 20 }, (_, i) => `ligne ${i + 1} du message à envoyer`).join("\n") } },
    { agent: "assistant", instruction: "lance seul", reponse: "voilà", termine: true,
      permission: { id: "p2", statut: "acceptee_auto", genre: "commande", titre: "Livrer la consigne",
        niveau: "autonome", commande: `bash <<'EOF'\ngit add -A && git commit -m "Consigne"\ngh pr comment 236 --body-file /srv/mon-coffre/0-PROJETS/OBSIA-UI/carnets/carnet.md\nEOF` } },
    { agent: "assistant", instruction: "propose", reponse: "…", termine: false,
      sous_agent: { id: "sa2", statut: "proposee", appelant: "assistant",
        tache: "lire le contrat pour moi", chemins: ["OBSIA/IA/system/VAULT-CONTRACT.md"], version_id: "v9",
        versions: [{ id: "v9", nom: "lecture (claude)", outil: "acp:claude", modele: "claude",
                     mcp: ["coffre-parent", "searxng", "modele-local", "gmail", "obsidian", "chrome-devtools", "proposer-un-sous-agent"], niveau: "autonome", bac: true, lancable: true }] } },
    // 2026-11-18 (capture du fil de Kev) : une commande autorisée dont le
    // titre est la commande elle-même, et un sous-agent fini sur une longue
    // tâche, suivi du tour de réveil qui la recopie.
    { agent: "assistant", instruction: "consigne", reponse: "fait", termine: true,
      permission: { id: "p3", statut: "acceptee_auto", genre: "commande", niveau: "autonome",
        titre: commandeLongue, commande: commandeLongue } },
    { agent: "assistant", instruction: "délègue la lecture", reponse: "j'attends", termine: true,
      sous_agent: { id: "sa3", statut: "termine", appelant: "assistant", tache: tacheLongue,
        compte_rendu: "les 88 % sont des jetons, pas du coût" } },
    { agent: "assistant", instruction: `Compte rendu du sous-agent. Tâche : ${tacheLongue}\n\nRésultat : les 88 % sont des jetons.`,
      reponse: "merci", termine: true, reveil: { tache: tacheLongue } },
  ],
});

const MESURE = `(() => {
  const resume = (texte) => [...document.querySelectorAll("#tache .pli-info")].find((p) => p.querySelector("summary")?.textContent.includes(texte));
  return {
    commande: (() => { const d = resume("La commande et sa sortie"); return d ? { ouvert: d.open } : null; })(),
    appels: (() => { const d = resume("Outils du harnais"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    apercuDemande: (() => { const d = resume("Aperçu de la demande"); return d ? { ouvert: d.open } : null; })(),
    suivi: (() => { const d = resume("Suivi du sous-agent"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    avisCourt: (() => { const d = [...document.querySelectorAll("#tache .avis-tour")].find((a) => !a.closest(".pli-info")); return d ? d.textContent : null; })(),
    avisLong: (() => { const d = [...document.querySelectorAll("#tache .pli-info")].filter((p) => p.querySelector(".avis-tour")); return d.length ? { ouvert: d[0].open, libelle: d[0].querySelector("summary").textContent, corps: d[0].querySelector("summary").innerHTML } : null; })(),
    erreur: (() => { const d = resume("Erreur"); return d ? { ouvert: d.open } : null; })(),
    courrier: (() => { const d = resume("Aperçu du message"); return d ? { ouvert: d.open } : null; })(),
    ouIlVit: (() => { const d = resume("Où vit ce sous-agent"); return d ? { ouvert: d.open, bac: !!d.querySelector("[data-sous-agent-bac]") } : null; })(),
    boutonsSousAgentPropose: (() => { const d = [...document.querySelectorAll("#tache .action-card.sous-agent")].pop(); return d ? [...d.querySelectorAll(":scope > div > button, :scope > div button")].map((b) => b.textContent) : null; })(),
    autorisee: (() => {
      const d = resume("La commande autorisée");
      const p = [...document.querySelectorAll("#tache .action-decidee")].find((a) => a.textContent.includes("Accordée automatiquement"));
      return d && p ? { ouvert: d.open, visibleSansDeplier: d.querySelector("pre").textContent.length > 0 } : null;
    })(),
    grasiDansLePli: (() => { const d = resume("Où vit ce sous-agent"); return d ? d.innerHTML.includes("<b") : null; })(),
    diffEcriture: (() => { const s = document.querySelector("#tache .ecriture details summary"); return s ? s.textContent : null; })(),
    boutonsPermission: [...document.querySelectorAll("#tache .action-card button")].map((b) => b.textContent),
    plisInfo: document.querySelectorAll("#tache .pli-info").length,
    pastilleCommande: (() => { const p = [...document.querySelectorAll("#tache .action-decidee")].filter((a) => a.textContent.includes("Accordée automatiquement")).pop(); return p ? p.textContent : null; })(),
    tacheVisible: (() => {
      // Le texte de la tâche visible sans rien déplier : hors des plis fermés.
      const vu = [...document.querySelectorAll("#tache *")].filter((el) => !el.closest("details:not([open]) > :not(summary)") && el.children.length === 0)
        .map((el) => el.textContent).join(" ");
      return (vu.match(/journal brut de M0 recopié/g) || []).length;
    })(),
    enteteReveil: (() => { const q = document.querySelector("#tache .bulle-reveil .qui"); return q ? q.textContent : null; })(),
  };
})()`;
// 2026-11-18 (retour de Kev sur #236/#238) : un pli posé directement dans le
// fil — avis ou erreur longs — héritait de `flex-basis: 100%`, pensé pour la
// largeur dans une carte ; dans la colonne flexible du fil, c'est la hauteur
// qu'il réclamait : vide sous un pli replié, voisins chevauchés, raisonnement
// recouvert. On mesure la disposition, pas le style.
const DISPOSITION = `(() => {
  const enfants = [...document.querySelectorAll("#tache > *")].filter((e) => e.getClientRects().length);
  const chevauchements = [];
  for (let i = 1; i < enfants.length; i++) {
    const a = enfants[i - 1].getBoundingClientRect(), b = enfants[i].getBoundingClientRect();
    if (a.bottom > b.top + 1) chevauchements.push(enfants[i - 1].className + " / " + enfants[i].className);
  }
  const replies = [...document.querySelectorAll("#tache > .pli-info:not([open])")]
    .map((d) => ({ hauteur: Math.round(d.getBoundingClientRect().height), resume: Math.round(d.querySelector("summary").getBoundingClientRect().height) }));
  const r = document.querySelector("#tache .reasoning-fold summary");
  let raisonnementVisible = null;
  if (r) {
    r.scrollIntoView({ block: "center" });
    const b = r.getBoundingClientRect();
    const ici = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
    raisonnementVisible = !!ici && r.contains(ici);
  }
  // Un bloc écrasé sous sa propre hauteur ne chevauche rien : il déborde ou
  // se rogne. C'est ce qui avalait la bulle de l'agent et son raisonnement.
  const ecrases = enfants.filter((e) => e.scrollHeight > e.clientHeight + 1 && e.clientHeight > 0)
    .map((e) => e.className + " " + e.clientHeight + "/" + e.scrollHeight);
  return { chevauchements, replies, raisonnementVisible, ecrases };
})()`;
const rendre = `dernierEtat = ${etat}; rendreTache(dernierEtat)`;

const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(2000);
  await n.evaluer(rendre);
  await attendre(200);
  emettre({ scenario: "etat", ...(await n.evaluer(MESURE)) });
  // Déplier la commande (née repliée : elle est longue), refermer le suivi
  // (né ouvert : il est court) — puis redessiner, ce que fait chaque événement.
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("La commande")).click();
    [...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click()`);
  await attendre(100);
  emettre({ scenario: "apres-clic", ...(await n.evaluer(MESURE)) });
  await n.evaluer(rendre);
  emettre({ scenario: "redessine", ...(await n.evaluer(MESURE)) });
  // Rouvrir le suivi, puis le refermer : fermé après un premier dépliage, il
  // ne se rouvre pas au rendu suivant — l'état explicite gagne sur le défaut.
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click()`);
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click(); rendreTache(dernierEtat)`);
  emettre({ scenario: "referme", ...(await n.evaluer(MESURE)) });
  // Une fenêtre basse : c'est quand le fil manque de place que les plis
  // réclamant toute sa hauteur se faisaient écraser sur leurs voisins.
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1100, height: 700, deviceScaleFactor: 1, mobile: false });
  await n.evaluer(`document.querySelectorAll("#tache > .pli-info[open]").forEach((d) => { d.open = false; })`);
  await attendre(200);
  emettre({ scenario: "disposition", ...(await n.evaluer(DISPOSITION)) });
  if (process.env.OBSIA_CAPTURE) {
    const { data } = await n.s("Page.captureScreenshot", { format: "png", captureBeyondViewport: false });
    (await import("node:fs")).writeFileSync(process.env.OBSIA_CAPTURE, Buffer.from(data, "base64"));
  }
} finally {
  n.fermer();
}
