// ---- Le câblage de la voix (phase 16) -----------------------------------
// `onclick` posé ici et non dans le HTML : la page n'a qu'un point d'entrée, et
// c'est déjà le choix tenu par les autres boutons du même bloc.
// `return` : la promesse de `dicter` doit remonter jusqu'au routeur de gestes,
// qui l'attend. Sans ça, un refus du micro rejetterait hors de tout `catch`.
document.getElementById("bouton-dicter").onclick = () => dicter();
// Un seul écouteur pour tous les boutons « Écouter » : ils naissent à chaque
// rendu du fil, et en poser un par bouton les abandonnerait au rendu suivant.

chargerVoix();

function chargerAppairage() {
  const bloc = document.getElementById("appairage");
  return tenter(async () => {
    const { url, qr_data_uri } = await appel("GET", "/appairage");
    // « Copier le lien » (relecture 2026-12-09) : l'application installée sur
    // iPhone ne s'appaire qu'en collant ce lien ; le sélectionner au doigt en
    // tronquait souvent le jeton.
    bloc.innerHTML = `<img src="${qr_data_uri}" alt="QR d'appairage"><code id="lien-a-copier">${echapper(url)}</code>`
      + `<button type="button" id="bouton-copier-lien">Copier le lien</button><span id="lien-copie" role="status"></span>`;
    document.getElementById("bouton-copier-lien").onclick = () => copierLienDAppairage(url);
  });
}

// Installer l'application (retour de test du 2026-12-11). Chrome annonce qu'il
// peut l'installer par `beforeinstallprompt` : l'événement est gardé pour que
// le bouton l'ouvre au geste. Sans lui (iPhone, autre navigateur, ou Chrome qui
// ne la propose pas), la page dit le geste à faire depuis le menu du navigateur.
let propositionInstallation = null;
let applicationInstallee = false;
// Même garde que le retour arrière de la coque : le DOM simulé des tests n'a
// pas d'abonnement sur la fenêtre.
if (typeof window !== "undefined" && window.addEventListener) {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    propositionInstallation = e;
    rafraichirInstallation();
  });
  window.addEventListener("appinstalled", () => {
    applicationInstallee = true;
    propositionInstallation = null;
    rafraichirInstallation();
  });
}
function chargerInstallation() { rafraichirInstallation(); }
function rafraichirInstallation() {
  const bloc = document.getElementById("installation");
  if (!bloc) return;
  const autonome = typeof matchMedia === "function" && matchMedia("(display-mode: standalone)").matches;
  if (applicationInstallee || autonome) {
    bloc.innerHTML = `<p>L'application est installée : ouvrez-la depuis l'écran d'accueil.</p>`;
    return;
  }
  const geste = `<p><strong>Android</strong> : menu ⋮ du navigateur, puis « Installer l'application » (ou « Ajouter à l'écran d'accueil »).</p>`
    + `<p><strong>iPhone</strong> : bouton Partager de Safari, puis « Sur l'écran d'accueil ».</p>`;
  const sur = window.isSecureContext === false
    ? `<p class="aide-partie">L'installation demande une adresse en https : sur cette adresse, le navigateur ne la proposera pas.</p>` : "";
  if (propositionInstallation) {
    bloc.innerHTML = `<p>Ce navigateur peut installer OBSIA comme une application.</p>`
      + `<button type="button" class="accent" id="bouton-installer-app">Installer</button>`;
    document.getElementById("bouton-installer-app").onclick = async (e) => {
      // Un double toucher ne rouvre pas la fenêtre : l'événement ne sert qu'une fois.
      const proposition = propositionInstallation;
      if (!proposition) return;
      propositionInstallation = null;
      e.currentTarget.disabled = true;
      await proposition.prompt();
      const { outcome } = await proposition.userChoice;
      if (outcome === "accepted") applicationInstallee = true;
      rafraichirInstallation();
    };
    return;
  }
  bloc.innerHTML = `<p>Pour l'installer sur l'écran d'accueil :</p>` + geste + sur;
}

// Le presse-papiers moderne n'existe qu'en contexte sûr (HTTPS, localhost) ;
// sur une adresse http du réseau privé, on se replie sur la sélection et
// `execCommand("copy")`, encore permis au geste.
async function copierLienDAppairage(url) {
  const dit = document.getElementById("lien-copie");
  let ok = false;
  try {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(url); ok = true; }
  } catch { ok = false; }
  if (!ok) {
    const zone = document.createElement("textarea");
    zone.value = url;
    zone.setAttribute("readonly", "");
    zone.style.position = "fixed";
    zone.style.opacity = "0";
    document.body.appendChild(zone);
    zone.select();
    try { ok = document.execCommand("copy"); } catch { ok = false; }
    zone.remove();
  }
  dit.textContent = ok ? "Lien copié." : "Copie impossible ici : sélectionnez le lien à la main, en entier.";
}

// Le fil descend seul au dernier message (US-39) — tant qu'on ne l'a pas
// remonté pour relire : on ne l'arrache pas à la lecture. Le seuil est court
// (8 px) pour qu'on puisse remonter d'une ligne pendant qu'une réponse arrive.
// On observe toute la zone, refus compris : un refus qui apparaît au-dessus du
// fil le pousse vers le bas, et il doit y être ramené.
let filColle = true;
// Une conversation qu'on ouvre part de son dernier message (retour de Kev du
// 2026-12-19) : sans cela, la position et le drapeau « collé » laissés dans la
// précédente passaient à celle-ci — souvent tout en haut.
function recollerLeFil() {
  const zone = document.getElementById("zone-fil");
  filColle = true;
  zone.scrollTop = zone.scrollHeight;
}
(() => {
  const zone = document.getElementById("zone-fil");
  zone.addEventListener("scroll", () => {
    filColle = zone.scrollHeight - zone.scrollTop - zone.clientHeight < 8;
  });
  new MutationObserver(() => {
    if (filColle) zone.scrollTop = zone.scrollHeight;
  }).observe(zone, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["style"] });
})();

// Le tiroir s'affiche si l'un de ses panneaux est affiché — quelle que soit la
// façon dont il l'a été (relecture de la PR #54, constat n°3). Son en-tête dit
// le module ouvert, le fond se fige sur téléphone, et le focus entre avec le
// tiroir puis revient d'où il venait (tranche UX du 2026-11-05).
(() => {
  const tiroirs = document.getElementById("tiroirs");
  const fil = document.getElementById("module-fil");
  const titre = document.getElementById("tiroir-titre");
  // Les panneaux du tiroir, sans son en-tête ni son ✕.
  const panneaux = () =>
    [...tiroirs.children].filter(
      (p) => !(p.classList && (p.classList.contains("poignee") || p.classList.contains("tiroir-tete"))),
    );
  let ouvertAvant = false;
  let visiblesAvant = [];
  let origine = null;
  // Ce que le tiroir recouvre en plein écran — sauf lui-même : il vit dans
  // `#module-fil`.
  const recouvertes = () => [
    document.getElementById("barre-haut"),
    document.getElementById("panneau-gauche"),
    document.getElementById("zone-fil"),
    document.getElementById("zone-saisie"),
    document.getElementById("barre-etat"),
  ].filter(Boolean);
  // `matchMedia` n'existe pas dans tous les rendus (le harnais de page s'en
  // passe, et n'a même pas de `window`) : son absence veut dire « pas de plein
  // écran », pas une exception.
  const enTelephone = () => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    const mq = window.matchMedia("(max-width: 899px)");
    return !!(mq && mq.matches);
  };
  // Sur téléphone le tiroir est un calque : ce qu'il recouvre sort du parcours
  // clavier (`inert`). Sans ça, Tab entre dans la barre d'état, la barre du
  // haut et la zone de saisie — invisibles — et Entrée agit dessus (envoi d'un
  // message, bascule d'un panneau). Au-delà de 900 px c'est une colonne : rien
  // n'est recouvert, rien n'est inerte.
  const accorderLeClavier = (ouvert) => {
    const calque = ouvert && enTelephone();
    for (const zone of recouvertes()) {
      // ☰ ouvert passe au-dessus du tiroir (T2 carnets) : il n'est plus
      // recouvert, il garde ses clics et son clavier.
      const auDessus = zone.id === "panneau-gauche" && zone.classList.contains("ouvert-mobile");
      if (calque && !auDessus) zone.setAttribute("inert", "");
      else zone.removeAttribute("inert");
    }
  };
  const accorder = () => {
    const ouverts = panneaux().filter((p) => getComputedStyle(p).display !== "none");
    const ouvert = ouverts.length > 0;
    // Le titre dit le module que l'on vient d'ouvrir ; à défaut, le dernier
    // ouvert. `#chantiers` peut être affiché d'emblée (page d'arrivée sans
    // session) : il ne doit pas voler le titre au module qu'on vient d'ouvrir.
    const nouveaux = ouverts.filter((p) => !visiblesAvant.includes(p));
    const choisi = nouveaux[0] || (ouverts.length ? ouverts[ouverts.length - 1] : null);
    visiblesAvant = ouverts;
    tiroirs.classList.toggle("ouvert", ouvert);
    // Le fil ne se partage que s'il porte le tiroir (2026-11-18 : posé sur la
    // dernière colonne, le tiroir laisse au fil toute sa largeur).
    fil.classList.toggle("tiroir-ouvert", ouvert && tiroirs.parentElement === fil);
    document.body.classList.toggle("tiroir-ouvert", ouvert);
    // Le focus se lit **avant** `inert` : poser `inert` sur la zone qui le
    // porte le renvoie sur `body`, et l'on ne saurait plus d'où l'on vient.
    const actif = ouvert && ouvert !== ouvertAvant ? document.activeElement : null;
    accorderLeClavier(ouvert);
    const module = choisi ? MODULES.find((m) => m.element === choisi.id) : null;
    // « Nouvelle session » n'est pas un module du registre, mais elle compte
    // aussi pour savoir où rendre le focus à la fermeture.
    if (choisi) accorder.dernier = choisi.id;
    // N'écrire que si le titre change : l'observateur regarde aussi le contenu
    // du tiroir, et réécrire à l'identique en boucle figerait la page.
    const voulu = module ? module.titre : "";
    if (titre.textContent !== voulu) titre.textContent = voulu;
    if (ouvert === ouvertAvant) return;
    ouvertAvant = ouvert;
    if (ouvert) {
      // Le premier élément du tiroir prend le focus ; on retient d'où l'on vient.
      // Sauf si personne ne l'a demandé : au chargement sans conversation,
      // « Chantiers » s'affiche de lui-même et le focus est resté sur `body` —
      // le prendre alors serait voler l'attention sans geste.
      if (!actif || actif === document.body) {
        origine = null;
        return;
      }
      origine = actif;
      document.getElementById("fermer-tiroir").focus();
      return;
    }
    // Retour au bouton d'origine s'il est encore là et visible, sinon à
    // « Configuration », par lequel on rouvre.
    const revenir = origine && origine.isConnected && origine.offsetParent !== null
      ? origine
      : ["chantiers", "carnet", "nouvelle-session"].includes(accorder.dernier) && typeof window.matchMedia === "function"
          && window.matchMedia("(max-width: 899px)").matches
        // Au téléphone, Chantiers, Carnet et Nouvelle session s'ouvrent de l'onglet Conversations.
        ? boutonVisible("bouton-conversations", "onglet-conversations")
        : boutonVisible("bouton-configuration", "onglet-reglages");
    if (revenir) revenir.focus();
    origine = null;
  };
  new MutationObserver(accorder).observe(tiroirs, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class", "hidden"] });
  // Passer de 900 px à 899 px change la nature du tiroir (colonne ↔ calque)
  // sans qu'aucune mutation ne le signale : il faut rejouer l'accord.
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    const telephone = window.matchMedia("(max-width: 899px)");
    if (telephone.addEventListener) telephone.addEventListener("change", accorder);
  }
  accorder();
})();

