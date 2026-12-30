// ---- La voix (phase 16, US-28 à US-30) -----------------------------------
// Deux services du réseau privé, deux gestes, et une règle qui passe avant les
// deux : **ne jamais perdre ce qui est déjà écrit dans la zone de message**.
// Un service vocal éteint ne coûte pas une phrase tapée — l'échec part par la
// zone de refus, celle qui sert à tous les gestes, et la zone de message n'est
// remplie qu'en cas de succès.
let voixEtat = { dictee: { disponible: false }, ecoute: { disponible: false } };
// Le dernier fil rendu, pour retrouver le texte d'un tour au clic sur
// « Écouter » : le bouton ne porte qu'un index, pas le texte — une réponse
// entière dans un attribut HTML serait échappée une seconde fois pour rien.
let dernierFil = { tours: [] };

async function chargerVoix() {
  // Une absence de voix n'est pas une panne : l'interface marche sans, donc
  // l'échec de cette requête ne s'annonce pas. Au pire, un micro grisé.
  try {
    voixEtat = await appel("GET", "/voix");
  } catch (e) {
    voixEtat = { dictee: { disponible: false }, ecoute: { disponible: false } };
  }
  const dicter = document.getElementById("bouton-dicter");
  if (!dicter) return;
  // 2026-11-16 : le micro reste visible — qui arrive doit savoir que la dictée
  // existe —, grisé avec sa raison quand elle ne peut pas marcher ici.
  const raison = raisonSansDictee();
  dicter.setAttribute("aria-disabled", raison ? "true" : "false");
  dicter.title = raison || "Dicter";
  direVoix("");
}

// Pourquoi la dictée ne peut pas marcher ici, ou "" si elle le peut. Le
// service manquant passe d'abord : c'est le seul des deux qu'on règle depuis
// l'interface (Configuration → Voix).
function raisonSansDictee() {
  if (!(voixEtat.dictee && voixEtat.dictee.disponible)) {
    return "La dictée n'est pas configurée : aucun service de reconnaissance vocale — à régler dans Configuration → Voix.";
  }
  if (typeof window === "undefined" || !window.isSecureContext) {
    return "La dictée demande HTTPS (ou localhost) : le navigateur n'ouvre pas le micro sur une page en HTTP.";
  }
  return "";
}

// Au toucher d'un micro grisé, la raison s'écrit sous la barre (un téléphone
// n'a pas de survol) ; quand c'est la configuration qui manque, avec le lien
// qui l'ouvre.
function expliquerSansDictee(raison) {
  const zone = document.getElementById("voix-etat");
  if (!zone) return;
  zone.textContent = raison + " ";
  if (!(voixEtat.dictee && voixEtat.dictee.disponible)) {
    const lien = document.createElement("button");
    lien.type = "button";
    lien.className = "lien";
    lien.dataset.ouvrirVoix = "";
    lien.textContent = "Régler la voix";
    lien.onclick = () => basculerModule("voix-reglages");
    zone.appendChild(lien);
  }
}

// L'état de la voix se dit à côté de ses boutons : « Transcription en cours »
// n'est pas un refus, c'est un progrès, et il n'a rien à faire dans la zone
// d'erreur. Les **échecs**, eux, prennent la même zone que tous les autres.
function direVoix(texte) {
  const zone = document.getElementById("voix-etat");
  if (zone) zone.textContent = texte || "";
}

// Retire un message d'attente, et lui seul : la lecture et la dictée partagent
// la zone, l'une n'efface pas ce que l'autre vient d'y écrire.
function retirerVoix(texte) {
  const zone = document.getElementById("voix-etat");
  if (zone && zone.textContent === texte) zone.textContent = "";
}

// `fetch` directement, et non `appel` : `appel` parle JSON, ceci est un son.
// Le refus, lui, se lève exactement comme ailleurs (`Refus` porte le message du
// serveur, qui nomme déjà le service) — c'est ce qui fait que la voix n'a pas
// ses propres règles d'erreur.
async function appelAudio(chemin, corps, entetes, signal) {
  let rep;
  try {
    rep = await fetch(chemin, {
      method: "POST",
      headers: Object.assign({ "Authorization": "Bearer " + jeton }, entetes),
      body: corps,
      signal,
    });
  } catch (e) {
    throw new Refus(0, "OBSIA-UI ne répond pas — l'interface n'a pas pu le joindre. "
      + "Vérifiez qu'il tourne, puis rechargez la page. (" + e.message + ")");
  }
  if (!rep.ok) {
    const donnees = await rep.json().catch(() => null);
    throw new Refus(rep.status, donnees && donnees.erreur
      ? donnees.erreur
      : `Le serveur a refusé (${rep.status}) sans dire pourquoi.`);
  }
  return rep;
}

