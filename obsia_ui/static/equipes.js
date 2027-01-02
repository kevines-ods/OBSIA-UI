// --- le rendu du fil, les cartes, le coffre, la mise à jour et les tests --------
// Ce fichier portait les équipes enregistrées (phase 8) ; elles sont retirées
// avec la boucle d'équipe (O0, 2026-12-22). Son nom est resté.
// Les serveurs MCP que le coffre déclare (US-22, phase 13), **contrôlés** ici
// (phase 21, US-57) : ce que le coffre déclare, si la configuration existe, si
// le serveur répond. On ne les active plus ici — on les coche sur une version
// d'agent, au module Agents —, et le module le dit.
//
// Un serveur qui ne répond pas est **nommé** avec la raison constatée
// (« commande absente du PATH : npx », « ne répond pas sur … »), à sa place dans
// sa ligne : c'est un outil qui manque, pas une panne de l'interface (US-24).
//
// US-135, US-136 (2026-12-15) : chaque ligne dit son origine ; un outil que
// l'interface sert n'a pas d'entrée de gabarit — elle pose son lancement —, et
// un nom déclaré des deux côtés est refusé, la raison à sa place.
function origineServeur(s) {
  if (s.origine === "interface") return " · servi par l'interface";
  if (s.origine === "coffre et interface") return " · déclaré par le coffre et par l'interface";
  return " · déclaré par le coffre";
}

function etatServeur(s) {
  if (s.refus) return ` · <span class="raison">refusé</span> <span class="muet">${echapper(s.refus)}</span>`;
  if (s.origine === "interface") return "";
  if (!s.configurable) return ` · <span class="raison">configuration absente</span> <span class="muet">aucune entrée dans mcp.example.json</span>`;
  if (s.joignable === true) return " · configuré, répond";
  return ` · <span class="raison">ne répond pas</span> <span class="muet">${echapper(s.raison)}</span>`;
}

function chargerMcp() {
  return tenter(async () => {
    const { serveurs, note } = await appel("GET", "/mcp");
    const bloc = document.getElementById("mcp");
    if (!serveurs.length) {
      bloc.innerHTML = `
        <div class="panel-head">Serveurs MCP</div>
        <div class="etat-vide">
          Le coffre ne déclare aucun serveur MCP.<br>
          Une fiche s'écrit dans <strong>OBSIA/IA/MCP/</strong>, et son lancement
          dans <strong>mcp.example.json</strong> — jamais depuis l'interface.
        </div>`;
      return;
    }
    bloc.innerHTML = `
      <div class="panel-head">Serveurs MCP — dits par le coffre et l'interface</div>
      <ul class="serveurs-mcp">${serveurs.map((s) => `
        <li>
          <div>
            <div class="nom">${echapper(s.nom)}</div>
            <div class="ou description" title="${attribut(s.description || "")}">${echapper(s.description || "sans description")}</div>
            <div class="ou">${echapper(s.transport || "transport non déclaré")}${
              s.permission === "elevated" ? " · droits élevés" : ""
            }${origineServeur(s)}${etatServeur(s)}</div>
          </div>
        </li>`).join("")}</ul>
      <div class="ou note-mcp" id="note-mcp">${echapper(note || "")}</div>`;
  });
}

// Les fichiers du coffre (US-37, phase 14).
//
// Lecture seule — et ce n'est pas une intention, c'est une absence : aucune
// route n'écrit, ne renomme ou ne supprime, et cette page n'en appelle aucune.
// Le panneau montre ce que le serveur a bien voulu rendre : il ne compose
// jamais un chemin, ne remonte jamais par « .. » (le parent vient de la
// réponse), et n'ouvre que ce qui vient d'être listé.
//
// La copie ne ment pas : `navigator.clipboard` n'existe qu'en contexte sûr, et
// l'interface est servie en HTTP sur le réseau local. Quand l'API manque, on
// affiche le chemin — sélectionnable — et on dit que la copie est à faire à la
// main. Jamais « copié » quand rien n'a été copié.
let coffreVue = { chemin: "", parent: null, entrees: [], ouvert: null, message: "" };

function octetsLisibles(n) {
  if (n === null || n === undefined) return "";
  if (n < 1024) return n + " o";
  if (n < 1024 * 1024) return Math.round(n / 1024) + " ko";
  return (n / (1024 * 1024)).toFixed(1) + " Mo";
}

// US-71 (phase 24, tranche E5) : quand un fichier est ouvert, la colonne du
// module Fichiers porte la classe `fichier-ouvert`, qui masque ses autres
// modules (voir la règle CSS). L'état se lit dans le DOM — la présence du
// `<pre class="coffre-texte">` — et non dans `coffreVue` : `appliquerDisposition`
// tourne au chargement initial, avant l'initialisation de cette variable
// (zone morte temporelle), et le contenu du module n'est pas re-rendu quand
// la disposition reconstruit les colonnes. Appelée à chaque rendu du coffre
// et après chaque reconstruction de la disposition. Sans colonne parente
// (petit écran, module au tiroir), rien.
function appliquerEtatFichierOuvert() {
  const fichiers = document.getElementById("fichiers");
  const colonne = fichiers ? fichiers.closest(".colonne") : null;
  if (colonne) colonne.classList.toggle("fichier-ouvert", !!fichiers.querySelector("pre.coffre-texte"));
}

function rendreCoffre() {
  const bloc = document.getElementById("fichiers");
  const vue = coffreVue;

  if (vue.ouvert) {
    const { chemin, texte, octets } = vue.ouvert;
    const nom = chemin.split("/").pop();
    bloc.innerHTML = `
      <div class="panel-head">${echapper(nom)} <span class="ou">— ${octetsLisibles(octets)}</span></div>
      <div class="chemin">${echapper(chemin)}</div>
      <div style="display:flex; gap: var(--space-2); flex-wrap:wrap; margin: var(--space-2) 0;">
        <button data-coffre="copier" data-chemin="${attribut(chemin)}">Copier le chemin</button>
        <button data-coffre="fermer">Revenir au dossier</button>
      </div>
      ${vue.message ? `<div class="ou">${echapper(vue.message)}</div>` : ""}
      <pre class="coffre-texte">${echapper(texte)}</pre>`;
    appliquerEtatFichierOuvert();
    return;
  }

  const monter = vue.parent === null ? "" : `
    <li><button data-coffre="monter" data-chemin="${attribut(vue.parent)}">
      <span>↰ ${vue.parent === "" ? "racine du coffre" : echapper(vue.parent)}</span>
    </button></li>`;
  const lignes = vue.entrees.map((e) => `
    <li><button data-coffre="${e.type === "dossier" ? "ouvrir" : "lire"}" data-chemin="${attribut(e.chemin)}">
      <span>${echapper(e.nom)}${e.type === "dossier" ? "/" : ""}</span>
      <span class="octets">${e.type === "dossier" ? "" : octetsLisibles(e.octets)}</span>
    </button></li>`).join("");

  bloc.innerHTML = `
    <div class="panel-head">Fichiers du coffre <span class="ou">— ${vue.chemin ? echapper(vue.chemin) + "/" : "racine"}</span></div>
    ${vue.message ? `<div class="ou">${echapper(vue.message)}</div>` : ""}
    ${monter || lignes ? `<ul class="entrees-coffre">${monter}${lignes}</ul>` : `<div class="etat-vide">Ce dossier est vide.</div>`}
    <div class="ou" style="margin-top: var(--space-2);">Lecture seule : rien ici ne modifie le coffre.</div>`;
  appliquerEtatFichierOuvert();
}

function ouvrirCoffre() {
  return tenter(async () => {
    const { chemin, parent, entrees } = await appel("GET", "/coffre");
    coffreVue = { chemin, parent, entrees, ouvert: null, message: "" };
    rendreCoffre();
  });
}

function chargerDossier(chemin) {
  return tenter(async () => {
    const donnees = await appel("GET", "/coffre?chemin=" + encodeURIComponent(chemin));
    coffreVue = {
      chemin: donnees.chemin,
      parent: donnees.parent,
      entrees: donnees.entrees,
      ouvert: null,
      message: "",
    };
    rendreCoffre();
  });
}

function ouvrirFichier(chemin) {
  return tenter(async () => {
    const donnees = await appel("GET", "/coffre/fichier?chemin=" + encodeURIComponent(chemin));
    coffreVue.ouvert = { chemin: donnees.chemin, texte: donnees.texte, octets: donnees.octets };
    coffreVue.message = "";
    rendreCoffre();
  });
}

function fermerFichier() {
  coffreVue.ouvert = null;
  coffreVue.message = "";
  rendreCoffre();
}

const MESSAGE_SANS_COPIE = "Copie automatique indisponible ici : sélectionnez le chemin ci-dessus et copiez-le (Ctrl+C).";

// Deux moyens, dans cet ordre : l'API de copie quand le navigateur la prête —
// elle exige un contexte sûr, donc `http://127.0.0.1` et pas l'adresse du
// réseau local par laquelle l'interface se sert vraiment —, sinon la sélection
// du chemin puis l'ordre de copie, qui fonctionne encore en HTTP. L'ordre de
// copie est déprécié : il est là pour le seul cas que l'API refuse, et s'il
// échoue à son tour, on le **dit** plutôt que d'annoncer une copie qui n'a pas
// eu lieu.
function copieParApi(chemin) {
  const api = typeof navigator !== "undefined" && navigator.clipboard
    && typeof navigator.clipboard.writeText === "function"
    ? navigator.clipboard
    : null;
  if (!api) return Promise.resolve(false);
  try {
    return api.writeText(chemin).then(() => true, () => false);
  } catch (erreur) {
    return Promise.resolve(false);
  }
}

function copieParOrdre() {
  // Le chemin est réclamé au document, pas gardé sous la main : c'est le nœud
  // affiché qui sera sélectionné. Un document sans `querySelector` ou sans
  // `execCommand` — le harnais simulé, par exemple — n'essaie même pas.
  if (typeof document.querySelector !== "function"
      || typeof document.execCommand !== "function") {
    return Promise.resolve(false);
  }
  const noeud = document.querySelector("#fichiers .chemin");
  if (!noeud) return Promise.resolve(false);
  try {
    const plage = document.createRange();
    plage.selectNodeContents(noeud);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(plage);
    return Promise.resolve(document.execCommand("copy") === true);
  } catch (erreur) {
    return Promise.resolve(false);
  }
}

function copierChemin(chemin) {
  const annoncer = (texte) => {
    coffreVue.message = texte;
    rendreCoffre();
  };
  // L'API d'abord, l'ordre de copie ensuite — même quand l'API existe mais
  // refuse (permission retirée, par exemple) : un refus n'est pas une raison de
  // renoncer au second moyen. Si les deux échouent, on le dit.
  const essai = copieParApi(chemin).then(
    (reussi) => (reussi ? true : copieParOrdre()),
    () => copieParOrdre()
  );
  return essai.then(
    (reussi) => annoncer(reussi ? "Chemin copié : " + chemin : MESSAGE_SANS_COPIE),
    () => annoncer(MESSAGE_SANS_COPIE)
  );
}

// Un seul écouteur, sur le panneau : les lignes sont refaites à chaque
// rendu, et un écouteur posé sur une ligne meurt avec elle. Le harnais rejoue
// les gestes par `onclick` — un geste qu'il ne peut pas rejouer est un geste
// que personne ne vérifie.
function surCoffre(ev) {
  const el = ev.target.closest("[data-coffre]");
  if (!el) return;
  const quoi = el.dataset.coffre;
  if (quoi === "ouvrir" || quoi === "monter") return chargerDossier(el.dataset.chemin || "");
  if (quoi === "lire") return ouvrirFichier(el.dataset.chemin);
  if (quoi === "copier") return copierChemin(el.dataset.chemin);
  if (quoi === "fermer") return fermerFichier();
}