// Le terminal est éteint par défaut côté serveur (US-47) : sa route répond
// alors 404, et la page retire le bouton et le tiroir — un bouton qui n'ouvre
// rien serait une porte peinte sur un mur.
fetch("/terminal", { headers: { "Authorization": "Bearer " + jeton } })
  .then((rep) => {
    if (rep.status === 404) {
      document.getElementById("bouton-terminal")?.remove();
      document.getElementById("terminal")?.remove();
      const i = MODULES.findIndex((m) => m.id === "terminal");
      if (i >= 0) MODULES.splice(i, 1);
    }
  })
  .catch(() => {});

// Le sous-menu « Configuration » (phase 18, US-45). Bouton + liste : Entrée ou
// clic l'ouvrent sur la première entrée, ↑ ↓ circulent, Échap ferme et rend le
// focus au bouton, un clic ailleurs ferme. Choisir une entrée ouvre son panneau
// — le même qu'avant — et ferme le menu.
(() => {
  const bouton = document.getElementById("bouton-configuration");
  const menu = document.getElementById("menu-configuration");
  // Les entrées et leurs panneaux viennent du registre des modules (phase 20) :
  // relu à chaque ouverture, pour qu'un module déclaré plus tard y soit aussi.
  const panneauDe = () => Object.fromEntries(MODULES.filter((m) => m.entree).map((m) => [m.bouton || `bouton-${m.id}`, m.element]));
  const entrees = () => [...menu.querySelectorAll("button")].filter((e) => getComputedStyle(e).display !== "none");
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
    if (rendreFocus) boutonVisible("bouton-configuration", "onglet-reglages").focus();
  };
  const ouvrir = () => {
    const panneaux = panneauDe();
    for (const e of menu.querySelectorAll("button")) {
      const panneau = document.getElementById(panneaux[e.id]);
      // Un module placé n'est ni ouvert ni fermé : il est placé, et l'entrée
      // ne prétend pas le contraire (constat 3 de la relecture #72).
      if (panneau && panneau.parentElement && panneau.parentElement.classList.contains("colonne")) {
        e.removeAttribute("aria-pressed");
        e.dataset.etat = "place";
        e.textContent = `${e.dataset.titre} · placé`;
        continue;
      }
      delete e.dataset.etat;
      if (e.dataset.titre) e.textContent = e.dataset.titre;
      e.setAttribute("aria-pressed", panneau && getComputedStyle(panneau).display !== "none" ? "true" : "false");
    }
    menu.hidden = false;
    bouton.setAttribute("aria-expanded", "true");
    const premiere = entrees()[0];
    if (premiere) premiere.focus();
  };
  bouton.addEventListener("click", (e) => { e.stopPropagation(); menu.hidden ? ouvrir() : fermer(true); });
  menu.addEventListener("click", (e) => { if (e.target.closest("button")) fermer(false); });
  menu.addEventListener("keydown", (e) => {
    const liste = entrees();
    const i = liste.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!liste.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); liste[(i + 1) % liste.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); liste[(i - 1 + liste.length) % liste.length].focus(); }
  });
  bouton.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest(".menu-config")) fermer(false); });
  // Le focus qui quitte le bouton et la liste — Tab, Maj+Tab — referme la liste :
  // elle ne reste pas flottante au-dessus d'une barre qu'on parcourt ailleurs.
  const zone = document.getElementById("zone-configuration");
  zone.addEventListener("focusout", (e) => {
    if (!menu.hidden && e.relatedTarget && !zone.contains(e.relatedTarget)) fermer(false);
  });
})();

// Le panneau Fournisseurs (phase 18, tranche D). La liste ne montre jamais une
// clé : seulement d'où elle vient et une empreinte — huit caractères hexadécimaux
// d'un sha256, qui ne disent rien de la clé mais permettent de reconnaître
// laquelle est posée (contrat §4 : une clé ne se recopie pas, même en partie).
function decrireCle(cle) {
  if (cle.source === "fichier") return `clé enregistrée · empreinte ${echapper(cle.empreinte)}`;
  // Restée en clair dans l'ancien registre : le service n'a pas pu la reprendre
  // (témoin absent ou d'un autre service, sops absent). La ressaisir ici la range
  // dans le fichier chiffré.
  if (cle.source === "clair-a-migrer") return `clé encore en clair dans l'ancien registre · empreinte ${echapper(cle.empreinte)} · à ressaisir ici pour la ranger dans le fichier chiffré`;
  if (cle.source === "environnement") return `clé de l'environnement · empreinte ${echapper(cle.empreinte)}`;
  return "aucune clé";
}

// Les modèles favoris (cadrage des versions d'agent, 2026-12-09) : listés en
// tête du panneau Fournisseurs, retirés d'un bouton, ajoutés par outil et nom.
function nomDeFavori(f) {
  return `${f.modele || "défaut de l'outil"} · ${f.nom_outil}`;
}

async function chargerFavoris() {
  const { favoris, outils } = await appel("GET", "/favoris");
  // Le « + » d'une conversation suit la liste.
  favorisConnus = favoris;
  afficherChoixModeleCourant();
  document.getElementById("liste-favoris").innerHTML = favoris.length
    ? favoris.map((f) => `
        <li>
          <div>
            <div class="nom">${echapper(f.modele || "défaut de l'outil")}</div>
            <div class="ou">${echapper(f.nom_outil)}${f.disponible ? "" : " — outil absent de cette machine"}</div>
          </div>
          <button type="button" data-favori-outil="${attribut(f.outil)}" data-favori-modele="${attribut(f.modele)}" aria-label="Retirer ${attribut(nomDeFavori(f))} des favoris">Retirer</button>
        </li>`).join("")
    : `<li><div class="ou">Aucun favori : le « + » ne proposera pas de changer de modèle.</div></li>`;
  const choix = document.getElementById("favori-outil");
  const garde = choix.value;
  choix.innerHTML = outils.map((o) => `<option value="${attribut(o.id)}">${echapper(o.nom)}</option>`).join("");
  if (outils.some((o) => o.id === garde)) choix.value = garde;
  // Les suggestions arrivent quand l'outil répond ; la liste n'attend pas.
  tenter(proposerModelesFavori);
}

// La liste de l'outil choisi, en suggestions : la saisie reste libre.
async function proposerModelesFavori() {
  const outil = document.getElementById("favori-outil").value;
  const liste = document.getElementById("favori-modeles");
  const etat = document.getElementById("favori-etat");
  liste.innerHTML = "";
  if (!outil) return;
  if (!modelesParOutil.has(outil)) {
    modelesParOutil.set(outil, appel("GET", `/outils/modeles?outil=${encodeURIComponent(outil)}`)
      .catch((err) => { modelesParOutil.delete(outil); throw err; }));
  }
  let rep;
  try { rep = await modelesParOutil.get(outil); } catch (err) { etat.textContent = err.message; return; }
  if (document.getElementById("favori-outil").value !== outil) return;
  liste.innerHTML = (rep.modeles || []).map((m) => `<option value="${attribut(m)}"></option>`).join("");
  etat.textContent = rep.expose ? `${rep.modeles.length} modèle(s) proposé(s) par l'outil.`
    : (rep.repond === false ? rep.erreur : rep.message) || "";
}