// Un appel à la voix, à l'attente bornée (2026-12-24) : le serveur coupe un
// service muet, mais une connexion figée entre lui et la page ne rendrait jamais
// rien. La marge laisse au serveur le temps de dire son refus ; la limite couvre
// aussi le corps, lu ici (`lire` : `json` ou `blob`). Une pièce jointe passe par
// `appelAudio` sans limite : un gros fichier a le droit d'être lent.
async function appelVoix(chemin, corps, entetes, lire) {
  const limite = (voixEtat.delai ?? 30) + 15;
  const coupure = new AbortController();
  const minuterie = setTimeout(() => coupure.abort(), limite * 1000);
  try {
    const rep = await appelAudio(chemin, corps, entetes, coupure.signal);
    return await rep[lire]();
  } catch (e) {
    if (!coupure.signal.aborted) throw e;
    throw new Refus(0, `OBSIA-UI n'a pas répondu à temps (${limite} s) : la connexion est peut-être coupée. Réessayez.`);
  } finally {
    clearTimeout(minuterie);
  }
}

// Envoie un son au service de reconnaissance vocale et pose le texte rendu.
function envoyerDictee(blob, nom) {
  return tenter(async () => {
    const attente = "Transcription en cours…";
    direVoix(attente);
    let donnees;
    try {
      donnees = await appelVoix("/voix/dictee", blob, {
        "Content-Type": blob.type || "application/octet-stream",
        "X-Nom-Fichier": nom || "dictee.webm",
      }, "json");
    } finally {
      // Un échec se lit dans la zone de refus : rien n'est plus en cours.
      retirerVoix(attente);
    }
    const champ = document.getElementById("instruction");
    if (champ && donnees && donnees.texte) {
      // On **ajoute** au lieu de remplacer : si une phrase était déjà tapée,
      // dicter la suite ne doit pas l'effacer.
      champ.value = champ.value.trim()
        ? champ.value.replace(/\s+$/, "") + " " + donnees.texte
        : donnees.texte;
      champ.dispatchEvent(new Event("input"));
    }
    direVoix("Dictée transcrite.");
  });
}

// Le micro n'existe qu'en contexte sûr (HTTPS ou localhost) et l'interface est
// servie en HTTP sur le réseau : là, dicter n'est pas possible, et le micro
// grisé le dit au lieu de faire semblant. Une dictée par fichier
// rejoindra ce chemin quand l'interface sera servie en HTTPS — pas avant, parce
// qu'un sélecteur de fichier dans cette page est interdit par l'US-4.
async function dicter() {
  const raison = raisonSansDictee();
  if (raison) {
    expliquerSansDictee(raison);
    return;
  }
  // `typeof` et non `navigator.` : cette page tourne aussi dans le harnais de
  // test, où il n'y a pas de navigateur — une référence nue y ferait un rejet
  // non attrapé, alors que l'absence de micro est un cas normal.
  const micro = typeof navigator !== "undefined" && navigator.mediaDevices
    && navigator.mediaDevices.getUserMedia && window.MediaRecorder;
  if (!micro) {
    direVoix("Ce navigateur n'offre pas d'enregistrement du micro : ici, dicter n'est pas possible.");
    return;
  }
  let flux;
  try {
    flux = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    // Micro refusé (permission, matériel absent) : on le dit, sans appel serveur.
    direVoix("Le micro n'est pas accessible : " + (e && e.message ? e.message : "refusé") + ".");
    return;
  }
  const morceaux = [];
  const enregistreur = new MediaRecorder(flux);
  enregistreur.ondataavailable = (e) => { if (e.data && e.data.size) morceaux.push(e.data); };
  enregistreur.onstop = () => {
    flux.getTracks().forEach((p) => p.stop());  // le micro s'éteint vraiment
    const blob = new Blob(morceaux, { type: enregistreur.mimeType || "audio/webm" });
    envoyerDictee(blob, "dictee.webm");
  };
  enregistreur.start();
  direVoix("Parlez… un second appui sur le micro arrête et transcrit.");
  const bouton = document.getElementById("bouton-dicter");
  if (bouton) {
    bouton.classList.add("enregistre");
    bouton.setAttribute("aria-label", "Arrêter la dictée");
    bouton.onclick = () => {
      bouton.classList.remove("enregistre");
      bouton.setAttribute("aria-label", "Dicter");
      bouton.onclick = dicter;
      enregistreur.stop();
    };
    return;
  }
  enregistreur.stop();
}