// US-84 (phase 27) : l'heure d'un message, en monospace dans son en-tête.
function heureDe(horodatage) {
  if (!horodatage) return "";
  const d = new Date(horodatage * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

// Les tableaux Markdown des réponses (2026-11-16) : `| a | b |` suivi d'une
// ligne `|---|---|` se rend en vrai tableau HTML, sans dépendance — chaque
// cellule passe par `echapper`, aucun balisage de la réponse ne devient du
// HTML. Le texte qui n'est pas un tableau reste ce qu'il était : du texte
// échappé, rendu par `white-space: pre-wrap`. Un tableau **incomplet** (sa
// ligne de séparation n'est pas encore arrivée) reste du texte : pendant le
// streaming, l'écran ne saute pas d'un rendu à l'autre, la bascule a lieu
// quand l'en-tête est fermé — et l'alinéa `:---:`/`---:` y est lu.
function cellulesDeLigne(ligne) {
  let s = ligne.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  // `\\|` est la barre échappée de Markdown : elle protège sa cellule sans
  // ouvrir la suivante — une substitution la garde en place le temps du
  // partage, puis redevient une barre une fois la cellule isolée.
  return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
}

function separateurDeLigne(ligne) {
  // `| --- | :---: | ---: |` → un alignement par cellule ; une cellule qui
  // n'est pas une rangée de tirets (avec au moins trois) valide ou rien.
  if (!ligne.includes("-")) return null;
  const cellules = cellulesDeLigne(ligne);
  if (!cellules.length) return null;
  const alignements = [];
  for (const c of cellules) {
    const m = /^(:?)(-{3,})(:?)$/.exec(c.replace(/\s+/g, ""));
    if (!m) return null;
    alignements.push(m[1] && m[3] ? "center" : m[3] ? "right" : m[1] ? "left" : "");
  }
  return alignements;
}

function tableauEnHtml(entete, alignements, lignes) {
  const rangee = (cellules, balise) => cellules.map((c, i) => {
    const align = (alignements[i] === "center" || alignements[i] === "right") ? alignements[i] : "left";
    return `<${balise} style="text-align: ${align}">${enLigneMd(c)}</${balise}>`;
  }).join("");
  return `<div class="tableau-md"><table><thead><tr>${rangee(entete, "th")}</tr></thead>`
    + `<tbody>${lignes.map((l) => `<tr>${rangee(l, "td")}</tr>`).join("")}</tbody></table></div>`;
}
// La réponse d'un agent, lue comme du Markdown (2026-12-11) : le fil montrait
// les `**`, les `#` et les « ``` » tels quels. Sans dépendance, et sans jamais
// faire du HTML du texte reçu : tout passe par `echapper`, seules les balises
// écrites ici entrent dans la page. Ce qui est reconnu : titres, gras,
// italique, barré, code en ligne, blocs de code (avec « Copier »), listes
// (imbriquées, numérotées, cases à cocher), citations, filets, liens http(s)
// et tableaux. Pendant le streaming, un bloc de code pas encore fermé se
// montre déjà en bloc : l'écran ne bascule pas quand la clôture arrive.
const MD_FENCE = /^ {0,3}(`{3,}|~{3,})\s*([^`\s]*)[^`]*$/;
const MD_TITRE = /^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/;
const MD_FILET = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/;
const MD_CITATION = /^ {0,3}>\s?(.*)$/;
const MD_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;

// Le texte d'une ligne : code, liens et caractères échappés mis de côté
// d'abord (rien n'y est interprété), puis le reste échappé, puis l'emphase
// posée sur le texte échappé — qui ne contient plus aucun `<` d'origine.
function enLigneMd(texte) {
  const reserve = [];
  const garder = (html, recu) => `\u0000${reserve.push({ html, recu }) - 1}\u0000`;
  // Un libellé de lien peut porter une réserve faite avant lui (code, caractère
  // échappé). Une adresse aussi, mais elle va dans un attribut : elle reprend
  // le texte reçu, que `attribut` protège, jamais le HTML mis de côté.
  const rendre = (html) => html.replace(/\u0000(\d+)\u0000/g, (_, n) => rendre(reserve[Number(n)].html));
  const recue = (url) => url.replace(/\u0000(\d+)\u0000/g, (_, n) => reserve[Number(n)].recu);
  let t = String(texte || "").replace(/\u0000/g, "");
  t = t.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (tout, _b, code) => garder(`<code>${echapper(code.replace(/^ (.*) $/, "$1"))}</code>`, tout));
  t = t.replace(/\\([\\`*_{}\[\]()#+\-.!|~>])/g, (_, c) => garder(echapper(c), c));
  // Un lien retient aussi son texte reçu : une adresse entre chevrons peut le contenir.
  const lien = (url, libelle, tout) => garder(`<a href="${attribut(recue(url))}" target="_blank" rel="noopener noreferrer">${libelle}</a>`, recue(tout));
  t = t.replace(/\[([^\]\n]+)\]\(\s*((?:https?:\/\/|mailto:)[^\s()<>"]+)\s*\)/g, (tout, l, url) => lien(url, emphaseMd(echapper(l)), tout));
  t = t.replace(/<((?:https?:\/\/|mailto:)[^\s<>"]+)>/g, (tout, url) => lien(url, echapper(recue(url)), tout));
  t = t.replace(/(^|[\s(])(https?:\/\/[^\s<>"\u0000]*[^\s<>"\u0000.,;:!?)'])/g, (_, avant, url) => avant + lien(url, echapper(url), url));
  t = emphaseMd(echapper(t));
  return rendre(t);
}

function emphaseMd(t) {
  return t
    .replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^\w])__(?=\S)([\s\S]*?\S)__(?!\w)/g, "$1<strong>$2</strong>")
    .replace(/(^|[^*\w])\*(?=[^\s*])([^*]*?[^\s*])\*(?!\*)/g, "$1<em>$2</em>")
    .replace(/(^|[^\w])_(?=[^\s_])([^_]*?[^\s_])_(?!\w)/g, "$1<em>$2</em>")
    .replace(/~~(?=\S)([\s\S]*?\S)~~/g, "<del>$1</del>");
}

// Le texte nu d'une ligne Markdown — pour un choix, une lecture à voix haute.
function texteNuMd(texte) {
  return String(texte || "")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*|__|~~/g, "")
    .replace(/(^|[^\w])[*_](?=\S)([^*_]*?\S)[*_](?!\w)/g, "$1$2")
    .replace(/\\([\\`*_{}\[\]()#+\-.!|~>])/g, "$1")
    .trim();
}

function blocCodeMd(langue, lignes) {
  const code = lignes.join("\n");
  return `<div class="bloc-code"><div class="bloc-code-tete"><span class="bloc-code-langue">${echapper(langue || "")}</span>`
    + `<button type="button" class="copier-code" data-copier-code="1" aria-label="Copier ${langue ? `le code ${attribut(langue)}` : "ce bloc"}">Copier</button></div>`
    + `<pre><code>${echapper(code)}</code></pre></div>`;
}

// Les items consécutifs d'une liste, imbriqués selon leur retrait. Un item
// garde ses lignes de suite (plus retirées que sa puce) ; une ligne vide n'y
// met fin que si ce qui suit n'est ni un item ni une suite retirée.
function listeMd(lignes, i) {
  const items = [];
  while (i < lignes.length) {
    const m = MD_ITEM.exec(lignes[i]);
    if (m) {
      // Une puce d'une autre sorte (numérotée après des tirets, ou l'inverse)
      // au niveau de la première ouvre une nouvelle liste.
      const retrait = m[1].replace(/\t/g, "    ").length;
      if (items.length && retrait <= items[0].retrait
        && /^\d/.test(m[2]) !== /^\d/.test(items[0].puce)) break;
      items.push({ retrait: m[1].replace(/\t/g, "    ").length, puce: m[2], texte: [m[3]] });
      i += 1;
      continue;
    }
    if (!items.length) break;
    const ligne = lignes[i];
    if (!ligne.trim()) {
      let j = i + 1;
      while (j < lignes.length && !lignes[j].trim()) j += 1;
      if (j < lignes.length && (MD_ITEM.test(lignes[j]) || /^\s{2,}\S/.test(lignes[j]))) { i = j; continue; }
      break;
    }
    if (/^\s{2,}\S/.test(ligne) || !(MD_TITRE.test(ligne) || MD_FENCE.test(ligne) || MD_CITATION.test(ligne) || MD_FILET.test(ligne))) {
      items[items.length - 1].texte.push(ligne.trim());
      i += 1;
      continue;
    }
    break;
  }
  return { items, fin: i };
}

function itemsEnHtml(items) {
  let html = "";
  const pile = [];
  const ouvrir = (it) => {
    const numero = /^\d/.test(it.puce) ? parseInt(it.puce, 10) : null;
    const balise = numero === null ? "ul" : "ol";
    pile.push({ retrait: it.retrait, balise });
    html += numero === null ? "<ul>" : `<ol${numero !== 1 ? ` start="${numero}"` : ""}>`;
  };
  items.forEach((it, k) => {
    if (!pile.length) ouvrir(it);
    else if (it.retrait > pile[pile.length - 1].retrait + 1) { ouvrir(it); }
    else {
      html += "</li>";
      while (pile.length > 1 && it.retrait < pile[pile.length - 1].retrait) {
        html += `</${pile.pop().balise}></li>`;
      }
    }
    let texte = it.texte.map(enLigneMd).join("<br>");
    const caseACocher = /^\[([ xX])\]\s+/.exec(it.texte[0]);
    if (caseACocher) {
      texte = `<span class="case-md" aria-hidden="true">${caseACocher[1] === " " ? "☐" : "☑"}</span> ` + enLigneMd(it.texte[0].slice(caseACocher[0].length))
        + it.texte.slice(1).map((l) => `<br>${enLigneMd(l)}`).join("");
    }
    html += `<li>${texte}`;
    if (k === items.length - 1) {
      html += "</li>";
      while (pile.length) { html += `</${pile.pop().balise}>`; if (pile.length) html += "</li>"; }
    }
  });
  return html;
}

function blocsMd(lignes) {
  let html = "";
  let paragraphe = [];
  const vider = () => {
    if (paragraphe.length) { html += `<p>${paragraphe.map(enLigneMd).join("<br>")}</p>`; paragraphe = []; }
  };
  let i = 0;
  while (i < lignes.length) {
    const ligne = lignes[i];
    const fence = MD_FENCE.exec(ligne);
    if (fence) {
      vider();
      const marque = fence[1];
      const corps = [];
      i += 1;
      while (i < lignes.length && !(new RegExp(`^ {0,3}${marque[0] === "`" ? "`" : "~"}{${marque.length},}\\s*$`).test(lignes[i]))) {
        corps.push(lignes[i]);
        i += 1;
      }
      i += 1;
      html += blocCodeMd(fence[2], corps);
      continue;
    }
    const sep = (ligne.includes("|") && i + 1 < lignes.length) ? separateurDeLigne(lignes[i + 1]) : null;
    if (sep) {
      vider();
      const entete = cellulesDeLigne(ligne);
      const corps = [];
      i += 2;
      while (i < lignes.length && lignes[i].includes("|") && lignes[i].trim()) {
        corps.push(cellulesDeLigne(lignes[i]));
        i += 1;
      }
      html += tableauEnHtml(entete, sep, corps);
      continue;
    }
    if (!ligne.trim()) { vider(); i += 1; continue; }
    const titre = MD_TITRE.exec(ligne);
    if (titre) {
      vider();
      const niveau = Math.min(titre[1].length + 2, 6);
      html += `<h${niveau} class="titre-md">${enLigneMd(titre[2])}</h${niveau}>`;
      i += 1;
      continue;
    }
    if (MD_FILET.test(ligne)) { vider(); html += "<hr>"; i += 1; continue; }
    if (MD_CITATION.test(ligne)) {
      vider();
      const dedans = [];
      while (i < lignes.length && MD_CITATION.test(lignes[i])) { dedans.push(MD_CITATION.exec(lignes[i])[1]); i += 1; }
      html += `<blockquote>${blocsMd(dedans)}</blockquote>`;
      continue;
    }
    if (MD_ITEM.test(ligne)) {
      vider();
      const { items, fin } = listeMd(lignes, i);
      html += itemsEnHtml(items);
      i = fin;
      continue;
    }
    paragraphe.push(ligne);
    i += 1;
  }
  vider();
  return html;
}

function reponseEnHtml(texte) {
  const brut = String(texte || "");
  if (!brut.trim()) return "";
  return `<div class="reponse-md">${blocsMd(brut.replace(/\r\n?/g, "\n").split("\n"))}</div>`;
}

// Les choix d'une réponse (2026-12-11) : quand un agent finit sur une
// question et une courte liste d'options, chaque option devient un bouton.
// Un toucher met l'option dans la zone de saisie, sans l'envoyer : on relit,
// on complète au besoin, on envoie. Rien n'est deviné au-delà : il faut une
// liste finale de 2 à 6 options courtes, et un « ? » juste avant ou juste
// après elle.
function choixDeReponse(texte) {
  const lignes = String(texte || "").replace(/\r\n?/g, "\n").split("\n");
  let fin = lignes.length;
  while (fin > 0 && !lignes[fin - 1].trim()) fin -= 1;
  // Une phrase de clôture, courte, peut suivre la liste.
  let apres = "";
  let k = fin;
  while (k > 0 && lignes[k - 1].trim() && !MD_ITEM.test(lignes[k - 1])) k -= 1;
  if (k < fin && k > 0) {
    apres = lignes.slice(k, fin).join(" ");
    if (apres.length > 200) return null;
    fin = k;
    while (fin > 0 && !lignes[fin - 1].trim()) fin -= 1;
  }
  let debut = fin;
  while (debut > 0 && lignes[debut - 1].trim() && MD_ITEM.test(lignes[debut - 1])) debut -= 1;
  const items = lignes.slice(debut, fin).map((l) => MD_ITEM.exec(l)).filter((m) => m && !m[1].length);
  if (items.length !== fin - debut || items.length < 2 || items.length > 6) return null;
  let avant = debut;
  while (avant > 0 && !lignes[avant - 1].trim()) avant -= 1;
  const question = (avant > 0 ? lignes[avant - 1] : "") + " " + apres;
  if (!question.includes("?")) return null;
  const choix = items.map((m) => {
    const nu = texteNuMd(m[3]);
    return { libelle: nu, valeur: /^\d/.test(m[2]) ? `${parseInt(m[2], 10)}. ${nu}` : nu };
  });
  if (choix.some((c) => !c.libelle || c.libelle.length > 160)) return null;
  return choix;
}

function choixEnHtml(choix) {
  return `<div class="choix-reponse" role="group" aria-label="Répondre par un choix">`
    + choix.map((c) => `<button type="button" class="choix" data-choix="${attribut(c.valeur)}" title="${attribut(c.valeur)}">${echapper(c.valeur)}</button>`).join("")
    + `</div>`;
}

// Ce que la synthèse vocale lit : le texte, pas ses signes de mise en page.
function texteAEcouter(texte) {
  const lignes = String(texte || "").split("\n");
  const dit = [];
  let dansCode = false;
  for (const ligne of lignes) {
    // Un bloc de code ne se lit pas signe à signe : il s'annonce.
    if (MD_FENCE.test(ligne)) { if (!dansCode) dit.push("Bloc de code."); dansCode = !dansCode; continue; }
    if (dansCode) continue;
    if (separateurDeLigne(ligne)) continue;
    let l = ligne.replace(MD_TITRE, "$2").replace(/^\s*>\s?/, "").replace(/^(\s*)[-*+]\s+(\[[ xX]\]\s+)?/, "$1");
    if (MD_FILET.test(l)) continue;
    if (l.includes("|")) l = cellulesDeLigne(l).join(", ");
    dit.push(texteNuMd(l));
  }
  return dit.join("\n");
}


function rendreTour(tour, index, agentSession) {
  // US-84 (phase 27) : le fil est un dialogue — le message envoyé s'affiche
  // dans sa bulle, à gauche, avant celle de l'agent.
  const heure = heureDe(tour.horodatage);
  // Un tour délégué n'est pas votre message : sa consigne a été rédigée par
  // l'agent de la conversation, et elle est dite comme telle.
  const delegue = tour.agent && agentSession && tour.agent !== agentSession;
  // T2b : un tour de réveil n'est pas la parole de la personne non plus — c'est
  // le compte rendu d'un sous-agent qui revient. La bulle le dit, sinon on
  // croirait s'être parlé à soi-même.
  const reveil = tour.reveil && typeof tour.reveil === "object" ? tour.reveil : null;
  // T3a du courrier : un message reçu n'est pas un compte rendu de sous-agent.
  // Il vient d'un autre agent, par la boîte, et la bulle le nomme pour ce qu'il
  // est — sinon la personne lirait « sous-agent » là où personne n'a délégué.
  const courrier = reveil && Array.isArray(reveil.courrier) ? reveil.courrier : null;
  // O6 (US-119) : une relance de l'orchestrateur est signée, jamais confondue
  // avec un message de la personne ni avec un compte rendu.
  const relance = reveil && reveil.orchestrateur && typeof reveil.orchestrateur === "object" ? reveil.orchestrateur : null;
  const quiReveil = relance
    ? `Orchestrateur · ${relance.corrige ? "réécrit et validé" : "validé"} par vous${heure ? ` · ${heure}` : ""}`
    : courrier
    ? `Courrier reçu · ${courrier.length} message${courrier.length > 1 ? "s" : ""}${heure ? ` · ${heure}` : ""}`
    : reveil && reveil.commande
      ? `${reveil.silence ? "Commande silencieuse, elle continue" : reveil.ci ? "Surveillance de CI réglée" : "Commande réglée"}${reveil.tache ? ` · ${echapper(enUneLigne(reveil.tache))}` : ""}${heure ? ` · ${heure}` : ""}`
    : reveil
      ? `Compte rendu d'un sous-agent${reveil.tache ? ` · ${echapper(enUneLigne(reveil.tache))}` : ""}${heure ? ` · ${heure}` : ""}`
      : "";
  const etiquetteReveil = relance
    ? "message de l'orchestrateur"
    : courrier
    ? `courrier reçu : ${courrier.length} message${courrier.length > 1 ? "s" : ""}`
    : reveil && reveil.commande
    ? `${reveil.silence ? "silence" : "résultat"} d'une commande${reveil.tache ? ` : ${enUneLigne(reveil.tache)}` : ""}`
    : `compte rendu d'un sous-agent${reveil && reveil.tache ? ` : ${enUneLigne(reveil.tache)}` : ""}`;
  // Un tour qui porte un `affichage` montre la demande de la personne, jamais
  // la consigne complète envoyée au modèle. `qui: "boucle"` ne vient plus que
  // des tours de l'ancienne boucle d'équipe (retirée en O0), relus du disque.
  const affichage = tour.affichage && typeof tour.affichage === "object" ? tour.affichage : null;
  const vous = affichage
    ? (affichage.qui === "boucle"
      ? `<div class="demande-deleguee" role="group" aria-label="boucle d'équipe"><div class="qui">Boucle d'équipe${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(String(affichage.texte || ""))}</div></div>`
      : `<div class="bulle-vous" role="group" aria-label="Vous"><div class="qui">Vous${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(String(affichage.texte || ""))}</div></div>`)
    : relance
    ? `<div class="bulle-reveil" role="group" aria-label="${attribut(etiquetteReveil)}"><div class="qui">${quiReveil}</div>`
      + `<div class="bulle-texte">${echapper(String(relance.texte || ""))}</div>`
      + `<div class="aide">Pourquoi : ${echapper(String(relance.cause || ""))} (${echapper(EVENEMENTS_ORCHESTRATEUR[relance.evenement] || String(relance.evenement || ""))}, niveau ${echapper(String(relance.niveau || ""))})</div>`
      + `</div>`
    : reveil
    ? `<div class="bulle-reveil" role="group" aria-label="${attribut(etiquetteReveil)}"><div class="qui">${quiReveil}</div>`
      // 2026-11-18 : le message remis à l'agent recopie la tâche, déjà portée
      // par la carte du sous-agent — long, il se replie, né replié.
      + (pliOuvertParDefaut(tour.instruction || "")
        ? `<div class="bulle-texte">${echapper(tour.instruction || "")}</div>`
        : pliInfos(`w${index}`, "Le compte rendu remis à l'agent", `<div class="bulle-texte">${echapper(tour.instruction || "")}</div>`, tour.instruction))
      + `</div>`
    : delegue
      ? `<div class="demande-deleguee" role="group" aria-label="${attribut(`${agentSession} a demandé à ${tour.agent}`)}"><div class="qui">${echapper(agentSession)} a demandé à ${echapper(tour.agent)}${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(tour.instruction || "")}</div></div>`
      : `<div class="bulle-vous" role="group" aria-label="Vous"><div class="qui">Vous${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(tour.instruction || "")}</div></div>`;
  // Un tour qui a échoué sans rien recevoir ne laisse pas de bulle d'agent
  // vide à l'écran : seule l'erreur se montre (phase 18, tranche MÉMOIRE).
  // Sauf s'il a une délégation non conduite à dire : cette note est du contenu,
  // pas un ornement de la réponse — un tour qui échoue après une délégation
  // native ne doit pas l'avaler (relecture adverse, PR #129, point 2).
  if (tour.erreur && !tour.reponse && !tour.raisonnement && !tour.permission && !tour.delegation && !tour.sous_agent
    && !(tour.commandes_longues || []).length && !(tour.delegations_non_conduites || []).length) {
    return vous + erreurEnHtml(tour.erreur, `e${index}`) + limiteEnHtml(tour) + boutonReprise(tour, index) + boutonsRelais(tour, index);
  }
  // un tour, complet — repris tel quel qu'il soit seul (Phase 1) ou l'un
  // de plusieurs (Phase 3, US-9) : rien ne change dans son propre rendu,
  // seul le nombre de fois qu'on l'appelle change. `agentSession` permet de
  // signaler un tour délégué (Phase 4, US-10) : son propre agent diffère de
  // celui de la session qui le contient.
  const quiAgent = tour.agent && tour.agent !== agentSession
    ? `${echapper(tour.agent)} · délégué`
    : echapper(tour.agent || agentSession || "agent");
  // Q9 de la vision (2026-11-20) : ce que lit un modèle distant part chez son
  // fournisseur — l'en-tête le dit à chaque tour, carte ou pas.
  const distant = !!(dernierFil && dernierFil.modele_local === false);
  const entete = `${quiAgent}${distant ? ` · <span class="marque-distant" title="Ce que ce modèle lit part chez son fournisseur">modèle distant</span>` : ""}${heure ? ` · ${heure}` : ""}`;
  // Ce que l'interface dit du tour (changement de version, reprise…) passe
  // entre les bulles, en pastille centrée : ce n'est la parole de personne.
  let html = vous;
  (tour.avis || []).forEach((avis, i) => {
    html += avisEnHtml(String(avis), `v${index}-${i}`);
  });
  html += `<div class="panel bulle-agent" role="group" aria-label="${attribut(tour.agent || agentSession || "agent")}"><div class="panel-head">${entete}`;
  // « Écouter » n'existe que si la synthèse vocale est configurée, et seulement
  // sur un tour qui a quelque chose à lire : un bouton muet est un mensonge.
  if (tour.reponse && voixEtat.ecoute && voixEtat.ecoute.disponible) {
    html += `<button class="ecouter" type="button" data-ecouter="${index}" aria-disabled="${lecturePreparee}">Écouter</button>`;
  }
  html += `</div>`;

  if (tour.raisonnement) {
    html += `<details class="reasoning-fold"${ouvertSi(`r${index}`)} data-pli="r${index}"><summary>Raisonnement</summary><div class="reasoning-body">${echapper(tour.raisonnement)}</div></details>`;
  } else if (tour.termine) {
    html += `<div class="reasoning-absente">Ce modèle ne fournit pas de raisonnement.</div>`;
  }

  // DESIGN §5 (signal « travail en cours », 2026-12-08) : tant que le tour
  // n'est pas fini, trois points ondulent dans la bulle — avant la réponse
  // (l'agent réfléchit), puis à sa suite (il écrit). Le « … » reste dans le
  // texte, lu par un lecteur d'écran et par qui ne voit pas l'animation.
  const enCours = !tour.termine && !tour.arrete && !tour.erreur;
  // Chaque morceau reçu redessine la bulle : la phase de l'onde se cale sur
  // l'horloge (délai négatif) pour que les points ne repartent pas de zéro à
  // chaque fois et semblent figés. Pas de région vivante : recréée à chaque
  // morceau, elle ferait répéter l'annonce au lecteur d'écran.
  const points = (dit) => `<span class="points-travail" data-dit="${dit}" style="--phase:-${Date.now() % 1400}ms"><span class="points-texte">${dit}…</span><i aria-hidden="true"></i><i aria-hidden="true"></i><i aria-hidden="true"></i></span>`;
  const reponse = reponseEnHtml(tour.reponse);
  html += `<div class="panel-body">${reponse
    ? reponse + (enCours ? points("L'agent écrit") : "")
    : (tour.arrete ? "" : (enCours ? points("L'agent réfléchit") : "…"))}</div></div>`;
  // Les choix ne se proposent qu'au dernier tour fini : une fois répondu, ils
  // disparaissent avec le tour suivant.
  const choix = tour.termine && !tour.erreur && !tour.arrete
    && (!dernierEtat || !dernierEtat.tours || index === dernierEtat.tours.length - 1)
    ? choixDeReponse(tour.reponse) : null;
  if (choix) html += choixEnHtml(choix);
  // Phase 29 (US-86) : un tour arrêté n'est pas une erreur — ce qu'il a
  // produit reste au-dessus, et le fil dit pourquoi il s'est arrêté là.
  if (tour.arrete) {
    html += `<div class="avis-tour tour-arrete" role="note">Arrêté par l'utilisateur.</div>`;
  }

  if (tour.erreur) {
    html += erreurEnHtml(tour.erreur, `e${index}`) + limiteEnHtml(tour);
  }

  if (tour.permission) {
    const p = tour.permission;
    if (p.statut === "en_attente") {
      const chemins = (p.chemins || []).map((c) => `<span class="path">${echapper(c)}</span>`).join(", ");
      const change = dernierEtat && dernierEtat.niveau && p.niveau && dernierEtat.niveau !== p.niveau;
      html += `<div class="action-card carte-accord">
        <div class="carte-titre"><strong>L'agent ${echapper(tour.agent || "")} demande votre accord</strong></div>
        ${ligneDeCarte("Pourquoi cette carte", p.motif || (p.niveau ? `au niveau ${p.niveau}, ce genre de demande attend votre accord` : ""))}
        ${p.commande ? ligneExplication(p.explication) : ligneDeCarte("Ce que l'agent veut faire", enUneLigne(p.titre, 200))}
        ${(p.champs || []).map((c) => ligneDeCarte(echapper(c.libelle), c.texte)).join("")}
        ${chemins ? `<div>Fichiers : ${chemins}</div>` : ""}
        ${(p.consequences || []).map((c) => `<div class="action-motif">⚠ ${echapper(c)}</div>`).join("")}
        ${change ? `<div class="action-niveau">Demandée au niveau ${echapper(p.niveau)} ; la conversation est maintenant en ${echapper(dernierEtat.niveau)}.</div>` : ""}
        ${p.commande ? pliCommande(`p${index}c`, p.commande, p.commande_longueur) : ""}
        ${p.contenu ? pliCommande(`p${index}d`, p.contenu, p.contenu_longueur, "demande") : ""}
        ${p.apercu ? pliInfos(`p${index}`, "Aperçu de la demande", `<pre class="action-apercu">${echapper(p.apercu)}</pre>`, p.apercu) : ""}
        <div>
          <button data-decision="refuser" data-permission="${attribut(p.id)}">Refuser</button>
          <button class="accent" data-decision="accepter" data-permission="${attribut(p.id)}">Accepter</button>
        </div>
      </div>`;
    } else if (p.statut === "hors_zone") {
      html += `<div class="action-hors-zone">Demande refusée d'office — ${echapper(p.raison || "elle sort des zones autorisées pour cet agent.")}</div>`;
    } else if (p.statut === "acceptee_auto") {
      const chemins = (p.chemins || []).map((c) => `<span class="path">${echapper(c)}</span>`).join(", ");
      // 2026-11-17 (retour de Kev sur #236) : la commande autorisée du niveau
      // autonome peut être un heredoc multi-lignes — l'étaler dans la pastille
      // la rend illisible. La pastille garde la décision ; la commande vit
      // sous un pli, **né replié** (elle est longue par nature), cliquable,
      // son état mémorisé comme les autres plis (`data-pli`).
      html += `<div class="action-decidee">Accordée automatiquement (niveau ${echapper(p.niveau || "")}) — ${echapper(titreDeDecision(p))}${chemins ? ` sur ${chemins}` : ""}</div>`
        + (p.commande
          ? `<details class="pli-info" data-pli="${attribut(`z${index}`)}"${ouvertSi(`z${index}`)}><summary>La commande autorisée</summary><pre class="action-apercu">${echapper(p.commande)}</pre></details>`
          : "");
    } else if (p.statut === "expiree") {
      html += `<div class="action-decidee">Demande expirée — personne n'a tranché, donc l'agent n'a pas eu le droit d'agir.</div>`;
    } else {
      html += `<div class="action-decidee">Demande ${p.statut === "acceptee" ? "acceptée" : "refusée"}.</div>`;
    }
  }

  // H5 (harnais d'outils) : une ligne par appel — la carte de permission ne
  // garde que la dernière demande du tour.
  if (tour.appels_harnais && tour.appels_harnais.length) {
    html += pliInfos(`a${index}`, `Outils du harnais (${tour.appels_harnais.length})${distant ? " · modèle distant" : ""}`,
      `<ul class="appels-harnais">${tour.appels_harnais.map((a) => `<li>${echapper(a.nom)} <code>${echapper(a.cible)}</code> — ${echapper(a.issue)}</li>`).join("")}</ul>`,
      tour.appels_harnais.map((a) => `${a.nom} ${a.cible} ${a.issue}`).join("\n"));
  }
  // Sur le dernier tour seulement : « continuer » deux fois ne relance pas
  // deux tours (le bouton disparaît dès que le suivant existe).
  const dernierTour = !dernierEtat || !dernierEtat.tours || index === dernierEtat.tours.length - 1;
  html += boutonReprise(tour, index);
  html += boutonsRelais(tour, index);
  if ((tour.plafond_harnais || tour.boucle_harnais) && tour.termine && dernierTour) {
    const raison = tour.boucle_harnais ? "Boucle d'outils détectée" : "Plafond d'appels atteint";
    html += `<div class="avis-tour" role="note">${raison}.
      <button type="button" data-continuer-harnais="1">Continuer</button></div>`;
  }

  // H4 (harnais d'outils) : la commande que l'interface fait tourner pour un
  // modèle direct, sa sortie au fil de l'eau, et de quoi l'arrêter.
  if (tour.terminal) {
    const c = tour.terminal;
    const etat = c.en_cours ? "en cours" : (c.cause ? c.cause : `code de sortie ${c.code}`);
    html += `<div class="action-card commande-harnais">
      <div>Commande — ${echapper(etat)}</div>
      ${pliInfos(`c${index}`, "La commande et sa sortie",
        `<pre class="action-apercu">${echapper(c.commande || "")}</pre>`
        + `<pre class="action-apercu sortie-commande">${echapper(c.sortie || "")}</pre>`,
        `${c.commande || ""}\n${c.sortie || ""}`)}
      ${c.en_cours ? `<div><button data-arreter-commande="1" type="button">Arrêter la commande</button></div>` : ""}
    </div>`;
  }

  if (tour.sous_agent) html += rendreSousAgent(tour.sous_agent);
  html += (tour.commandes_longues || []).map(rendreCommandeLongue).join("");

  // T2 du courrier : le bloc ```message du tour est devenu une carte. Elle
  // s'affiche ici, à la place du bloc dans le fil — le texte de la réponse ne
  // le contient plus.
  if (tour.courrier) html += carteDeMessage(tour.courrier, tour.id);
  if (tour.tache) html += carteDeTache(tour.tache, tour.id);
  // T3 de la carte réseau : une liste, à part de la carte d'écriture.
  // Protégé : un script manquant ne doit pas faire tomber tout le fil.
  if (tour.cartes_reseau && tour.cartes_reseau.length && typeof cartesReseau === "function") {
    html += cartesReseau(tour.cartes_reseau, tour.id);
  }

  // T3b du courrier : un message reçu par ce tour se traite ici. La carte vit
  // sous la bulle qui l'a reçu — pas de panneau du courrier (cadrage, Q4) — et
  // elle ne propose le geste que pour les messages qui ne sont pas déjà traités.
  if (tour.reveil && tour.reveil.courrier) {
    html += carteDeCourrierRecu(tour.reveil.courrier, tour.reveil.traites, tour.id);
  }

  // M4 (US-105) : la fin de ce tour a rattaché la conversation au carnet
  // qu'elle a créé — ou dit pourquoi elle ne l'a pas fait (jamais deviné).
  html += coupureEnHtml(tour);
  if (tour.rattachement && typeof tour.rattachement === "object") {
    const r = tour.rattachement;
    if (r.refus) {
      const carnets = (r.carnets || []).map((c) => `<code>${echapper(String(c))}</code>`).join(", ");
      html += `<div class="rattachement rattachement-refuse" role="note">${echapper(String(r.refus))}${carnets ? ` Carnets : ${carnets}.` : ""}</div>`;
    } else if (r.carnet) {
      html += `<div class="rattachement" role="note">Conversation rattachée au chantier <strong>${echapper(String(r.projet || ""))}</strong> — carnet ${echapper(String(r.titre || r.carnet))}</div>`;
    }
  }

  // T1 : une délégation que l'interface n'a pas conduite. Le harness a lancé
  // son sous-agent lui-même : pas de carte (rien n'est suivi ici), pas de
  // bouton (rien n'a été demandé — il n'y a donc rien à valider après coup),
  // et pas de place prise dans « un à la fois ». Une phrase, pour que « l'agent
  // a délégué » ne se lise pas comme « l'interface l'a fait ».
  for (const delegation of tour.delegations_non_conduites || []) {
    html += `<div class="delegation-non-conduite" role="note">Délégation que l'interface n'a pas conduite — l'agent a lancé lui-même son outil <code>${echapper(delegation.outil || "?")}</code>${delegation.titre ? ` (${echapper(delegation.titre)})` : ""}. Elle n'est pas décomptée et son déroulement n'est pas suivi ici.</div>`;
  }

  if (tour.delegation) {
    if (tour.delegation.statut === "acceptee") {
      html += `<div class="delegation-info">→ a délégué à <strong>${echapper(tour.delegation.agent)}</strong> (${echapper(tour.delegation.fournisseur)}/${echapper(tour.delegation.modele)})</div>`;
    } else {
      html += `<div class="delegation-refusee">Délégation refusée — l'agent « ${echapper(tour.delegation.agent)} » n'existe pas dans le coffre.</div>`;
    }
  }

  return html;
}

// Phase 28 : un pli ouvert le reste. Le fil se redessine à chaque événement
// d'un tour en cours ; sans mémoire, chaque rendu refermait le pli qu'on venait
// d'ouvrir. La clé porte la conversation : un index de tour n'a de sens que
// dans la sienne — celle **rendue** à l'écran, pas la courante, qui peut avoir
// changé pendant un appel. Le clic est traité par le routeur du fil, plus bas.
const plisOuverts = new Map();
let sessionRendue = "";
function clePli(cle) { return `${sessionRendue}:${cle}`; }
// `defaut` : l'état du pli à sa première apparition — les plis d'information
// (2026-11-17) naissent ouverts quand ils sont courts. Un clic explicite le
// remplace, dans un sens comme dans l'autre : fermé, il ne se rouvre pas au
// rendu suivant, ouvert, il ne se referme pas.
function ouvertSi(cle, defaut = false) {
  if (plisOuverts.has(clePli(cle))) return plisOuverts.get(clePli(cle)) ? " open" : "";
  return defaut ? " open" : "";
}
// Le clic, pas l'événement « toggle » : celui-ci arrive après coup, et un rendu
// glissé entre les deux rouvrirait le pli qu'on vient de fermer.
function basculerPli(pli) {
  plisOuverts.set(clePli(pli.dataset.pli), !pli.open);
}
// Une conversation réinitialisée repart du tour 0, une supprimée n'a plus de
// tours : leurs plis s'oublient, sans quoi un tour neuf naîtrait ouvert.
function oublierPlis(idSession) {
  for (const cle of [...plisOuverts.keys()]) if (cle.startsWith(`${idSession}:`)) plisOuverts.delete(cle);
}

// Un pli d'information (2026-11-17) : Commande du harnais, outils appelés,
// suivi d'un sous-agent, aperçus d'une demande — tout ce qui informe sans être
// la parole de l'agent, et qui prend sur le fil une place que la personne fait
// à peine mieux que deviner. Replié d'un clic ; replié **par défaut** dès que
// le contenu est long (plus de six lignes, ou plus de 400 caractères), le
// libellé reste seul visible. L'état survit aux rendus par `data-pli`.
const PLI_LONG_LIGNES = 6;
const PLI_LONG_CARACTERES = 400;
function pliOuvertParDefaut(texte) {
  if (!texte) return true;
  return texte.split("\n").length <= PLI_LONG_LIGNES && texte.length <= PLI_LONG_CARACTERES;
}

// 2026-11-18 (retour de Kev, capture du fil) : le titre d'une commande
// autorisée **est** souvent la commande elle-même — la pastille l'étalait,
// puis le pli la redonnait. La pastille garde une ligne : le titre s'il est
// court et dit autre chose que la commande, sinon « une commande (N lignes) ».
const TITRE_COURT = 100;
function titreDeDecision(p) {
  const titre = String(p.titre || "").trim();
  const commande = String(p.commande || "").trim();
  if (titre && titre !== commande && titre.length <= TITRE_COURT && !titre.includes("\n")) return titre;
  if (!commande) return titre.length > TITRE_COURT ? titre.slice(0, TITRE_COURT) + "…" : titre;
  const lignes = commande.split("\n").length;
  return lignes > 1 ? `une commande (${lignes} lignes)` : "une commande";
}

// Une ligne courte tirée d'un long texte : l'en-tête d'une bulle ou d'une
// carte ne répète jamais une tâche entière (2026-11-18).
function enUneLigne(texte, max = 80) {
  const t = String(texte || "").replace(/\s+/g, " ").trim();
  return t.length > max ? t.slice(0, max) + "…" : t;
}

// 2026-11-19 (retour de Kev) : un tour coupé par un redémarrage ne se rejoue
// pas seul — en niveau autonome, refaire des commandes sans décision serait
// un risque. Sur le **dernier** tour seulement, un bouton relance l'agent
// sur la même demande, en lui disant ce qui s'est passé.
function boutonReprise(tour, index) {
  const dernier = !dernierEtat || !dernierEtat.tours || index === dernierEtat.tours.length - 1;
  if (!tour.interrompu || !dernier) return "";
  return `<div class="avis-tour" role="note">Ce tour a été coupé par un redémarrage.
    <button type="button" data-reprendre-tour="${attribut(String(index))}">Reprendre</button></div>`;
}

// Quotas et relais, R1 (US-95) : le dernier tour en erreur se relaie d'un clic —
// vers une autre version du même agent, ou vers la même dans une session
// neuve. Jamais sans ce clic. Le tour d'un autre agent, un réveil, un tour
// affiché autrement que son instruction ou un tour coupé par un redémarrage
// (« Reprendre ») n'en portent pas.
function boutonsRelais(tour, index) {
  const s = dernierEtat;
  if (!s || !tour.erreur || !tour.termine || tour.interrompu || tour.reveil || tour.affichage) return "";
  if (!s.tours || index !== s.tours.length - 1) return "";
  if (tour.agent && tour.agent !== s.agent) return "";
  const autres = (versionsConnues || []).filter((v) => v.agent === s.agent && v.id !== s.version_id
    && !v.outil_disparu && !v.orpheline);
  const choix = autres.length
    ? `<select data-relayer-version aria-label="Version qui reprend">${autres.map((v) => `<option value="${attribut(v.id)}">${echapper(v.nom)}</option>`).join("")}</select>
      <button type="button" data-relayer="autre" data-relayer-tour="${attribut(String(index))}">Continuer avec cette version</button>`
    : "";
  const meme = s.version_id
    ? `<button type="button" data-relayer="meme" data-relayer-tour="${attribut(String(index))}">Repartir à neuf, même version</button>`
    : "";
  if (!choix && !meme) return "";
  return `<div class="avis-tour relayer-tour" role="group" aria-label="Relayer la conversation">Reprendre cette demande ailleurs — la transcription et le carnet suivent :
    ${choix} ${meme}</div>`;
}

// Le message d'un tour repris : la demande d'origine, et ce qui l'a coupée —
// l'agent vérifie ce qui est déjà fait plutôt que de tout refaire.
function instructionDeReprise(tour) {
  return "L'interface a redémarré pendant ton tour précédent : il a été coupé avant la fin. "
    + "Reprends cette demande là où tu en étais — vérifie d'abord ce qui est déjà fait, ne le refais pas.\n\n"
    + "Demande d'origine :\n" + String(tour.instruction || "");
}

// Un avis du tour (2026-11-17) : court, il reste la pastille d'entre les bulles
// — rien ne change pour lui. Long, il devient un pli d'information : son début
// seul reste visible, le reste se déplie d'un clic. Les avis reviennent à
// chaque tour (modèle non tenu, MCP non transmis…) et c'est leur répétition
// qui pollue le fil.
const AVIS_COURT = 160;
function avisEnHtml(avis, cle) {
  if (pliOuvertParDefaut(avis)) {
    return `<div class="avis-tour" role="note">${echapper(avis)}</div>`;
  }
  const debut = avis.length > AVIS_COURT ? avis.slice(0, AVIS_COURT) + "…" : avis;
  return pliInfos(cle, debut, `<div class="avis-tour" role="note">${echapper(avis)}</div>`, avis);
}

// R2 (quotas et relais, US-97) : la limite lue par le serveur, hors du pli de
// l'erreur. Une heure qu'il n'a pas su lire n'est pas devinée ici : la phrase
// brute s'affiche à sa place.
function limiteEnHtml(tour) {
  const l = tour.limite;
  if (!l || typeof l !== "object") return "";
  const dit = l.heure
    ? `Limite atteinte, reprise possible à ${echapper(l.heure)}.`
    : `Limite atteinte, heure de reprise non lue : « ${echapper(l.texte || "")} ».`;
  return `<div class="avis-tour limite-tour" role="status">${dit}</div>`;
}

// Une erreur du tour, même règle : longue, elle se replie sous son libellé.
function erreurEnHtml(erreur, cle) {
  const texte = String(erreur || "");
  if (pliOuvertParDefaut(texte)) return `<div class="erreur">${echapper(texte)}</div>`;
  return pliInfos(cle, "Erreur", `<div class="erreur">${echapper(texte)}</div>`, texte);
}
// Le libellé est **échappé ici** (dette relevée par le contradicteur à la
// relecture de #234) : un résumé forgé plus tard avec du texte venu d'un tour
// ne doit pas y mettre du HTML. Les appelants passent du texte, pas du balisage.
function pliInfos(cle, resume, corpsHtml, texteBrut) {
  return `<details class="pli-info" data-pli="${attribut(cle)}"${ouvertSi(cle, pliOuvertParDefaut(texteBrut))}>`
    + `<summary>${echapper(resume)}</summary>${corpsHtml}</details>`;
}

// Une carte se lit sans être initié (demande de l'utilisateur, 2026-12-27) : la
// raison et la conséquence viennent de l'interface, qui a lu la commande ;
// l'explication vient de l'agent, et la carte le dit, car il peut se tromper.
function ligneDeCarte(libelle, texte) {
  return texte ? `<div><span class="carte-libelle">${libelle} :</span> ${echapper(texte)}</div>` : "";
}
function ligneExplication(explication) {
  return explication ? ligneDeCarte("Ce que l'agent dit faire", explication)
    : `<div class="carte-libelle">L'agent n'a pas expliqué cette action.</div>`;
}
// Toujours née repliée, même courte. Une coupure se dit hors du pli : accepter
// sans avoir pu tout lire est un choix, pas une surprise.
function pliCommande(cle, commande, longueur, quoi = "commande") {
  const lignes = commande.split("\n").length;
  const coupee = longueur > commande.length
    ? `<div class="action-motif">⚠ ${quoi === "commande" ? "Commande" : "Demande"} trop longue pour être montrée en entier : ${commande.length.toLocaleString("fr-FR")} caractères sur ${longueur.toLocaleString("fr-FR")}.</div>` : "";
  return `${coupee}<details class="pli-info" data-pli="${attribut(cle)}"${ouvertSi(cle)}><summary>Voir la ${quoi} (${lignes} ligne${lignes > 1 ? "s" : ""})</summary>`
    + `<pre class="action-apercu">${echapper(commande)}</pre></details>`;
}

// Phase 22, B1 : la carte d'un sous-agent. Le choix de version survit aux
// rendus (la page se redessine à chaque événement du fil).
const choixSousAgent = {};
// R3 : la version choisie pour relancer une carte à sa limite, gardée de même.
const choixRelance = {};
// Depuis la décision du 2026-11-14, le **niveau de la version** est
// l'unique réglage de permission : plus de choix « peut écrire » sur la carte.
// `cartesSousAgent` garde la dernière carte rendue pour que le clic sache à
// quelle version il parle.
const cartesSousAgent = {};
const ISSUES_SOUS_AGENT = {
  termine: "terminé", refusee: "refusé", arrete: "arrêté", expiree: "délai dépassé",
  erreur: "en échec", interrompu: "interrompu", limite: "limite atteinte",
};

// R3 (quotas et relais, US-98) : un sous-agent à sa limite le dit avec l'heure
// lue par le serveur, et se relance d'un clic sur une autre version — même
// ticket. Le choix et le bouton restent hors du pli : décider ne demande pas
// de déplier. Une carte déjà relancée ne propose plus rien.
function issueSousAgent(c) {
  if (c.statut !== "limite") return ISSUES_SOUS_AGENT[c.statut] || c.statut;
  const heure = c.limite && c.limite.heure;
  return heure ? `limite atteinte, reprise à ${heure}` : "limite atteinte, heure de reprise non lue";
}

function relanceSousAgent(c) {
  if (c.statut !== "limite") return "";
  if (c.relancee) {
    return `<div class="aide" data-sous-agent-relancee="${attribut(c.id)}">Relancé sur une autre version.</div>`;
  }
  const autres = (c.versions || []).filter((v) => v.lancable && v.id !== c.version_id);
  if (!autres.length) return `<div class="aide">Aucune autre version lançable pour reprendre ce ticket.</div>`;
  // Relecture de R3 (MOYEN) : le clic valide d'office — il porte donc sur ce
  // que la carte normale montre avant « Valider » : MCP, droit, bac, web.
  const v = autres.find((x) => x.id === choixRelance[c.id]) || autres[0];
  const ouIlVit = [mcpDeVersion(v), droitDEcrire(v), situationDuBac(v), webBloque(v)].filter(Boolean).join("\n");
  return `<div class="avis-tour relayer-tour" role="group" aria-label="Relancer le sous-agent">
    <select data-relancer-version="${attribut(c.id)}" aria-label="Version qui reprend">${autres.map((x) =>
      `<option value="${attribut(x.id)}"${x.id === v.id ? " selected" : ""}>${echapper(x.nom)}</option>`).join("")}</select>
    <button type="button" data-relancer-sous-agent="${attribut(c.id)}">Relancer avec cette version</button>
    ${pliInfos(`${c.id}-r`, "Où vit ce sous-agent", `
    <div>MCP : ${echapper(mcpDeVersion(v))}</div>
    <div data-relancer-droit="${attribut(c.id)}">${echapper(droitDEcrire(v))}</div>
    <div class="aide" data-relancer-bac="${attribut(c.id)}">${echapper(situationDuBac(v))}</div>
    ${webBloque(v) ? `<div class="aide">${echapper(webBloque(v))}</div>` : ""}`, ouIlVit)}</div>`;
}

function versionChoisie(c) {
  const id = choixSousAgent[c.id] ?? c.version_id;
  return (c.versions || []).find((v) => v.id === id) || null;
}

// Ce que la carte, une fois décidée, dit du droit : le niveau de la version
// qui l'a courue, porté par la carte (décision du 2026-11-14). Une carte
// refusée n'en dit pas — lui prêter un niveau serait raconter un tour qui n'a
// pas eu lieu.
function traceEcriture(c) {
  if (c.statut === "refusee") return "";
  return droitDEcrire({ niveau: c.niveau });
}

// Mesuré 2026-11-15 (campagne de relevé) : les ponts claude (claude-agent-acp)
// et vibe (vibe-acp) refusent à l'ouverture tout serveur MCP **stdio** — leur
// schéma n'accepte que « http »/« sse ». Aucun MCP stdio déclaré à ces deux
// ponts n'est donc transmis ; opencode accepte stdio (inchangé).
const PONTS_SANS_STDIO = { "acp:claude": "claude", "acp:vibe": "vibe" };

// Décision 2026-11-16 (option A) : la recherche web d'opencode est bloquée
// pour les sous-agents — la barrière met `webfetch`/`websearch` à `deny` à
// tous les niveaux. La carte le dit pour une version de ce pont.
function webBloque(v) {
  return v && v.outil === "acp:opencode"
    ? "Recherche web désactivée pour les sous-agents."
    : "";
}

function mcpDeVersion(v) {
  if (!v) return "choisissez une version";
  if (!v.mcp || !v.mcp.length) return "aucun";
  if (PONTS_SANS_STDIO[v.outil]) {
    // « non transmis », pas « transmis » : la campagne l'a mesuré, la carte le dit.
    return v.mcp.join(", ") + " — non transmis : ce pont n'accepte que des serveurs http/sse (mesuré), aucun MCP stdio ne lui est envoyé";
  }
  return v.mcp.join(", ");
}

// Bac selon le niveau (2026-11-16) : la carte dit, par version, où vit le
// sous-agent et par où passe son réseau. Dans le bac : coffre en lecture
// seule, aucun fichier écrit, réseau par le relais (journal). Hors bac :
// worktrees de l'agent, jamais le coffre (O2), réseau direct.
function situationDuBac(v) {
  if (!v) return "";
  // Isolation (2026-12-25) : sous quel utilisateur Linux il partira.
  const sous = v.utilisateur_linux ? ` — sous l'utilisateur Linux ${v.utilisateur_linux}` : "";
  if (v.bac) {
    return "Dans le bac (coffre en lecture, aucun fichier écrit, réseau par le relais)" + sous;
  }
  return "Hors bac (écrit dans les worktrees de son agent, jamais dans le coffre, réseau direct)" + sous;
}

// Tranche B2 : le texte « Droit d'écrire » de la carte, selon la version
// choisie. Cochée, le sous-agent charge le contrat du coffre et écrit dans ses
// règles ; sinon, la barrière mesurée en B0 s'applique et le doute sur les MCP
// et l'espace natif « execute » reste dit tel quel.
// Décision du 2026-11-14 : le **niveau** de la version est le seul réglage de
// permission d'un sous-agent — la case « peut écrire » disparaît. Le texte dit
// ce que la personne valide avant de cliquer.
function droitDEcrire(v) {
  if (!v) return "choisissez une version pour voir son niveau.";
  const NIVEAUX = {
    prudent: "Prudent : lecture seule — rien ne s'écrit, aucune commande ne part.",
    confiance: "Confiance : écriture de fichiers, chaque écriture validée ici, sur la carte — jamais de terminal.",
    autonome: "Autonome : écriture de fichiers et commandes libres, dans les limites du contrat du coffre. Seules les actions importantes sont validées ici, sur la carte.",
  };
  return NIVEAUX[v.niveau] || NIVEAUX.prudent;
}

// Tranche B2 : le suivi en direct d'un sous-agent en cours — fichiers lus,
// outils appelés, consommation du modèle. Un événement par ligne, le plus
// récent en dernier.
const STATUTS_OUTIL = { pending: "…", in_progress: "…", completed: "", failed: " — échoué" };

function rendreEvenements(evenements) {
  if (!evenements || !evenements.length) return "";
  const lignes = evenements.map((e) => {
    if (e.genre === "usage") {
      const conso = `${e.used ?? "?"} jetons` + (e.size ? ` sur ${Math.round(e.size / 1000)} k` : "");
      return `<li class="aide">${echapper(conso)}</li>`;
    }
    const statut = STATUTS_OUTIL[e.status] ?? "";
    const cible = e.chemin ? ` <span class="path">${echapper(e.chemin)}</span>` : "";
    return `<li>${echapper(e.title || e.kind || "outil")}${cible}${echapper(statut)}</li>`;
  });
  return `<ul class="suivi-sous-agent">${lignes.join("")}</ul>`;
}

// Le suivi d'un sous-agent en cours, en pli d'information : le fil garde sa
// hauteur pour la réponse, le détail s'ouvre d'un clic et le libellé dit
// combien d'événements attendent dedans.
function suiviEnPli(c) {
  const corps = rendreEvenements(c.evenements);
  if (!corps) return "";
  const texte = (c.evenements || []).map((e) =>
    e.genre === "usage" ? `${e.used ?? "?"} jetons` : `${e.title || e.kind || "outil"} ${e.chemin || ""}`).join("\n");
  return pliInfos(`${c.id}-e`, `Suivi du sous-agent (${c.evenements.length})`, corps, texte);
}

// T3b : les écritures demandées par le sous-agent. Chacune montre son chemin,
// sa zone, son diff et sa réponse. Une demande **en attente** arrête le
// sous-agent : la carte le dit, pour qu'une attente se lise comme une attente et
// non comme une panne. Rien n'est appliqué avant le clic — le sous-agent est
// bloqué sur sa question.
const ISSUES_ECRITURE = {
  attente: "En attente de votre accord",
  accordee: "Écrite",
  constatee: "Écrite, et constatée sur le disque",
  non_constatee: "Accordée, mais rien n'a changé sur le disque",
  refusee: "Refusée",
  expiree: "Expirée — personne n'a répondu",
};

function rendreEcritures(c) {
  const entrees = c.ecritures || [];
  if (!entrees.length) return "";
  const blocs = entrees.map((e) => {
    const tete = e.genre === "commande"
      ? `${e.motif ? ligneDeCarte("Pourquoi cette carte", e.motif) : ""}${ligneExplication(e.explication)}
        ${e.etat === "attente" ? (e.consequences || []).map((c) => `<div class="action-motif">⚠ ${echapper(c)}</div>`).join("") : ""}
        ${pliCommande(`${c.id}-${e.id}`, e.chemin || "", e.longueur)}`
      : `<div><code>${echapper(e.chemin || "")}</code>
      <span class="aide">zone ${echapper(e.zone || "")} · +${Number(e.plus || 0)} −${Number(e.moins || 0)}</span></div>`;
    const diff = e.diff
      ? `<details><summary>Voir l'aperçu</summary><pre class="diff" data-ecriture-diff="${attribut(e.id)}">${echapper(e.diff)}</pre></details>`
      : "";
    const attente = e.etat === "attente"
      ? `<div class="aide" data-ecriture-attente="${attribut(e.id)}">Le sous-agent attend votre accord : il ne peut pas continuer tant que vous n'avez pas répondu.</div>
        <div class="ecriture-actions">
          <button class="accent" data-ecriture-cle="${attribut(e.id)}" data-ecriture-carte="${attribut(c.id)}" data-ecriture-accord="1">${e.genre === "commande" ? "Lancer" : "Écrire"}</button>
          <button data-ecriture-cle="${attribut(e.id)}" data-ecriture-carte="${attribut(c.id)}" data-ecriture-accord="0">Refuser</button>
        </div>`
      : `<div class="aide" data-ecriture-issue="${attribut(e.id)}">${echapper(ISSUES_ECRITURE[e.etat] || e.etat || "")}${e.raison ? ` — ${echapper(e.raison)}` : ""}</div>`;
    return `<div class="ecriture" data-ecriture-etat="${attribut(e.etat)}">${tete}${diff}${attente}</div>`;
  }).join("");
  return `<div class="ecritures">${blocs}</div>`;
}

// 2026-11-18 : la tâche confiée peut faire des milliers de caractères (le
// journal recopié dans la consigne) — longue, elle se replie sous son début.
function tacheDeLaCarte(c) {
  const tache = String(c.tache || "");
  if (pliOuvertParDefaut(tache)) return `<div>Tâche : ${echapper(tache)}</div>`;
  return pliInfos(`${c.id}-t`, `Tâche : ${enUneLigne(tache)}`, `<div class="bulle-texte">${echapper(tache)}</div>`, tache);
}

// P5 (US-129) : la relecture d'une PR part sans carte, ou dit pourquoi elle en
// demande une. La phrase vient du serveur, qui a vérifié la PR.
function mentionRelecture(c) {
  const raison = (c.relecture || {}).raison;
  return raison ? `<div class="aide" data-sous-agent-relecture="${attribut(c.id)}">${echapper(raison)}</div>` : "";
}

// Réveil général (US-138) : une commande confiée à l'interface. La même carte que
// pour une commande ordinaire, puis une ligne avec « Arrêter », puis l'issue.
const ISSUES_COMMANDE = {
  arretee: "arrêtée", echeance: "arrêtée à l'échéance", interrompue: "interrompue", non_partie: "n'est pas partie",
  refusee: "refusée", expiree: "personne n'a répondu, elle n'est pas partie",
};
function enHeures(heures) {
  const minutes = Math.max(1, Math.round(heures * 60));
  return [minutes >= 60 && `${Math.floor(minutes / 60)} h`, minutes % 60 && `${minutes % 60} min`].filter(Boolean).join(" ");
}
// RG6 (US-92, US-93) : les contrôles d'une CI, un par ligne.
function etatDesControles(c) {
  return `<pre class="action-apercu sortie-commande">${echapper(c.fin || "(aucun contrôle vu pour l'instant)")}</pre>`;
}
function rendreCommandeLongue(c) {
  const id = attribut(c.id);
  const bouton = (geste, texte, accent = "") =>
    `<button type="button"${accent} data-commande-longue="${id}" data-geste="${geste}">${texte}</button>`;
  const commande = pliCommande(`l${c.id}`, String(c.commande || ""), c.commande_longueur);
  if (c.statut === "a_valider") {
    return `<div class="action-card carte-accord">
      <div class="carte-titre"><strong>${c.jusqu_au_succes ? "L'agent veut répéter une vérification chaque minute, puis être réveillé quand elle réussit" : "L'agent veut lancer une commande longue, puis être réveillé à la fin"}</strong></div>
      ${ligneDeCarte("Pourquoi cette carte", c.motif || (c.niveau ? `au niveau ${c.niveau}, ce genre de demande attend votre accord` : ""))}
      ${ligneExplication(c.explication)}
      ${(c.consequences || []).map((x) => `<div class="action-motif">⚠ ${echapper(x)}</div>`).join("")}
      ${c.echeance_heures ? `<div class="aide">Arrêtée d'office au bout de ${enHeures(c.echeance_heures)}</div>` : ""}
      ${commande}
      <div>${bouton("refuser", "Refuser")} ${bouton("accepter", "Accepter", ' class="accent"')}</div></div>`;
  }
  const quoi = echapper(enUneLigne(c.explication || c.commande, 120));
  const nonRemis = c.reveil ? `<div class="aide" data-reveil-non-remis="${id}">${echapper(String(c.reveil))}</div>` : "";
  if (c.statut === "en_cours") {
    const depuis = heureDe(c.lancee_le || c.posee_le);
    return `<div class="action-card commande-harnais">
      <div>${c.ci ? "CI surveillée" : c.jusqu_au_succes ? "Vérification répétée chaque minute" : "Commande en cours"}${depuis ? ` depuis ${depuis}` : ""} — ${quoi}</div>
      ${c.silence_signale_le ? `<div class="aide">Aucune sortie pendant au moins 30 min, constaté à ${heureDe(c.silence_signale_le)}</div>` : ""}
      ${c.echeance_le ? `<div class="aide">Arrêtée d'office à ${heureDe(c.echeance_le)}</div>` : ""}
      ${c.ci ? etatDesControles(c) : commande}<div>${bouton("arreter", "Arrêter")}</div></div>`;
  }
  if (c.ci) {
    return `<details class="sous-agent-fini"${ouvertSi(`l${c.id}f`)} data-pli="l${id}f"><summary>${echapper(c.statut === "finie" ? c.verdict : `Surveillance de CI ${ISSUES_COMMANDE[c.statut] || c.statut}`)} — ${quoi}</summary>
      ${c.raison ? `<div class="aide">${echapper(c.raison)}</div>` : ""}${etatDesControles(c)}</details>` + nonRemis;
  }
  const issue = c.statut === "finie"
    ? (c.code === 0 ? "terminée avec succès" : `terminée en échec (code ${c.code})`)
    : ISSUES_COMMANDE[c.statut] || String(c.statut);
  return `<details class="sous-agent-fini"${ouvertSi(`l${c.id}f`)} data-pli="l${id}f"><summary>${c.jusqu_au_succes ? "Vérification" : "Commande"} ${echapper(issue)} — ${quoi}</summary>
    ${c.raison ? `<div class="aide">${echapper(c.raison)}</div>` : ""}
    <pre class="action-apercu">${echapper(c.commande || "")}</pre>
    <pre class="action-apercu sortie-commande">${echapper(c.fin || "(aucune sortie)")}</pre></details>`
    + nonRemis;
}

function rendreSousAgent(c) {
  cartesSousAgent[c.id] = c;
  const chemins = (c.chemins || []).map((p) => `<span class="path">${echapper(p)}</span>`).join(", ");
  // Bac selon le niveau (2026-11-16) : la mention du réseau est **par
  // version** (voir `situationDuBac`), plus une ligne global sur la carte.
  const tete = `<div><strong>Sous-agent</strong> proposé par ${echapper(c.appelant || "l'agent")}</div>
    ${tacheDeLaCarte(c)}
    ${chemins ? `<div>Chemins : ${chemins}</div>` : ""}
    ${mentionRelecture(c)}`;
  const arreter = `<button data-sous-agent="${attribut(c.id)}" data-geste="arreter">Arrêter</button>`;
  if (c.statut === "en_file") {
    // T2 : la place est une file. Le rang dit où l'on est, pour qu'une attente
    // longue se lise comme une attente et non comme une panne.
    const rang = Number(c.rang || 0);
    const ou = rang > 1
      ? `${rang}e dans la file : un autre sous-agent travaille pour cette conversation, celui-ci attend qu'il ait fini.`
      : rang === 1 ? "Départ en cours…" : "En file…";
    return `<div class="action-card sous-agent">${tete}
      <div class="aide" data-sous-agent-rang="${attribut(c.id)}">${echapper(ou)}</div>
      <div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>
      <div>${arreter}</div></div>`;
  }
  if (c.statut === "proposee") {
    const v = versionChoisie(c);
    const options = (c.versions || []).map((x) =>
      `<option value="${attribut(x.id)}"${v && v.id === x.id ? " selected" : ""}${x.lancable ? "" : " disabled"}>`
      + `${echapper(x.nom)}${x.lancable ? "" : ` — ${echapper(x.raison)}`}</option>`).join("");
    // 2026-11-17 : les quatre lignes qui disent où vit le sous-agent choisi
    // (MCP, droit, bac, web) forment un pli d'information — le message du pont
    // sans stdio, à lui seul, dépasse une ligne d'écran. Choix de version et
    // boutons restent hors du pli : décider ne doit pas demander de déplier.
    const ouIlVit = [mcpDeVersion(v), droitDEcrire(v), situationDuBac(v), webBloque(v)].filter(Boolean).join("\n");
    return `<div class="action-card sous-agent">${tete}
      <label>Version : <select data-sous-agent-version="${attribut(c.id)}">
        ${v ? "" : `<option value="" selected disabled>choisir…</option>`}${options}</select></label>
      ${c.origine_version && v && v.id === c.version_id ? `<div class="aide">${echapper(c.origine_version)}</div>` : ""}
      ${pliInfos(`${c.id}-o`, "Où vit ce sous-agent", `
      <div>MCP : <span data-sous-agent-mcp="${attribut(c.id)}">${echapper(mcpDeVersion(v))}</span></div>
      <div data-sous-agent-droit="${attribut(c.id)}">${echapper(droitDEcrire(v))}</div>
      ${situationDuBac(v) ? `<div class="aide" data-sous-agent-bac="${attribut(c.id)}">${echapper(situationDuBac(v))}</div>` : ""}
      ${webBloque(v) ? `<div class="aide" data-sous-agent-web-bloque="${attribut(c.id)}">${echapper(webBloque(v))}</div>` : ""}`, ouIlVit)}
      <div>
        <button data-sous-agent="${attribut(c.id)}" data-geste="refuser">Refuser</button>
        <button class="accent" data-sous-agent="${attribut(c.id)}" data-geste="valider">Valider</button>
      </div></div>`;
  }
  if (c.statut === "en_cours") {
    const v = versionChoisie(c);
    return `<div class="action-card sous-agent">${tete}
      <div class="aide">En cours${v ? ` — ${echapper(v.nom)}` : ""}…</div>
      ${situationDuBac(v) ? `<div class="aide" data-sous-agent-bac="${attribut(c.id)}">${echapper(situationDuBac(v))}</div>` : ""}
      <div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>
      ${rendreEcritures(c)}
      ${suiviEnPli(c)}
      <div>${arreter}</div></div>`;
  }
  const issue = issueSousAgent(c);
  // T2b : quand le compte rendu n'a pas pu revenir à l'agent, la carte le dit —
  // sinon la personne croit l'agent au courant alors qu'il n'a rien reçu.
  const nonRemis = c.reveil
    ? `<div class="aide" data-reveil-non-remis="${attribut(c.id)}">${echapper(String(c.reveil))}</div>`
    : "";
  // T3c : le droit d'écrire ne se lit que sur une carte qui a couru. Une carte
  // refusée n'en a pas — la lui prêter serait raconter un tour qui n'a pas eu lieu.
  const traceFin = c.statut === "refusee"
    ? ""
    : `<div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>`;
  return `<details class="sous-agent-fini"${ouvertSi(`s${c.id}`)} data-pli="s${attribut(c.id)}"><summary>Sous-agent — ${echapper(issue)}</summary>
    ${tacheDeLaCarte(c)}
    ${mentionRelecture(c)}
    ${traceFin}
    ${nonRemis}
    ${rendreEcritures(c)}
    <div class="panel-body">${echapper(c.compte_rendu || "")}</div></details>${relanceSousAgent(c)}`;
}

// La section « Mise à jour » (cadrage du menu, U1) : ce que le serveur lit du
// clone qui le sert, en lecture seule. Le commit en service est le HEAD du
// démarrage ; ce n'est pas l'empreinte de la page (X-Obsia-Version). Chaque
// supposition qui échoue arrive en refus nommé, et l'écran le dit tel quel.
const REFUS_MISE_A_JOUR = {
  "pas-de-depot": "Cette interface ne tourne pas depuis un clone Git : aucune version en service à montrer.",
  "git-introuvable": "git est introuvable sur cette machine : la section ne peut rien lire.",
  "branche-suivie-introuvable": "La branche locale ne suit aucune branche distante : la disponibilité ne peut pas se lire.",
  "fusions-illisibles": "Les fusions n'ont pas pu se lire (git log a échoué).",
};

function dateMiseAJour(iso) {
  const d = new Date(iso);
  return isNaN(d) ? iso : d.toLocaleString("fr-FR", { dateStyle: "medium", timeStyle: "short" });
}

function disponibiliteMiseAJour(d) {
  if (d.etat === "refus") return REFUS_MISE_A_JOUR[d.refus] || d.refus;
  const controle = d.dernier_controle ? dateMiseAJour(d.dernier_controle) : "jamais";
  if (d.etat === "disponible") {
    return `Mise à jour disponible (${d.commits} commit${d.commits > 1 ? "s" : ""} sur ${d.branche_suivie}) — dernier contrôle : ${controle}.`;
  }
  if (d.etat === "a-jour") return `À jour avec ${d.branche_suivie} — dernier contrôle : ${controle}.`;
  return `Disponibilité inconnue (dernier contrôle : ${controle}).`;
}

// Tranche U2 : pourquoi le bouton Redémarrer est grisé, en clair.
const RAISONS_REDEMARRAGE = {
  "cgroup-illisible": "le cgroup du processus est illisible",
  "pas-une-unite-utilisateur": "l'interface ne tourne pas dans une unité systemd utilisateur",
  "systemctl-introuvable": "systemctl est introuvable",
  "cgroup-ne-correspond-pas": "l'unité trouvée ne porte pas ce processus",
  "lanceur-introuvable": "lancer-obsia-ui.sh est introuvable à côté du clone",
  "unite-etrangere": "rien ne prouve que l'unité systemd qui porte ce processus sert ce clone (ni son ExecStart ni OBSIA_UI_UNIT) : elle n'est pas relancée d'ici",
  "pas-un-systeme-posix": "l'interface ne tourne pas sur une machine POSIX (Windows) : ni cgroup ni systemd",
};
// La naissance du processus servi, lue à chaque affichage de la section : un
// redémarrage a abouti quand elle change, pas seulement quand le serveur répond.
let demarreAConnu = null;
// L'attente avant de chercher le serveur relancé, puis entre deux essais.
const ATTENTE_REDEMARRAGE_MS = 1000;
const ESSAIS_RECONNEXION = 60;

// Le bloc Redémarrer : le bouton, ou sa raison d'être grisé. Il existe même
// sans dépôt Git (M1 : la section n'offre alors que lui).
function blocRedemarrage(r) {
  if (!r) return "";
  const raison = r.disponible ? ""
    : `<p class="aide" id="redemarrage-raison">Redémarrage indisponible : ${
      echapper(r.raisons.map((x) => RAISONS_REDEMARRAGE[x] || x).join(" ; "))}.</p>`;
  const voie = r.voie === "unite" ? `par l'unité ${r.unite}` : r.voie === "lanceur" ? "par lancer-obsia-ui.sh" : "";
  return `<h3 class="sous-titre-mise-a-jour">Redémarrer</h3>`
    + `<p><button type="button" id="bouton-redemarrer" data-geste="redemarrage"${r.disponible ? "" : " disabled"}>Redémarrer</button>`
    + (voie ? ` <span class="ou">${echapper(voie)}</span>` : "") + `</p>` + raison
    + `<p id="redemarrage-etat" class="aide" hidden></p>`;
}

// Le geste : la confirmation, le POST (le serveur la revérifie, M4), puis
// « redémarrage… » jusqu'à ce que le serveur relancé réponde.
// Tranche U3 : le mode du déployeur et « Mettre à jour ». Chaque raison d'un
// geste grisé, en clair.
const RAISONS_DEPLOIEMENT = {
  "systemctl-introuvable": "systemctl est introuvable",
  "timer-absent": "le suivi automatique n'est pas installé (deployer.sh installer-timer)",
  "trace-absente": "l'unité du déployeur ne porte pas OBSIA_UI_TRACE",
  "donnees-absentes": "l'unité du déployeur ne porte pas OBSIA_UI_DATA",
  "reglages-inconnus": "l'interface ne connaît pas son fichier de réglages (OBSIA_UI_ENV)",
  "reglages-divergents": "le déployeur ne lit pas le même fichier de réglages que l'interface",
  "secret-non-migre": "le fichier de réglages porte encore OBSIA_UI_TOKEN : migrez-le d'abord (lancer-obsia-ui.sh migrer-secrets)",
};
// Le suivi d'une demande dure plus qu'un passage du timer (5 min, jusqu'à
// 60 s de gigue, plus le déploiement). Au-delà, la demande reste suivie : sa
// ligne se relit à la prochaine ouverture de la section (GET ?demande=<id>).
const DUREE_SUIVI_DEMANDE_MS = 15 * 60 * 1000;
const MESSAGE_ATTENTE_EPUISEE = "Toujours en attente : le verdict s'affichera à la prochaine ouverture de la section.";
// L'identifiant d'une demande dont le verdict n'est pas encore lu.
let demandeSuivie = "";
// La commande de restauration du dernier changement de mode, gardée pour
// l'affichage qui suit le rechargement de la section.
let derniereRestauration = "";
// Le verdict de la dernière demande : il reste affiché quand la section se
// relit après lui (le service a pu redémarrer sur un autre commit).
let dernierVerdict = "";

function raisonsDeploiement(liste) {
  return liste.map((x) => RAISONS_DEPLOIEMENT[x] || x).join(" ; ");
}

// Le bloc du mode et de « Mettre à jour ». Grisés avec leur raison quand une
// supposition échoue (M2, M3) — rien ne se devine.
function blocDeploiement(d) {
  if (!d) return "";
  const modeLu = d.mode === null ? "illisible" : d.mode === "auto" || d.mode === "manuel" ? d.mode
    : `« ${d.mode} » (traité comme manuel)`;
  const boutonsMode = ["auto", "manuel"].map((m) => `<button type="button" id="bouton-mode-${m}" data-geste="mode" data-mode="${m}"`
    + ` aria-pressed="${d.mode === m}"${d.mode_modifiable && d.mode !== m ? "" : " disabled"}>${m === "auto" ? "Automatique" : "Manuel"}</button>`).join(" ");
  const raisonMode = d.mode_modifiable ? ""
    : `<p class="aide" id="mode-raison">Le mode ne se change pas d'ici : ${echapper(raisonsDeploiement(d.raisons_mode))}.</p>`;
  const restauration = derniereRestauration
    ? `<p class="aide" id="mode-restauration">Pour revenir au fichier d'avant, à la main : <span class="path">${echapper(derniereRestauration)}</span></p>` : "";
  const raisonMaj = d.disponible ? ""
    : `<p class="aide" id="mise-a-jour-raison">« Mettre à jour » indisponible : ${echapper(raisonsDeploiement(d.raisons))}.</p>`;
  const installation = d.commande_installation
    ? `<p class="aide" id="commande-installation">À régler en (ré)installant le suivi : <span class="path">${echapper(d.commande_installation)}</span></p>` : "";
  return `<h3 class="sous-titre-mise-a-jour">Mode</h3>`
    + `<p>Mode actuel : <strong id="mode-actuel">${echapper(modeLu)}</strong> ${boutonsMode}</p>` + raisonMode + restauration
    + `<h3 class="sous-titre-mise-a-jour">Mettre à jour</h3>`
    + `<p><button type="button" id="bouton-mettre-a-jour" data-geste="demande"${d.disponible ? "" : " disabled"}>Mettre à jour</button></p>`
    + raisonMaj + installation + (dernierVerdict ? `<p id="demande-etat" class="aide">${echapper(dernierVerdict)}</p>`
      : `<p id="demande-etat" class="aide" hidden></p>`);
}

async function changerDeMode(mode) {
  const texte = mode === "manuel"
    ? "Passer en manuel ? Le suivi ne déploiera plus seul : il faudra cliquer « Mettre à jour »."
    : "Passer en automatique ? Chaque fusion sur main sera déployée seule.";
  if (!confirm(texte)) return;
  await tenter(async () => {
    const r = await appel("POST", "/mise-a-jour/mode", { confirmation: "changer-de-mode", mode });
    derniereRestauration = r.restauration || "";
    return chargerMiseAJour();
  });
}

// « Mettre à jour » : la demande, puis sa ligne de trace — celle qui porte
// **son** identifiant. Le serveur peut redémarrer pendant le déploiement :
// une lecture qui échoue n'arrête pas le suivi.
async function mettreAJour() {
  if (!confirm("Mettre à jour maintenant ? Le service redémarrera ; en cas d'échec, il revient au commit d'avant.")) return;
  await tenter(async () => {
    const { id } = await appel("POST", "/mise-a-jour/demande", { confirmation: "mettre-a-jour" });
    demandeSuivie = id;
    const etat = document.getElementById("demande-etat");
    const bouton = document.getElementById("bouton-mettre-a-jour");
    if (bouton) bouton.disabled = true;
    const debut = Date.now();
    const dire = (t) => { if (etat) { etat.hidden = false; etat.textContent = t; } };
    dire("Demande enregistrée, en attente.");
    while (Date.now() - debut < DUREE_SUIVI_DEMANDE_MS) {
      await new Promise((r) => setTimeout(r, ATTENTE_REDEMARRAGE_MS));
      let lu = null;
      try {
        lu = await appel("GET", `/mise-a-jour?demande=${encodeURIComponent(id)}`);
      } catch (e) {
        dire(`Demande enregistrée — le service redémarre peut-être (${Math.round((Date.now() - debut) / 1000)} s).`);
        continue;
      }
      if (lu.demande && lu.demande.ligne) {
        // Le verdict, puis la section relue : commit servi, disponibilité.
        dernierVerdict = `Verdict : ${lu.demande.ligne}`;
        demandeSuivie = "";
        return chargerMiseAJour();
      }
      dire(`Demande enregistrée, en attente depuis ${Math.round((Date.now() - debut) / 1000)} s.`);
    }
    dire(MESSAGE_ATTENTE_EPUISEE);
    if (bouton) bouton.disabled = false;
    return undefined;
  });
}

async function redemarrerInterface() {
  if (!confirm("Redémarrer l'interface ? Les conversations en cours reprendront après la reconnexion.")) return;
  await tenter(async () => {
    await appel("POST", "/mise-a-jour/redemarrage", { confirmation: "redemarrer" });
    const etat = document.getElementById("redemarrage-etat");
    const bouton = document.getElementById("bouton-redemarrer");
    if (bouton) bouton.disabled = true;
    if (etat) { etat.hidden = false; etat.textContent = "Redémarrage…"; }
    const avant = demarreAConnu;
    for (let essai = 0; essai < ESSAIS_RECONNEXION; essai += 1) {
      await new Promise((r) => setTimeout(r, ATTENTE_REDEMARRAGE_MS));
      let lu = null;
      try {
        lu = await appel("GET", "/mise-a-jour");
      } catch (e) {
        if (etat) etat.textContent = `Redémarrage… (reconnexion, essai ${essai + 1})`;
        continue;
      }
      // Le même processus répond encore : le geste a échoué (la raison est
      // dite, on n'attend pas plus), ou il est en cours.
      if (lu.redemarrage && lu.redemarrage.echec) {
        if (etat) etat.textContent = `Le redémarrage a échoué : ${lu.redemarrage.echec}.`;
        if (bouton) bouton.disabled = false;
        return undefined;
      }
      if (lu.demarre_a !== avant) return chargerMiseAJour();
      if (etat) etat.textContent = `Redémarrage… (en attente, essai ${essai + 1})`;
    }
    if (etat) etat.textContent = "Le serveur ne répond toujours pas : rechargez la page dans un moment.";
    return undefined;
  });
}

function chargerMiseAJour() {
  // Lire l'état Git prend quelques secondes : un panneau vide le laissait
  // croire cassé (tour des écrans, 2026-12-10). Le premier rendu le remplace.
  const enAttente = document.getElementById("mise-a-jour");
  if (enAttente && !enAttente.innerHTML.trim()) {
    enAttente.innerHTML = `<div class="panel-head">Mise à jour</div><div class="etat-vide" id="mise-a-jour-chargement" aria-live="polite">Chargement de l'état du clone…</div>`;
  }
  return tenter(async () => {
    const e = await appel("GET", demandeSuivie ? `/mise-a-jour?demande=${encodeURIComponent(demandeSuivie)}` : "/mise-a-jour");
    demarreAConnu = e.demarre_a;
    if (demandeSuivie && e.demande && e.demande.ligne) {
      dernierVerdict = `Verdict : ${e.demande.ligne}`;
      demandeSuivie = "";
    }
    const bloc = document.getElementById("mise-a-jour");
    const tete = `<div class="panel-head">Mise à jour</div>`;
    bloc.onclick = (ev) => {
      const cible = ev && ev.target && ev.target.closest ? ev.target.closest("[data-geste]") : null;
      if (!cible || cible.disabled) return undefined;
      if (cible.dataset.geste === "redemarrage") return redemarrerInterface();
      if (cible.dataset.geste === "mode") return changerDeMode(cible.dataset.mode);
      if (cible.dataset.geste === "demande") return mettreAJour();
      return undefined;
    };
    if (e.refus) {
      bloc.innerHTML = `${tete}<div class="etat-vide" id="mise-a-jour-refus">${echapper(REFUS_MISE_A_JOUR[e.refus] || e.refus)}</div>`
        + `<div class="panel-body mise-a-jour">${blocRedemarrage(e.redemarrage)}</div>`;
      return;
    }
    const alertes = [];
    if (e.modifiee) alertes.push("Version locale modifiée : le code servi n'est pas exactement ce commit.");
    if (e.modifiee === null) alertes.push("État de l'arbre non lu : l'interface ne sait pas s'il est modifié.");
    if (e.redemarrage_necessaire) alertes.push("Redémarrage nécessaire : le clone a changé depuis le lancement de l'interface.");
    if (e.interrompue) alertes.push(`Lecture interrompue au bout de ${e.budget_secondes} s : ce qui manque n'a pas été lu.`);
    // Sans blanc entre les balises : le panneau garde les blancs à l'écran.
    // Des fusions illisibles se disent ; ce n'est pas « aucune fusion ».
    const fusions = e.fusions === null
      ? `<p id="mise-a-jour-fusions-refus">${echapper(REFUS_MISE_A_JOUR[e.fusions_refus] || e.fusions_refus)}</p>`
      : `<ul id="mise-a-jour-fusions" class="fusions-mise-a-jour">${e.fusions.map((f) => `<li><span class="nom">${
        f.numero ? `#${f.numero} ` : ""}${echapper(f.titre)}</span><span class="ou">${
        echapper(dateMiseAJour(f.date))}</span></li>`).join("")}</ul>`;
    bloc.innerHTML = tete + `<div class="panel-body mise-a-jour">`
      + `<p id="mise-a-jour-version">Clone <strong>${echapper(e.clone.nom)}</strong> — `
      + `<span class="path" title="${attribut(e.clone.chemin)}">${echapper(e.clone.chemin)}</span><br>`
      + `Commit en service : <span class="path">${echapper((e.en_service || "non lu").slice(0, 12))}</span></p>`
      + alertes.map((a) => `<p class="alerte-mise-a-jour">${echapper(a)}</p>`).join("")
      + `<p id="mise-a-jour-disponibilite">${echapper(disponibiliteMiseAJour(e.disponibilite))}</p>`
      + `<h3 class="sous-titre-mise-a-jour">${e.fusions === null ? "Les dernières fusions" : `Les ${e.fusions.length} dernières fusions`}</h3>`
      + fusions + blocDeploiement(e.deploiement) + blocRedemarrage(e.redemarrage) + `</div>`;
  }).finally(() => {
    // Lecture refusée : l'attente ne doit pas rester affichée, le refus est dit.
    const reste = document.getElementById("mise-a-jour-chargement");
    if (reste) reste.textContent = "État du clone non lu : voir le message affiché.";
  });
}

// ── La section « Tests » ─────────────────────────────────────────────────────
// L'unité des suites (obsia-ui-tests), lue depuis l'écran : son état, ses
// raisons d'être grisée, la commande d'installation, le dernier passage, et
// « Lancer les tests » (une demande déposée, servie par l'unité). Rien ne se
// devine : chaque supposition qui échoue arrive en raison nommée.
const RAISONS_TESTS = {
  "systemctl-introuvable": "systemctl est introuvable",
  "service-absent": "l'unité des tests n'est pas installée (tester.sh installer-timer)",
  "clone-absent": "l'unité ne porte pas OBSIA_UI_CLONE_TESTS",
  "trace-absente": "l'unité ne porte pas OBSIA_UI_TRACE_TESTS",
  "donnees-absentes": "l'unité ne porte pas OBSIA_UI_DATA_TESTS",
};

// Le suivi d'une demande de tests (le passage dure une grosse quinzaine de
// minutes, au-delà du passage du timer de déploiement) : on l'attend plus
// longtemps qu'une mise à jour, et au-delà la demande reste suivie — sa ligne
// se relit à la prochaine ouverture de la section.
const DUREE_SUIVI_TESTS_MS = 25 * 60 * 1000;
// L'identifiant de la demande de tests dont le verdict n'est pas encore lu.
let demandeTestsSuivie = "";

function raisonsTests(liste) {
  return liste.map((x) => RAISONS_TESTS[x] || x).join(" ; ");
}

function blocTests(t) {
  if (!t) return "";
  const automatique = t.automatique ? "les suites se relancent seules (timer actif)"
    : "les suites ne se relancent pas seules (timer inactif ou absent)";
  const dernier = t.dernier_passage ? `Dernier passage : ${t.dernier_passage}` : "Aucun passage encore tracé.";
  const raison = t.disponible ? ""
    : `<p class="aide" id="tests-raison">« Lancer les tests » indisponible : ${echapper(raisonsTests(t.raisons))}.</p>`;
  const installation = t.commande_installation
    ? `<p class="aide" id="tests-commande-installation">À régler en (ré)installant le suivi : <span class="path">${echapper(t.commande_installation)}</span></p>` : "";
  const chemins = (t.clone || t.trace)
    ? `<p class="aide">Clone : <span class="path" title="${attribut(t.clone || "")}">${echapper(t.clone || "—")}</span>`
      + ` · Trace : <span class="path" title="${attribut(t.trace || "")}">${echapper(t.trace || "—")}</span></p>` : "";
  return `<h3 class="sous-titre-mise-a-jour">Suites de tests</h3>`
    + `<p>Unité : <strong>${echapper(t.unite)}</strong> — ${echapper(automatique)}.</p>`
    + `<p id="tests-dernier" class="aide">${echapper(dernier)}</p>` + chemins
    + `<h3 class="sous-titre-mise-a-jour">Lancer les tests</h3>`
    + `<p><button type="button" id="bouton-lancer-tests" data-geste="passer"${t.disponible ? "" : " disabled"}>Lancer les tests</button></p>`
    + raison + installation
    + `<p id="tests-etat" class="aide" hidden></p>`;
}

// « Lancer les tests » : la demande, puis sa ligne de trace — celle qui porte
// **son** identifiant. Le passage est long : le suivi ne s'arrête pas à une
// lecture qui échoue.
async function lancerTests() {
  if (!confirm("Lancer les tests maintenant ? Les suites tournent une grosse quinzaine de minutes ; l'alerte de secours part en cas d'échec.")) return;
  await tenter(async () => {
    const { id } = await appel("POST", "/tests/passer", { confirmation: "lancer-les-tests" });
    demandeTestsSuivie = id;
    const etat = document.getElementById("tests-etat");
    const bouton = document.getElementById("bouton-lancer-tests");
    if (bouton) bouton.disabled = true;
    const debut = Date.now();
    const dire = (t) => { if (etat) { etat.hidden = false; etat.textContent = t; } };
    dire("Demande enregistrée, les suites démarrent.");
    while (Date.now() - debut < DUREE_SUIVI_TESTS_MS) {
      await new Promise((r) => setTimeout(r, ATTENTE_REDEMARRAGE_MS));
      let lu = null;
      try {
        lu = await appel("GET", `/tests?demande=${encodeURIComponent(id)}`);
      } catch (e) {
        dire(`Demande enregistrée — lecture en attente (${Math.round((Date.now() - debut) / 1000)} s).`);
        continue;
      }
      if (lu.demande && lu.demande.ligne) {
        dire(`Verdict : ${lu.demande.ligne}`);
        demandeTestsSuivie = "";
        return chargerTests();
      }
      dire(`Demande enregistrée, en attente depuis ${Math.round((Date.now() - debut) / 1000)} s.`);
    }
    dire(MESSAGE_ATTENTE_EPUISEE);
    if (bouton) bouton.disabled = false;
    return undefined;
  });
}

function chargerTests() {
  return tenter(async () => {
    const e = await appel("GET", demandeTestsSuivie ? `/tests?demande=${encodeURIComponent(demandeTestsSuivie)}` : "/tests");
    const bloc = document.getElementById("tests");
    const tete = `<div class="panel-head">Tests</div>`;
    bloc.onclick = (ev) => {
      const cible = ev && ev.target && ev.target.closest ? ev.target.closest("[data-geste]") : null;
      if (!cible || cible.disabled) return undefined;
      if (cible.dataset.geste === "passer") return lancerTests();
      return undefined;
    };
    bloc.innerHTML = tete + `<div class="panel-body mise-a-jour">` + blocTests(e) + `</div>`;
  });
}

// O3b (US-115) : ce qui est au-dessus de cette ligne, l'agent ne l'a plus en tête.
function coupureEnHtml(tour) {
  return tour.coupure ? `<div class="rattachement coupure-contexte" role="note">${echapper(String(tour.coupure))}</div>` : "";
}