document.getElementById("favori-outil").addEventListener("change", () => tenter(proposerModelesFavori));
document.getElementById("bouton-ajouter-favori").onclick = () => tenter(async () => {
  const champ = document.getElementById("favori-modele");
  await appel("POST", "/favoris", { outil: document.getElementById("favori-outil").value, modele: champ.value });
  champ.value = "";
  await chargerFavoris();
});
document.getElementById("liste-favoris").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-favori-outil]");
  if (!bouton) return undefined;
  return tenter(async () => {
    await appel("POST", "/favoris/retrait", { outil: bouton.dataset.favoriOutil, modele: bouton.dataset.favoriModele });
    await chargerFavoris();
  });
});

function chargerFournisseurs() {
  // Les favoris à part : un favoris.json illisible, ou un pont qui tarde à
  // annoncer ses modèles, ne cache pas les clés (relecture M2, n° 3).
  tenter(chargerFavoris);
  return tenter(async () => {
    const { fournisseurs, avertissement } = await appel("GET", "/fournisseurs");
    const alerte = document.getElementById("fournisseurs-avertissement");
    alerte.hidden = !avertissement;
    alerte.textContent = avertissement || "";
    document.getElementById("liste-fournisseurs").innerHTML = fournisseurs.length
      ? fournisseurs.map((f) => `
        <li>
          <div>
            <div class="nom">${echapper(f.nom)}</div>
            <div class="ou description" title="${attribut(f.adresse)}">${echapper(f.adresse)}</div>
            <div class="ou">${decrireCle(f.cle)}</div>
            <div class="ou" data-epreuve="${attribut(f.id)}"></div>
          </div>
          <div style="display:flex; gap: var(--space-2); flex-wrap: wrap;">
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="epreuve">Éprouver</button>
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="effacement-cle"${f.cle.source === "fichier" ? "" : " disabled"}>Effacer la clé</button>
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="suppression">Supprimer</button>
          </div>
        </li>`).join("")
      : `<li><div class="ou">Aucun fournisseur enregistré.</div></li>`;
  });
}


document.getElementById("bouton-enregistrer-fournisseur").onclick = () => tenter(async () => {
  const champCle = document.getElementById("fournisseur-cle");
  const corps = {
    nom: document.getElementById("fournisseur-nom").value,
    adresse: document.getElementById("fournisseur-adresse").value,
    cle: champCle.value,
  };
  // Le champ se vide avant même la réponse : la clé ne reste pas dans la page.
  champCle.value = "";
  await appel("POST", "/fournisseurs", corps);
  document.getElementById("fournisseur-nom").value = "";
  document.getElementById("fournisseur-adresse").value = "";
  await chargerFournisseurs();
});

document.getElementById("fournisseurs").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-fournisseur]");
  if (!bouton) return undefined;
  const id = bouton.dataset.fournisseur;
  const geste = bouton.dataset.geste;
  if (geste === "suppression" && !confirm("Supprimer ce fournisseur et sa clé ?")) return undefined;
  return tenter(async () => {
    const rep = await appel("POST", `/fournisseurs/${id}/${geste}`, {});
    if (geste === "epreuve") {
      const cible = document.querySelector(`[data-epreuve="${id}"]`);
      if (cible) cible.textContent = rep.repond ? `répond — ${rep.modeles.length} modèle(s) annoncé(s)` : rep.erreur;
      return;
    }
    await chargerFournisseurs();
  });
});

// Le panneau Agents (phase 18, tranche E, US-43). Les agents de base et les
// outils viennent du serveur — le coffre et la machine —, et la liste des
// modèles de l'outil choisi, sondée à chaque changement d'outil.
// Les MCP d'une version (phase 21, US-56) : une case par MCP **que son agent
// déclare**, aucune cochée au départ. Sur un fournisseur direct, rien à cocher :
// la raison s'affiche à la place. Ce qui est tombé (fiche, gabarit, déclaration)
// se dit ici, une fois, jusqu'à ce qu'on recoche.
function blocMcpVersion(v) {
  if (v.mcp_grise) return `<div class="ou mcp-version" data-mcp-de="${attribut(v.id)}">MCP : <span class="muet">${echapper(v.mcp_grise)}</span></div>`;
  const cases = v.mcp_proposes.length
    ? v.mcp_proposes.map((m) => `
        <label class="case-mcp"${m.configurable ? "" : ` title="${attribut(m.raison)}"`}>
          <input type="checkbox" data-version-mcp="${attribut(v.id)}" value="${attribut(m.nom)}"${v.mcp.includes(m.nom) ? " checked" : ""}${m.configurable ? "" : " disabled"}${m.configurable && m.reserve_sans_shell ? " data-reserve-sans-shell" : ""}>
          <span class="case-mcp-nom">${echapper(m.nom)}</span>${m.configurable ? "" : ` <span class="case-mcp-raison">(${echapper(m.raison)})</span>`}
        </label>`).join("")
    : `<span class="muet">l'agent « ${echapper(v.agent)} » ne déclare aucun MCP</span>`;
  const disparus = v.mcp_disparus.length
    ? `<div class="ou"><span class="raison">MCP retirés</span> ${v.mcp_disparus.map((d) => `${echapper(d.nom)} <span class="muet">(${echapper(d.raison)})</span>`).join(", ")} — décochés ; recochez-les quand ils seront revenus.</div>`
    : "";
  // 2026-11-16 : un sous-agent ne lance pas de sous-agent — une version qui
  // portait un interdit avant la règle le voit dit, une fois, décoché.
  const interdits = (v.mcp_interdits && v.mcp_interdits.length)
    ? `<div class="ou"><span class="raison">MCP interdits</span> ${v.mcp_interdits.map((d) => `${echapper(d.nom)} <span class="muet">(${echapper(d.raison)})</span>`).join(", ")} — retirés.</div>`
    : "";
  const avertissement = v.mcp_avertissement ? `<div class="ou muet">${echapper(v.mcp_avertissement)}</div>` : "";
  // 2026-11-18 : un MCP coché mais à régler se dit ici, là où on le coche —
  // il ne part pas tant que sa configuration garde une valeur d'exemple.
  const aRegler = (v.mcp_a_regler && v.mcp_a_regler.length)
    ? `<div class="ou" data-mcp-a-regler="${attribut(v.id)}"><span class="raison">MCP à régler</span> ${v.mcp_a_regler.map((d) => `${echapper(d.nom)} <span class="muet">(${echapper(d.raison)})</span>`).join(", ")} — coché, mais il ne partira pas tant que ce n'est pas réglé.</div>`
    : "";
  return `<div class="ou mcp-version" data-mcp-de="${attribut(v.id)}">MCP : ${cases}</div>${disparus}${interdits}${aRegler}${avertissement}`;
}

// L'effort de réflexion d'une version (phase 21, tranche B, US-58) : quatre
// niveaux lisibles, « aucun » coupant la réflexion. Un niveau impossible reste visible, inactif, et dit pourquoi
// en survol ; un niveau qui ne change rien le dit aussi, dans son libellé.
const LIBELLES_EFFORT = { aucun: "aucun", faible: "faible", normal: "normal", eleve: "élevé" };

// Une seule copie de la raison d'orphelinat, rendue par les deux chemins
// (ouverture de l'édition et re-rendu pendant l'édition) — relecture #91,
// 4e passe, FAIBLE T1 : une phrase écrite deux fois n'est gardée qu'une fois.
// L'outil d'une version a disparu (Ollama retiré en phase 27, pont
// désinstallé) : le sélecteur ne peut pas le montrer, la page le dit.
function texteRaisonOutil(v) {
  return `L'outil « ${v.outil} » n'est plus disponible : choisissez-en un autre pour enregistrer cette version, ou supprimez-la.`;
}

function texteRaisonOrpheline(v) {
  return `L'agent « ${v.agent} » n'est plus déclaré par le coffre : choisissez un agent déclaré pour enregistrer cette version.`;
}

// US-66/67 (phase 24, tranche E2) : le panneau Agents restructuré. Le
// formulaire de création se déplie depuis le bouton du haut ; la liste montre
// les noms seuls, un clic sur un nom ouvre l'édition (le même formulaire,
// pré-rempli, avec les réglages effort et MCP) ; la version par défaut se
// choisit dans un sous-menu déroulant (motif du menu Apparence).
let dernieresVersions = [];
let versionEnEdition = null;
const modelesParOutil = new Map();

// Défaut par agent (2026-12-10) : l'étoile devant chaque version la fixe comme
// version de départ de son agent — celle qu'ouvrent « Nouvelle session » et une
// conversation de chantier — devant la version par défaut commune. Un second
// appui la retire. Une version orpheline ou sans outil n'en a pas : elle
// n'ouvrirait rien.
function boutonDepartAgent(v, defautsAgents) {
  const actif = defautsAgents[v.agent] === v.id;
  if ((v.orpheline || v.outil_disparu) && !actif) return "";
  // Un libellé stable (relecture 2026-12-10) : `aria-pressed` porte seul l'état.
  const titre = `Version de départ de ${v.agent} : ${v.nom}`;
  return `<button type="button" class="depart-agent" data-depart-agent="${attribut(v.agent)}" data-depart-ligne="${attribut(v.id)}" data-depart-version="${attribut(actif ? "" : v.id)}" aria-pressed="${actif}" aria-label="${attribut(titre)}" title="${attribut(titre)}">${actif ? "★" : "☆"}</button>`;
}