// Lit une réponse. Le son ne touche jamais le disque : une URL d'objet, jouée,
// puis révoquée — un tour relu ne doit pas rester en mémoire de la page.
// Une lecture à la fois (2026-12-24) : chaque appui lance une synthèse sur le
// service, et des appuis répétés s'y empilaient. Pendant la préparation, un
// appui de plus ne fait rien ; ensuite, il remplace la lecture qui se joue.
let lecturePreparee = false;
let arreterLecture = () => {};

function bloquerEcoute(bloque) {
  lecturePreparee = bloque;
  document.querySelectorAll("[data-ecouter]").forEach((b) => b.setAttribute("aria-disabled", String(bloque)));
}

async function ecouter(index) {
  if (lecturePreparee) return;
  const tour = (dernierFil.tours || [])[index];
  if (!tour || !tour.reponse) return;
  const attente = "Préparation de la lecture…";
  arreterLecture();
  bloquerEcoute(true);
  await tenter(async () => {
    direVoix(attente);
    const son = await appelVoix(
      "/voix/ecoute",
      JSON.stringify({ texte: typeof texteAEcouter === "function" ? texteAEcouter(tour.reponse) : tour.reponse }),
      { "Content-Type": "application/json" },
      "blob",
    );
    const url = URL.createObjectURL(son);
    const audio = new Audio(url);
    audio.onended = () => URL.revokeObjectURL(url);
    arreterLecture = () => { audio.pause(); URL.revokeObjectURL(url); };
    await audio.play();
  });
  // Réussie ou non : `tenter` a déjà dit le refus.
  retirerVoix(attente);
  bloquerEcoute(false);
}

// Un refus s'annonce **une fois**, au même endroit, quel que soit le geste qui l'a
// provoqué. La zone vit hors de `#tache` : voir le commentaire dans la page.
function annoncerRefus(message) {
  const zone = document.getElementById("refus");
  if (!zone) return;
  // `textContent` et non `innerHTML` : ces messages portent des noms venus du
  // coffre, on ne les interprète pas comme du balisage.
  zone.textContent = message;
  zone.style.display = "block";
}

function leverRefus() {
  const zone = document.getElementById("refus");
  if (!zone) return;
  // Le message part avec l'affichage : un texte périmé qui reste dans le
  // document finit toujours par se voir — un changement de style, une capture,
  // une lecture d'écran.
  zone.textContent = "";
  zone.style.display = "none";
}

// L'enchaîneur. **Tout ce qui suit un appel vit dans l'action** : un refus
// l'interrompt, donc rien ne s'exécute comme si l'appel avait réussi — vider le
// champ d'instruction, fermer un panneau, changer de session. Un enchaînement qui
// aboutit lève le refus précédent, sans effacer celui qu'un appel intérieur vient
// d'annoncer (`enchainements` compte les actions en vol : le plus extérieur décide).
let enchainements = 0;
let refusAnnonce = false;

async function tenter(action) {
  enchainements += 1;
  const premier = enchainements === 1;
  if (premier) refusAnnonce = false;
  try {
    return await action();
  } catch (e) {
    refusAnnonce = true;
    if (e instanceof Refus) {
      annoncerRefus(e.raison);
    } else {
      // Une erreur qu'on n'a pas prévue se dit quand même : le silence est le seul
      // cas inacceptable. La console garde la trace brute, l'écran dit l'essentiel.
      console.error(e);
      annoncerRefus("L'interface a rencontré une erreur inattendue : " + e.message);
    }
    return undefined;
  } finally {
    enchainements -= 1;
    if (premier && !refusAnnonce) leverRefus();
  }
}

function echapper(texte) {
  const d = document.createElement("div");
  d.textContent = texte;
  return d.innerHTML;
}

// `echapper` suffit pour du texte, pas pour une valeur placée entre guillemets
// dans un attribut : un guillemet y sortirait de l'attribut.
function attribut(valeur) {
  return String(valeur).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
}