function chargerVersions() {
  return tenter(async () => {
    const { versions, agents, outils, defaut, defauts_agents } = await appel("GET", "/versions");
    const defautsAgents = defauts_agents && typeof defauts_agents === "object" ? defauts_agents : {};
    // Cadrage 2026-11-06 : deux catalogues. Seules les versions « agent » ouvrent
    // une conversation (choix de la conversation, version par défaut, liste du
    // panneau Agents) ; les « sous-agent » vivent dans leur propre page.
    const toutes = Array.isArray(versions) ? versions : [];
    const versionsAgent = toutes.filter((v) => (v.catalogue || "agent") !== "sous-agent");
    // US-78 : le choix de version de la conversation suit le panneau Agents.
    versionsConnues = versionsAgent;
    afficherChoixVersionCourante();
    dernieresVersions = toutes;
    document.getElementById("menu-version-defaut").innerHTML =
      `<button type="button" data-version-defaut="" aria-pressed="${!defaut}">— aucune —</button>`
      // La version par défaut reste listée même devenue orpheline : la coche
      // doit rester lisible (relecture #91, FAIBLE 4). Une version de sous-agent
      // n'y figure pas : elle n'ouvre pas de conversation.
      + versionsAgent.filter((v) => !v.orpheline || v.id === defaut).map((v) =>
        `<button type="button" data-version-defaut="${attribut(v.id)}" aria-pressed="${v.id === defaut}">${echapper(v.nom)}${v.orpheline ? ` <span class="statut-orpheline">orpheline</span>` : ""}</button>`).join("");
    // Le bouton dit la version choisie (retour du 2026-11-14).
    const choisie = versionsAgent.find((v) => v.id === defaut);
    document.getElementById("bouton-version-defaut").textContent =
      `Version par défaut : ${choisie ? choisie.nom : "aucune"} ▾`;
    // Sous-menu par agent (cadrage 2026-11-06) : les versions d'agent sont
    // groupées sous leur agent, dépliable au clic (même motif que les menus).
    const groupes = groupesParAgent(versionsAgent);
    document.getElementById("liste-versions").innerHTML = versionsAgent.length
      ? menuAgentsVersions(groupes, (v) => boutonDepartAgent(v, defautsAgents) + `<button type="button" class="nom-version" data-ouvrir-version="${attribut(v.id)}">${echapper(v.nom)}${v.orpheline ? ` <span class="statut-orpheline" title="${attribut(texteRaisonOrpheline(v))}">orpheline</span>` : ""}${v.outil_disparu ? ` <span class="statut-orpheline" title="${attribut(texteRaisonOutil(v))}">outil disparu</span>` : ""}${v.niveau && v.niveau !== "prudent" ? ` <span class="niveau-version" title="Les conversations ouvertes sur cette version partent à ce niveau d'autorisation">${echapper(v.niveau)}</span>` : ""}${v.outils_harnais ? ` <span class="niveau-version" title="L'interface exécute les outils de ce modèle : les niveaux s'appliquent">outils · niveaux appliqués</span>` : ""}${v.acces_distant ? ` <span class="niveau-version" title="ssh vers les machines de ~/.ssh/config, par le relais">accès distant</span>` : ""}</button>`)
      // Un module dont la fonction manque le dit dans son cadre (critère de la
      // tranche B) : sans agent déclaré par le coffre, aucune version ne peut
      // naître — c'est l'absence d'agents qui se dit, pas un appel à créer.
      : agents.length
        ? `<li><div class="ou">Aucune version — créez-en une avec le bouton du haut.</div></li>`
        : `<li><div class="ou">Le coffre ne déclare aucun agent — une version reprend le rôle d'un agent du coffre.</div></li>`;
    if (versionEnEdition && !versions.some((v) => v.id === versionEnEdition)) fermerFormulaireVersion();
    // Sans agent, aucune version ne peut naître : le bouton est inactif et le
    // dit, plutôt qu'un refus après coup (remarque R4). Posé avant les branches :
    // la reconstruction des sélecteurs peut attendre le réseau (chargerModelesDeLOutil),
    // et l'inactivité ne doit pas dépendre de cette attente.
    document.getElementById("bouton-creer-version-deplier").disabled = !agents.length;
    document.getElementById("version-raison").hidden = !!agents.length;
    if (versionEnEdition) {
      // Un refus (MCP, effort) recharge la liste : le formulaire d'édition
      // ouvert re-rend ses blocs MCP et effort depuis l'état enregistré —
      // une case forcée revient à ce qui est vraiment enregistré. Les champs
      // de saisie (nom, agent, outil, modèle) ne sont pas touchés : les
      // sélecteurs ne sont pas reconstruits pendant une édition (relecture
      // #91, FAIBLE 6 — reconstruire « version-agent » d'une version orpheline
      // la réaffecterait au premier agent déclaré).
      const enEdition = versions.find((v) => v.id === versionEnEdition);
      const blocMcp = document.getElementById("bloc-version-mcp");
      // Des MCP en attente (agent ou outil changé) ne sont pas encore
      // enregistrés : les re-rendre depuis l'état enregistré les effacerait.
      if (!mcpEnAttente()) {
        blocMcp.innerHTML = enEdition.orpheline ? "" : blocMcpVersion(enEdition);
        blocMcp.hidden = enEdition.orpheline;
      }
      document.getElementById("version-effort").value = enEdition.effort;
      const raisonOrpheline = document.getElementById("version-raison-orpheline");
      raisonOrpheline.hidden = !enEdition.orpheline;
      if (enEdition.orpheline) raisonOrpheline.textContent = texteRaisonOrpheline(enEdition);
    } else {
      const choixAgent = document.getElementById("version-agent");
      const agentAvant = choixAgent.value;
      choixAgent.innerHTML = agents.map((a) => `<option value="${attribut(a)}">${echapper(a)}</option>`).join("");
      if (agents.includes(agentAvant)) choixAgent.value = agentAvant;
      const choixOutil = document.getElementById("version-outil");
      const outilAvant = choixOutil.value;
      choixOutil.innerHTML = outils.map((o) => `<option value="${attribut(o.id)}">${echapper(o.nom)}</option>`).join("");
      if (outils.some((o) => o.id === outilAvant)) choixOutil.value = outilAvant;
      else await chargerModelesDeLOutil();
    }
  });
}

// Harnais d'outils (H1) : la case ne vaut que pour une version directe — un
// pont ACP (« acp:… ») a les outils de son harnais.
function montrerCaseOutils() {
  const bloc = document.getElementById("bloc-version-outils");
  const outil = document.getElementById("version-outil");
  if (!bloc || !outil) return;
  bloc.hidden = !outil.value || outil.value.startsWith("acp:");
  const blocDistant = document.getElementById("bloc-version-acces-distant");
  if (blocDistant) blocDistant.hidden = bloc.hidden;
}

function chargerModelesDeLOutil() {
  const outil = document.getElementById("version-outil").value;
  const choix = document.getElementById("version-modele-choix");
  const libre = document.getElementById("version-modele-libre");
  const etat = document.getElementById("version-modeles-etat");
  choix.hidden = true;
  libre.hidden = true;
  if (!outil) { etat.textContent = ""; return undefined; }
  etat.textContent = "Interrogation de l'outil…";
  return tenter(async () => {
    // La sonde lance le pont ACP : gardée par outil le temps de la page,
    // pour qu'ouvrir une version n'attende pas l'outil à chaque fois.
    if (!modelesParOutil.has(outil)) {
      modelesParOutil.set(outil, appel("GET", `/outils/modeles?outil=${encodeURIComponent(outil)}`)
        .catch((err) => { modelesParOutil.delete(outil); throw err; }));
    }
    const rep = await modelesParOutil.get(outil);
    // Une réponse arrivée après un autre changement d'outil ne s'affiche pas.
    if (document.getElementById("version-outil").value !== outil) return;
    if (rep.expose) {
      choix.innerHTML = `<option value="">défaut de l'outil (${echapper(rep.defaut || "?")})</option>`
        + rep.modeles.map((m) => `<option value="${attribut(m)}">${echapper(m)}</option>`).join("");
      choix.hidden = false;
      etat.textContent = `${rep.modeles.length} modèle(s) proposé(s) par l'outil.`;
    } else {
      // Aucun choix décoratif : l'outil n'en expose pas, on le dit, et la
      // saisie reste libre.
      libre.hidden = false;
      etat.textContent = rep.repond === false ? rep.erreur : rep.message;
    }
  });
}

// Mesuré 2026-11-15 (campagne de relevé) : les ponts claude (claude-agent-acp)
// et vibe (vibe-acp) refusent tout serveur MCP **stdio** à l'ouverture — leur
// schéma n'accepte que « http »/« sse ». La page le dit à côté des MCP
// déclarés de la version ; opencode accepte stdio (inchangé).
const PONTS_SANS_STDIO_PAGE = { "acp:claude": "claude", "acp:vibe": "vibe" };

// Le complément MCP d'une version de sous-agent : « non transmis » pour les
// ponts mesurés qui refusent stdio, rien pour les autres.
function mcpNonTransmis(v) {
  if (!v || !PONTS_SANS_STDIO_PAGE[v.outil] || !Array.isArray(v.mcp) || !v.mcp.length) return "";
  return ` <span class="aide">MCP non transmis : ce pont n'accepte que des serveurs http/sse (mesuré) — ${echapper(v.mcp.join(", "))}</span>`;
}

// Cadrage 2026-11-06 : la page « Sous-agents » liste les versions du catalogue
// « sous-agent », avec la raison quand `lancable` les refuse (même juge que
// l'enum de proposer_sous_agent, exposé par GET /versions).
// Bac selon le niveau (2026-11-16) : chaque version dit où elle vit — dans le
// bac (coffre en lecture, un dossier en écriture, réseau par le relais) ou
// hors bac (zones permises, réseau direct).
function bacDeVersionPage(v) {
  if (!v || v.au_bac === null || v.au_bac === undefined) return "";
  return v.au_bac
    ? ` <span class="aide">dans le bac (coffre en lecture, écrit dans EN-VRAC/<version>/, réseau par le relais)</span>`
    : ` <span class="aide">hors bac (écrit dans les zones permises, réseau direct)</span>`;
}

function chargerSousAgents() {
  return Promise.all([tenter(async () => {
    const { versions } = await appel("GET", "/versions");
    const sous = (Array.isArray(versions) ? versions : [])
      .filter((v) => (v.catalogue || "agent") === "sous-agent");
    document.getElementById("liste-sous-agents").innerHTML = sous.length
      ? sous.map((v) => `
        <li>
          <button type="button" class="nom-version" data-ouvrir-version="${attribut(v.id)}">${echapper(v.nom)}${v.lancable === false ? ` <span class="statut-orpheline" title="${attribut(v.lancable_raison || "")}">non lançable</span>` : ""}${v.lancable === true ? ` <span class="niveau-version" title="Proposée par proposer_sous_agent">lançable</span>` : ""}${bacDeVersionPage(v)}${mcpNonTransmis(v)}</button>
        </li>`).join("")
      : `<li><div class="ou">Aucune version de sous-agent — créez-en une avec le bouton du haut.</div></li>`;
  }), chargerReleveRelais()]);
}

// Tranche S5 — le relevé du relais, discret sous la liste : par hôte et port,
// le nombre de connexions, le volume, la première et la dernière vue ; le refus
// du relais en évidence. Le journal ne porte jamais de contenu, jamais
// d'en-tête, jamais d'URL — la vue ne peut donc pas en montrer.
function chargerReleveRelais() {
  return tenter(async () => {
    const conteneur = document.getElementById("releve-relais");
    if (!conteneur) return;
    const { journal, lignes } = await appel("GET", "/relais-journal");
    if (journal !== "present") {
      conteneur.innerHTML = `<div class="ou">${journal === "absent"
        ? "Relevé du relais absent — aucune connexion consignée pour l'instant : aucun journal du relais n'existe."
        : "Relevé du relais vide — le journal existe, mais aucune connexion n'y est consignée."}</div>`;
      return;
    }
    const cibles = new Map();
    const refus = new Map();
    // Revue de la PR n°233 : une ligne forgée par un dessous (horodatage non
    // chaîne, octets non nombres) ne doit jamais faire disparaître les autres.
    // Chaque champ mensonger se borne : pas d'horodatage, vue inconnue « ? » ;
    // pas de nombre fini, volume nul — jamais de concaténation de chaînes.
    const vueLisible = (brut) => (typeof brut === "string" ? brut.slice(11, 16) : "") || "?";
    const octetsLisibles = (brut) => (typeof brut === "number" && Number.isFinite(brut) ? brut : 0);
    for (const l of (Array.isArray(lignes) ? lignes : [])) {
      const vue = vueLisible(l.horodatage);
      // Un refus n'est pas une connexion établie : il ne se compte pas dans
      // les cibles, il se dit dans sa ligne, en évidence — avec son hôte si
      // le journal en porte un.
      // T3 de la carte réseau : une carte posée n'est ni une connexion ni un
      // refus — elle attend la personne, et se dit comme telle.
      if (l.verdict === "carte_posee" && !l.refus) {
        const cle = `carte|${l.hote || ""}`;
        const f = refus.get(cle) || { raison: "", carte: true, hote: l.hote || "", fois: 0, derniere: vue };
        f.fois += 1;
        f.derniere = vue;
        refus.set(cle, f);
        continue;
      }
      if (l.refus) {
        const f = refus.get(`${l.refus}|${l.hote || ""}`) || { raison: l.refus, hote: l.hote || "", fois: 0, derniere: vue };
        f.fois += 1;
        f.derniere = vue;
        refus.set(`${l.refus}|${l.hote || ""}`, f);
        continue;
      }
      if (!l.hote) continue;
      const cle = `${l.hote}:${l.port}`;
      const c = cibles.get(cle) || { connexions: 0, octets: 0, premiere: vue, derniere: vue };
      c.connexions += 1;
      c.octets += octetsLisibles(l.octets_montants) + octetsLisibles(l.octets_descendants);
      c.derniere = vue;
      cibles.set(cle, c);
    }
    const lignesVue = [];
    for (const [cible, c] of cibles) {
      lignesVue.push(`<li data-cible="${attribut(cible)}">${echapper(cible)} — ${c.connexions} connexion${c.connexions > 1 ? "s" : ""}, ${c.octets} octets, vue de ${c.premiere} à ${c.derniere}</li>`);
    }
    for (const [, f] of refus) {
      const ou = f.hote ? ` vers ${echapper(f.hote)}` : "";
      if (f.carte) {
        lignesVue.push(`<li class="carte-relais" data-cible="carte_posee">carte réseau posée à la personne${ou} — ${f.fois} fois, dernière vue à ${f.derniere}</li>`);
        continue;
      }
      lignesVue.push(`<li class="refus-relais" data-cible="${attribut(f.raison)}">refus du relais (${echapper(f.raison)})${ou} — ${f.fois} fois, dernière vue à ${f.derniere}</li>`);
    }
    conteneur.innerHTML = lignesVue.length
      ? `<ul>${lignesVue.join("")}</ul>`
      : `<div class="ou">Relevé du relais : aucune connexion à montrer dans les dernières lignes.</div>`;
  });
}

// Après un tour — un sous-agent vient de passer par le relais —, la vue se
// relit seule : l'utilisateur ne recharge pas sa page à la main. Seulement si
// la page Sous-agents est ouverte : les autres vues n'ont pas à en payer le prix.
function rechargerReleveRelais() {
  const panneau = document.getElementById("sous-agents");
  if (panneau && panneau.style.display === "block") return chargerReleveRelais();
  return Promise.resolve();
}

// Le formulaire partagé vit dans le panneau d'où part le geste : créer/éditer
// depuis la page « Sous-agents » ne bascule pas sur l'écran Agents (bug UX
// remonté par Kev : il recréait des agents en croyant créer des sous-agents).
function placerFormulaireVersion(dansSousAgents) {
  const formulaire = document.getElementById("formulaire-version");
  // Par l'identifiant du panneau, puis dans le panneau : le même élément, et le
  // harnais de page (qui n'a pas `document.querySelector`) peut le suivre.
  const panneau = document.getElementById(dansSousAgents ? "sous-agents" : "agents");
  const destination = panneau ? panneau.querySelectorAll(".panel-body")[0] : null;
  if (destination && formulaire.parentElement !== destination) {
    destination.appendChild(formulaire);
  }
}

function fermerFormulaireVersion() {
  versionEnEdition = null;
  const formulaire = document.getElementById("formulaire-version");
  formulaire.hidden = true;
  // Le sous-menu de l'agent de base ne vaut que pour créer un sous-agent.
  document.getElementById("menu-agent-base").hidden = true;
  document.getElementById("version-agent").hidden = false;
  // Le marqueur de fin d'édition ne survit pas à la fermeture (relecture #91,
  // FAIBLE 2) : rouvrir le formulaire montre une création, pas l'édition d'une
  // version encore marquée.
  delete formulaire.dataset.versionEdition;
  document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "false");
  document.getElementById("formulaire-version-titre").textContent = "Créer une version";
  document.getElementById("bouton-creer-version").textContent = "Créer la version";
  document.getElementById("bouton-supprimer-version").hidden = true;
  document.getElementById("bloc-version-effort").hidden = true;
  // Vidé, pas seulement caché : des cases en attente d'une création
  // précédente seraient reprises par la suivante.
  document.getElementById("bloc-version-mcp").innerHTML = "";
  document.getElementById("bloc-version-mcp").hidden = true;
  document.getElementById("version-raison-orpheline").hidden = true;
  document.getElementById("version-raison-outil").hidden = true;
  document.getElementById("version-nom").value = "";
  leverErreurNomDeVersion();
  document.getElementById("version-modele-libre").value = "";
  document.getElementById("version-niveau").value = "prudent";
  document.getElementById("version-catalogue").value = "agent";
  const caseOutils = document.getElementById("version-outils-harnais");
  if (caseOutils) caseOutils.checked = false;
  const caseDistant = document.getElementById("version-acces-distant");
  if (caseDistant) caseDistant.checked = false;
  montrerCaseOutils();
  libellerLeNiveau();
}

// Les libellés du niveau suivent le catalogue de la version (décision
// 2026-11-14) : « agent » dit le niveau d'ouverture des conversations,
// « sous-agent » dit le droit du sous-agent.
function libellerLeNiveau() {
  // Le harnais de page ne porte pas tous les champs : un appel sur un
  // formulaire absent ne doit pas lever.
  // (le harnais de page fabrique des éléments sans .options non plus).
  const selectNiveau = document.getElementById("version-niveau");
  const selectCatalogue = document.getElementById("version-catalogue");
  if (!selectNiveau || !selectCatalogue || !selectNiveau.options) return;
  const catalogue = selectCatalogue.value;
  const LIBELLES = catalogue === "sous-agent" ? {
    prudent: "Prudent — lecture seule",
    confiance: "Confiance — écritures validées sur la carte",
    autonome: "Autonome — écritures libres, commandes validées sur la carte",
    dangereux: "Dangereux — sans validation, sur mot écrit",
  } : {
    prudent: "Prudent — tout se demande",
    confiance: "Confiance — lecture du coffre libre",
    autonome: "Autonome — coffre et commandes libres",
    dangereux: "Dangereux — hors du coffre aussi, sur confirmation",
  };
  for (const option of selectNiveau.options) {
    option.textContent = LIBELLES[option.value] || option.textContent;
  }
}

function basculerFormulaireVersion() {
  placerFormulaireVersion(false);
  const formulaire = document.getElementById("formulaire-version");
  if (formulaire.hidden) {
    fermerFormulaireVersion();
    formulaire.hidden = false;
    document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "true");
    chargerMcpDuFormulaire();
  } else {
    fermerFormulaireVersion();
  }
}

async function ouvrirEditionVersion(id, depuisSousAgents = false) {
  const v = dernieresVersions.find((x) => x.id === id);
  if (!v) return;
  placerFormulaireVersion(depuisSousAgents);
  versionEnEdition = id;
  // Visible tout de suite (retour du 2026-11-14) : la sonde des modèles qui
  // suit peut durer, le premier clic ne doit pas sembler sans effet.
  document.getElementById("formulaire-version").hidden = false;
  document.getElementById("formulaire-version-titre").textContent =
    depuisSousAgents ? `Modifier le sous-agent « ${v.nom} »` : `Modifier « ${v.nom} »`;
  document.getElementById("bouton-creer-version").textContent = "Enregistrer";
  document.getElementById("bouton-supprimer-version").hidden = false;
  document.getElementById("version-nom").value = v.nom;
  document.getElementById("version-agent").value = v.agent;
  document.getElementById("version-outil").value = v.outil;
  const raisonOutil = document.getElementById("version-raison-outil");
  raisonOutil.textContent = v.outil_disparu ? texteRaisonOutil(v) : "";
  raisonOutil.hidden = !v.outil_disparu;
  await chargerModelesDeLOutil();
  const choix = document.getElementById("version-modele-choix");
  if (!choix.hidden) {
    if (![...choix.options].some((o) => o.value === v.modele)) {
      const opt = document.createElement("option");
      opt.value = v.modele;
      opt.textContent = v.modele || "défaut de l'outil";
      choix.appendChild(opt);
    }
    choix.value = v.modele;
  } else {
    document.getElementById("version-modele-libre").value = v.modele;
  }
  document.getElementById("version-catalogue").value = v.catalogue === "sous-agent" ? "sous-agent" : "agent";
  const caseOutilsVersion = document.getElementById("version-outils-harnais");
  if (caseOutilsVersion) caseOutilsVersion.checked = v.outils_harnais === true;
  const caseDistantVersion = document.getElementById("version-acces-distant");
  if (caseDistantVersion) caseDistantVersion.checked = v.acces_distant === true;
  montrerCaseOutils();
  libellerLeNiveau();
  // Un niveau sans option (écrit à la main) retombe sur Prudent plutôt que
  // sur un choix vide que l'enregistrement refuserait.
  const choixNiveauVersion = document.getElementById("version-niveau");
  choixNiveauVersion.value = v.niveau || "prudent";
  if (!choixNiveauVersion.value) choixNiveauVersion.value = "prudent";
  const selectEffort = document.getElementById("version-effort");
  selectEffort.innerHTML = ["aucun", "faible", "normal", "eleve"].map((n) => {
    const niveau = (v.effort_niveaux || {})[n] || { possible: true, raison: "" };
    const note = niveau.possible && niveau.raison ? ` (${niveau.raison})` : "";
    return `<option value="${n}"${n === v.effort ? " selected" : ""}${niveau.possible ? "" : " disabled"}${niveau.raison ? ` title="${attribut(niveau.raison)}"` : ""}>${LIBELLES_EFFORT[n]}${echapper(note)}</option>`;
  }).join("");
  document.getElementById("bloc-version-effort").hidden = false;
  const blocMcp = document.getElementById("bloc-version-mcp");
  blocMcp.innerHTML = v.orpheline ? "" : blocMcpVersion(v);
  blocMcp.hidden = v.orpheline;
  accorderShellEtReserves();
  // Une version orpheline le dit dans le formulaire aussi : le diagnostic ne
  // vivait pas que dans la liste (relecture #91, FAIBLE 7).
  const raisonOrpheline = document.getElementById("version-raison-orpheline");
  raisonOrpheline.hidden = !v.orpheline;
  if (v.orpheline) raisonOrpheline.textContent = texteRaisonOrpheline(v);
  document.getElementById("formulaire-version").hidden = false;
  // Marqueur de fin : le formulaire est entièrement pré-rempli (le select
  // d'effort compris, posé après la sonde des modèles) — les scénarios
  // l'attendent plutôt qu'un délai.
  document.getElementById("formulaire-version").dataset.versionEdition = id;
  document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "true");
}

// 2026-11-18 : un MCP réservé sans shell (gmail) et « outils du harnais » ne
// se cochent pas ensemble — la fiche du MCP l'interdit, et le serveur refuse
// de toute façon. L'un coché grise l'autre, raison au survol : on ne peut pas
// atteindre l'état interdit d'un clic. Les cases grisées par le serveur
// (version ACP) ne passent pas par ici : elles n'ont pas l'attribut.
const RAISON_RESERVE_SANS_SHELL = "réservé à une session sans shell (fiche du MCP) : décochez « outils du harnais »";
const RAISON_HARNAIS_BLOQUE = "un MCP réservé sans shell est coché (gmail) : décochez-le d'abord";
function accorderShellEtReserves() {
  const caseHarnais = document.getElementById("version-outils-harnais");
  const blocHarnais = document.getElementById("bloc-version-outils");
  if (!caseHarnais) return;
  const reserves = [...document.querySelectorAll("#bloc-version-mcp input[data-reserve-sans-shell]")];
  const harnais = !!blocHarnais && !blocHarnais.hidden && caseHarnais.checked;
  const reserveCochee = reserves.some((c) => c.checked);
  caseHarnais.disabled = reserveCochee && !harnais;
  if (blocHarnais) blocHarnais.title = caseHarnais.disabled ? RAISON_HARNAIS_BLOQUE : "";
  for (const c of reserves) {
    c.disabled = harnais && !c.checked;
    c.closest("label").title = c.disabled ? RAISON_RESERVE_SANS_SHELL : "";
  }
}
document.getElementById("version-outils-harnais")?.addEventListener("change", accorderShellEtReserves);
document.getElementById("bloc-version-mcp").addEventListener("change", accorderShellEtReserves);

// Les MCP d'une version pas encore enregistrée sous ce couple agent × outil
// (création, ou agent/outil changé en édition) : proposés tout de suite,
// cochés « en attente », envoyés avec « Créer » ou « Enregistrer ».
function mcpEnAttente() {
  const bloc = document.querySelector("#bloc-version-mcp [data-mcp-attente]");
  return bloc ? [...bloc.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value) : null;
}

function chargerMcpDuFormulaire() {
  const agent = document.getElementById("version-agent").value;
  const outil = document.getElementById("version-outil").value;
  const v = versionEnEdition ? dernieresVersions.find((x) => x.id === versionEnEdition) : null;
  const blocMcp = document.getElementById("bloc-version-mcp");
  if (v && v.agent === agent && v.outil === outil) {
    blocMcp.innerHTML = v.orpheline ? "" : blocMcpVersion(v);
    blocMcp.hidden = v.orpheline;
    accorderShellEtReserves();
    return undefined;
  }
  if (!agent || !outil) { blocMcp.hidden = true; return undefined; }
  const gardes = new Set(mcpEnAttente() || (v ? v.mcp : []));
  return tenter(async () => {
    // 2026-11-16 : le catalogue suit le panneau d'origine du formulaire —
    // les MCP interdits à un sous-agent arrivent déjà grisés, avec leur
    // raison (liste unique côté serveur).
    const catalogue = document.getElementById("version-catalogue").value || "agent";
    const rep = await appel("GET", `/versions/mcp?agent=${encodeURIComponent(agent)}&outil=${encodeURIComponent(outil)}&catalogue=${encodeURIComponent(catalogue)}`);
    if (document.getElementById("version-agent").value !== agent
        || document.getElementById("version-outil").value !== outil) return;
    if (rep.mcp_grise) {
      blocMcp.innerHTML = `<div class="ou mcp-version" data-mcp-attente>MCP : <span class="muet">${echapper(rep.mcp_grise)}</span></div>`;
    } else {
      const cases = rep.mcp_proposes.length
        ? rep.mcp_proposes.map((m) => `
        <label class="case-mcp"${m.configurable ? "" : ` title="${attribut(m.raison)}"`}>
          <input type="checkbox" value="${attribut(m.nom)}"${m.configurable && gardes.has(m.nom) ? " checked" : ""}${m.configurable ? "" : " disabled"}${m.configurable && m.reserve_sans_shell ? " data-reserve-sans-shell" : ""}>
          <span class="case-mcp-nom">${echapper(m.nom)}</span>${m.configurable ? "" : ` <span class="case-mcp-raison">(${echapper(m.raison)})</span>`}
        </label>`).join("")
        : `<span class="muet">l'agent « ${echapper(agent)} » ne déclare aucun MCP</span>`;
      blocMcp.innerHTML = `<div class="ou mcp-version" data-mcp-attente>MCP : ${cases}</div>`;
    }
    blocMcp.hidden = false;
    accorderShellEtReserves();
  });
}

document.getElementById("version-outil").addEventListener("change", () => { chargerModelesDeLOutil(); chargerMcpDuFormulaire(); montrerCaseOutils(); });
document.getElementById("version-catalogue").addEventListener("change", () => { libellerLeNiveau(); chargerMcpDuFormulaire(); });
document.getElementById("version-agent").addEventListener("change", () => chargerMcpDuFormulaire());

document.getElementById("bouton-creer-version-deplier").onclick = () => basculerFormulaireVersion();
document.getElementById("bouton-annuler-version").onclick = () => fermerFormulaireVersion();
document.getElementById("bouton-supprimer-version").onclick = () => {
  if (!versionEnEdition) return undefined;
  if (!confirm("Supprimer cette version ? L'agent du coffre n'est pas touché.")) return undefined;
  return tenter(async () => {
    await appel("POST", `/versions/${versionEnEdition}/suppression`, {});
    await chargerVersions();
    fermerFormulaireVersion();
  });
};
// Un nom déjà pris se dit près du champ (2026-11-16) : le refus du serveur
// (« Une version s'appelle déjà « X » ») s'affiche sous la saisie, le focus y
// revient, et le formulaire reste ouvert — la prochaine frappe l'efface.
function erreurNomDeVersion(message) {
  const zone = document.getElementById("version-nom-erreur");
  if (!zone) return;
  zone.textContent = message;
  zone.hidden = false;
  // Surtout sur téléphone, où le formulaire vit sous le bas de l'écran :
  // le refus s'affiche près du champ **et** s'y amène.
  zone.scrollIntoView({ block: "center" });
  document.getElementById("version-nom").focus();
}

function leverErreurNomDeVersion() {
  const zone = document.getElementById("version-nom-erreur");
  if (zone) { zone.textContent = ""; zone.hidden = true; }
}

document.getElementById("version-nom").addEventListener("input", leverErreurNomDeVersion);

document.getElementById("bouton-creer-version").onclick = () => tenter(async () => {
  const choix = document.getElementById("version-modele-choix");
  const modele = choix.hidden ? document.getElementById("version-modele-libre").value : choix.value;
  const corps = {
    nom: document.getElementById("version-nom").value,
    agent: document.getElementById("version-agent").value,
    outil: document.getElementById("version-outil").value,
    modele,
    niveau: document.getElementById("version-niveau").value,
    catalogue: document.getElementById("version-catalogue").value,
  };
  const blocOutils = document.getElementById("bloc-version-outils");
  if (blocOutils && !blocOutils.hidden) corps.outils_harnais = document.getElementById("version-outils-harnais").checked;
  const blocDistant = document.getElementById("bloc-version-acces-distant");
  if (blocDistant && !blocDistant.hidden) corps.acces_distant = document.getElementById("version-acces-distant").checked;
  // Dangereux ne s'enregistre pas sans son mot écrit (le même que pour une
  // session) : un accident de select ne doit pas pouvoir l'armer.
  if (corps.niveau === "dangereux") {
    const mot = prompt("Niveau Dangereux : l'écriture et le terminal du sous-agent y passent sans validation.\nÉcrivez « dangereux » pour confirmer.");
    if (mot && mot.trim().toLowerCase() === "dangereux") corps.confirmation = "dangereux";
  }
  const mcpChoisis = mcpEnAttente();
  let enregistree = null;
  try {
    enregistree = versionEnEdition
      ? await appel("POST", `/versions/${versionEnEdition}/edition`, corps)
      : await appel("POST", "/versions", corps);
  } catch (e) {
    // Le refus le plus commun est le nom déjà pris : il se dit près du
    // champ, focus compris — et le formulaire reste ouvert.
    if (e instanceof Refus) erreurNomDeVersion(e.raison);
    throw e;
  }
  if (mcpChoisis && mcpChoisis.length && enregistree && enregistree.id) {
    // La version existe désormais : si l'envoi des MCP échoue, le formulaire
    // reste ouvert **en édition** de celle-ci — un nouveau clic réenvoie les
    // MCP au lieu de créer un doublon (revue de la PR #202).
    if (!versionEnEdition) {
      versionEnEdition = enregistree.id;
      document.getElementById("bouton-creer-version").textContent = "Enregistrer";
      document.getElementById("formulaire-version-titre").textContent = `Modifier « ${enregistree.nom} »`;
    }
    await appel("POST", `/versions/${enregistree.id}/mcp`, { mcp: mcpChoisis });
  }
  await chargerVersions();
  fermerFormulaireVersion();
});

// Cocher, décocher : la liste entière de la version part, et le serveur refuse
// ici — à la coche — un MCP qui ne peut pas partir. Un refus recharge la liste :
// la case revient à ce qui est vraiment enregistré. L'effort ne se règle plus
// que dans le formulaire d'édition (US-66) : le select porte l'id
// « version-effort » et n'est servi que quand une version est ouverte.
// Délégué au document filtré par le formulaire lui-même : le formulaire peut
// vivre sous #agents comme sous #sous-agents (il se déplace avec le geste).
// Posé sur les deux panneaux où le formulaire peut vivre, et non sur `document` :
// un écouteur d'élément est un geste que le harnais de page relève et éprouve.
function surChangementVersion(e) {
  const cible = e.target;
  if (!cible.closest || !cible.closest("#formulaire-version")) return undefined;
  if (cible.id === "version-effort" && versionEnEdition) {
    return tenter(async () => {
      try { await appel("POST", `/versions/${versionEnEdition}/effort`, { effort: cible.value }); }
      finally { await chargerVersions(); }
    });
  }
  if (!cible.dataset || !cible.dataset.versionMcp) return undefined;
  const id = cible.dataset.versionMcp;
  // Les cases de **cette** version : on les lit dans son bloc, pas dans la page.
  const bloc = cible.closest ? cible.closest("[data-mcp-de]") : null;
  const coches = bloc ? [...bloc.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value) : [];
  return tenter(async () => {
    try { await appel("POST", `/versions/${id}/mcp`, { mcp: coches }); }
    finally { await chargerVersions(); }
  });
}
for (const id of ["agents", "sous-agents"]) {
  const panneau = document.getElementById(id);
  if (panneau) panneau.addEventListener("change", surChangementVersion);
}

// Un clic sur un nom de la liste ouvre l'édition de cette version (US-66).
document.getElementById("agents").addEventListener("click", (e) => {
  const groupe = e.target.closest ? e.target.closest("[data-groupe-agent]") : null;
  if (groupe) {
    deplierGroupeAgent(groupe);
    return undefined;
  }
  const depart = e.target.closest ? e.target.closest("[data-depart-agent]") : null;
  if (depart) {
    const { departAgent: agent, departVersion: version, departLigne: ligne } = depart.dataset;
    // Les groupes dépliés le restent après le redessin (relecture 2026-12-10).
    const deplies = [...document.querySelectorAll("#liste-versions [data-groupe-agent]")]
      .filter((g) => g.getAttribute("aria-expanded") === "true").map((g) => g.dataset.groupeAgent);
    return tenter(async () => {
      await appel("POST", "/versions/defaut-agent", { agent, version });
      await chargerVersions();
      for (const g of document.querySelectorAll("#liste-versions [data-groupe-agent]")) {
        if ((deplies.includes(g.dataset.groupeAgent) || g.dataset.groupeAgent === agent)
            && g.getAttribute("aria-expanded") !== "true") deplierGroupeAgent(g);
      }
      // Le focus reste sur l'étoile de la même ligne, fixée ou retirée.
      const etoile = [...document.querySelectorAll("#liste-versions [data-depart-ligne]")]
        .find((b) => b.dataset.departLigne === ligne);
      if (etoile && typeof etoile.focus === "function") etoile.focus();
    });
  }
  const ouvrir = e.target.closest ? e.target.closest("[data-ouvrir-version]") : null;
  if (!ouvrir) return undefined;
  return ouvrirEditionVersion(ouvrir.dataset.ouvrirVersion);
});

// Cadrage 2026-11-06 : la page « Sous-agents » porte sa propre création et son
// édition — le formulaire partagé vit dans le panneau Agents, ouvert ici avec
// le catalogue pré-rempli.
async function ouvrirFormulaireDepuisSousAgents(id) {
  // Rester sur la page « Sous-agents » : le formulaire s'y affiche, l'écran de
  // navigation ne bascule pas sur Agents. Les versions sont chargées par le
  // chargeur du module (chargerSousAgents -> GET /versions) ; à défaut, relire.
  if (!dernieresVersions || !dernieresVersions.length) await chargerVersions();
  placerFormulaireVersion(true);
  if (id) {
    await ouvrirEditionVersion(id, true);
    return undefined;
  }
  const formulaire = document.getElementById("formulaire-version");
  // Toujours réinitialiser : un formulaire encore ouvert en édition gardait
  // l'id en édition, et « créer » devenait une édition déguisée (conversion
  // silencieuse d'un agent en sous-agent).
  fermerFormulaireVersion();
  formulaire.hidden = false;
  document.getElementById("formulaire-version-titre").textContent = "Créer un sous-agent";
  document.getElementById("bouton-creer-version").textContent = "Créer le sous-agent";
  document.getElementById("version-catalogue").value = "sous-agent";
  rendreMenuAgentBase();
  chargerMcpDuFormulaire();
  return undefined;
}

// Le sous-menu de l'agent de base d'un sous-agent (même motif que « Nouvelle
// session ») : tous les agents du coffre ; un clic sur l'agent le choisit et
// déplie ses versions, un clic sur une version en reprend l'outil et le modèle.
function rendreMenuAgentBase() {
  const menu = document.getElementById("menu-agent-base");
  const agents = [...document.getElementById("version-agent").options].map((o) => o.value);
  const modeles = dernieresVersions.filter((v) => !v.orpheline && !v.outil_disparu);
  menu.innerHTML = `<ul class="serveurs-mcp">${menuAgentsVersions(groupesParAgent(modeles, agents), (v) =>
    `<button type="button" class="nom-version" data-modele-version="${attribut(v.id)}">${echapper(v.nom)}</button>`)}</ul>`;
  menu.hidden = false;
  document.getElementById("version-agent").hidden = true;
}

function marquerAgentBase(agent) {
  for (const b of document.querySelectorAll("#menu-agent-base [data-groupe-agent]")) {
    b.setAttribute("aria-pressed", String(b.dataset.groupeAgent === agent));
  }
}

document.getElementById("menu-agent-base").addEventListener("click", (e) => {
  const groupe = e.target.closest ? e.target.closest("[data-groupe-agent]") : null;
  const choixAgent = document.getElementById("version-agent");
  if (groupe) {
    deplierGroupeAgent(groupe);
    choixAgent.value = groupe.dataset.groupeAgent;
    choixAgent.dispatchEvent(new Event("change"));
    marquerAgentBase(choixAgent.value);
    return undefined;
  }
  const bouton = e.target.closest ? e.target.closest("[data-modele-version]") : null;
  const v = bouton && dernieresVersions.find((x) => x.id === bouton.dataset.modeleVersion);
  if (!v) return undefined;
  return tenter(async () => {
    choixAgent.value = v.agent;
    choixAgent.dispatchEvent(new Event("change"));
    marquerAgentBase(v.agent);
    document.getElementById("version-outil").value = v.outil;
    await chargerModelesDeLOutil();
    chargerMcpDuFormulaire();
    montrerCaseOutils();
    const choix = document.getElementById("version-modele-choix");
    if (!choix.hidden && [...choix.options].some((o) => o.value === v.modele)) choix.value = v.modele;
    else if (choix.hidden) document.getElementById("version-modele-libre").value = v.modele;
    for (const b of document.querySelectorAll("#menu-agent-base [data-modele-version]")) {
      b.setAttribute("aria-pressed", String(b === bouton));
    }
  });
});
document.getElementById("sous-agents").addEventListener("click", (e) => {
  if (e.target.closest && e.target.closest("#bouton-creer-sous-agent")) {
    return ouvrirFormulaireDepuisSousAgents(null);
  }
  const ouvrir = e.target.closest ? e.target.closest("[data-ouvrir-version]") : null;
  if (!ouvrir) return undefined;
  return ouvrirFormulaireDepuisSousAgents(ouvrir.dataset.ouvrirVersion);
});

// Sous-menu « Version par défaut ▾ » (US-67) : le motif du menu Apparence —
// dépliage au clic, fermeture au choix, à Échap, ou au clic dehors ; les
// flèches déplacent le focus entre les entrées.
(() => {
  const bouton = document.getElementById("bouton-version-defaut");
  const menu = document.getElementById("menu-version-defaut");
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
    // Le harnais exerce ce geste sur un élément sans `focus`.
    if (rendreFocus && typeof bouton.focus === "function") bouton.focus();
  };
  bouton.onclick = (e) => {
    // Le harnais exerce ce geste avec un événement sans `stopPropagation`.
    if (e && e.stopPropagation) e.stopPropagation();
    if (menu.hidden) {
      menu.hidden = false; bouton.setAttribute("aria-expanded", "true");
      // Les favoris sont relus à chaque ouverture : un outil désinstallé depuis
      // ne reste pas proposé (relecture M2, n° 12).
      favorisConnus = null;
      afficherChoixModeleCourant();
    }
    else fermer(true);
  };
  menu.addEventListener("click", (e) => {
    const cible = e.target.closest ? e.target.closest("[data-version-defaut]") : null;
    if (!cible) return;
    e.stopPropagation();
    const version = cible.dataset.versionDefaut;
    tenter(async () => { await appel("POST", "/versions/defaut", { version }); await chargerVersions(); });
    fermer(false);
  });
  menu.addEventListener("keydown", (e) => {
    const liste = [...menu.querySelectorAll("button")];
    const i = liste.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!liste.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); liste[(i + 1) % liste.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); liste[(i - 1 + liste.length) % liste.length].focus(); }
  });
  bouton.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu-version-defaut") && !e.target.closest("#bouton-version-defaut")) fermer(false); });
})();


// Le menu « + » de la barre de conversation (2026-11-16) : la version et le
// niveau, hors de la vue tant qu'on ne les demande pas. Même motif que
// « Version par défaut » — Échap, clic dehors, flèches entre les choix. Les
// flèches passent d'un choix à l'autre ; un choix se déroule à Entrée ou Espace.
(() => {
  const bouton = document.getElementById("bouton-options");
  const menu = document.getElementById("menu-options");
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
    // Le harnais exerce ce geste sur un élément sans `focus`.
    if (rendreFocus && typeof bouton.focus === "function") bouton.focus();
  };
  bouton.onclick = (e) => {
    if (e && e.stopPropagation) e.stopPropagation();
    if (menu.hidden) {
      // Le « + » s'ouvre avec la ligne « Agent ▾ » repliée (2026-12-12).
      const ligne = document.getElementById("titre-agents-session");
      if (ligne && ligne.getAttribute("aria-expanded") === "true" && typeof deplierAgentsSession === "function") deplierAgentsSession(ligne);
      menu.hidden = false; bouton.setAttribute("aria-expanded", "true");
    }
    else fermer(true);
  };
  menu.addEventListener("keydown", (e) => {
    // 2026-12-06 : le sous-menu agents → versions apporte des boutons (dont
    // certains repliés) à côté du sélecteur de niveau.
    const liste = [...menu.querySelectorAll("select, button")].filter((c) => !c.hidden && !c.disabled
      && (typeof c.getClientRects !== "function" || c.getClientRects().length > 0));
    const i = liste.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!liste.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); liste[(i + 1) % liste.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); liste[(i - 1 + liste.length) % liste.length].focus(); }
  });
  bouton.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  // La question de reprise (US-83) suit un choix du menu et lui rend le focus :
  // y répondre ne ferme pas le menu.
  document.addEventListener("click", (e) => {
    if (!menu.hidden && !e.target.closest("#menu-options") && !e.target.closest("#bouton-options")
        && !e.target.closest("#reprise-version")) fermer(false);
  });
})();

// Configuration → Voix (2026-11-16) : les adresses, modèles et voix des
// services STT et TTS. Les champs montrent la valeur en vigueur (réglage
// enregistré, sinon environnement) ; vider un champ revient à l'environnement.
const CHAMPS_VOIX = { stt_url: "voix-stt-url", stt_modele: "voix-stt-modele", tts_url: "voix-tts-url",
  tts_modele: "voix-tts-modele", tts_voix: "voix-tts-voix" };
function chargerReglagesVoix() {
  return tenter(async () => {
    const r = await appel("GET", "/voix/reglages");
    for (const [cle, id] of Object.entries(CHAMPS_VOIX)) {
      const champ = document.getElementById(id);
      champ.value = r[cle] || "";
      // L'environnement, dit en clair : c'est là que revient un champ vidé.
      champ.placeholder = (r.environnement && r.environnement[cle]) ? "environnement : " + r.environnement[cle] : (champ.dataset.aide || champ.placeholder);
    }
  });
}
document.getElementById("bouton-enregistrer-voix").onclick = () => tenter(async () => {
  const corps = {};
  for (const [cle, id] of Object.entries(CHAMPS_VOIX)) corps[cle] = document.getElementById(id).value.trim();
  await appel("POST", "/voix/reglages", corps);
  document.getElementById("voix-test-resultat").textContent = "Réglages enregistrés.";
  await chargerReglagesVoix();
  await chargerVoix();
});
document.getElementById("bouton-tester-voix").onclick = () => tenter(async () => {
  const sortie = document.getElementById("voix-test-resultat");
  sortie.textContent = "Test en cours…";
  const r = await appel("POST", "/voix/test", {});
  const dire = (s) => !s.configure ? `${s.nom} : non configurée`
    : `${s.nom} (${s.service}) : ${s.joignable ? "joignable" : "injoignable"}`;
  sortie.textContent = [r.dictee, r.ecoute].map(dire).join(" — ");
});
