// --- Rattraper une coupure du flux (chantier 2026-11-03) --------------------
//
// Un flux SSE ne rejoue **pas** ce qu'il a manqué : quand il se coupe au milieu
// d'un tour, les événements du trou sont perdus avec lui. Symptôme observé : trois
// tours terminés côté serveur, l'écran figé sur l'état d'avant la coupure, et
// l'impression d'un agent muet. Trois rattrapages, du plus précis au plus sûr :
//
//   1. `onopen` de la source : le navigateur vient de rouvrir seul après une
//      coupure — c'est le seul instant où l'on peut relire l'état complet ;
//   2. retour de visibilité : l'onglet a pu rester caché pendant la coupure, donc
//      rater aussi la réouverture ;
//   3. un filet périodique, **seulement pendant qu'un tour est en cours**, pour le
//      cas où `onopen` ne vient pas (connexion acceptée qui ne rend plus rien).
//
// Une page au repos ne relit pas la conversation : le filet est rangé dès que le
// tour se termine.
const INTERVALLE_TOUR_MS = 15000;
let minuterieTour = null;

function tourEnCours() {
  return Boolean(dernierEtat && (dernierEtat.tours || []).some((tour) => !tour.termine));
}

function surveillerLeTour() {
  if (tourEnCours() && minuterieTour === null) {
    minuterieTour = setInterval(() => rafraichir(), INTERVALLE_TOUR_MS);
  } else if (!tourEnCours() && minuterieTour !== null) {
    clearInterval(minuterieTour);
    minuterieTour = null;
  }
}

function rangerLeFilet() {
  if (minuterieTour !== null) clearInterval(minuterieTour);
  minuterieTour = null;
}

// Chaque relecture prend un numéro : une plus récente rend la précédente inutile,
// **même si elle revient après elle** — le réseau ne garantit pas l'ordre des
// réponses. Même garde que `relireListes` : c'est ce qui manquait pour que le GET
// lent du filet ou du `onopen` ne réaffiche pas « en cours » et ne réarme pas le
// filet juste après la fin d'un tour (relecture du Contradicteur, PR #128).
let rafraichirSeq = 0;

function rafraichir() {
  return tenter(async () => {
    if (!idSessionCourante) return;
    const demandee = idSessionCourante;
    const seq = ++rafraichirSeq;
    const etat = await appel("GET", `/sessions/${demandee}`);
    // On a changé de conversation pendant l'appel : cet état n'est plus le bon.
    if (demandee !== idSessionCourante) return;
    // Une relecture plus récente est partie depuis : la sienne est plus juste que
    // la mienne, quel que soit l'ordre d'arrivée. On se tait — sinon le plus
    // ancien écrase le plus récent, et le filet se réarme sur un tour fini.
    if (seq !== rafraichirSeq) return;
    dernierEtat = etat;
    const choixNiveau = document.getElementById("choix-niveau");
    if (document.activeElement !== choixNiveau) choixNiveau.value = etat.niveau || "prudent";
    const bandeau = document.getElementById("bandeau-dangereux");
    bandeau.hidden = etat.niveau !== "dangereux";
    bandeau.textContent = etat.niveau === "dangereux"
      ? "Niveau Dangereux — lecture, écriture hors du coffre et commandes accordées d'office, y compris une commande qui lirait un secret. Seule la lecture d'un fichier secret nommé reste refusée. Il retombe en Prudent au redémarrage de l'interface."
      : "";
    rendreTache(etat);
    rendreBoucle(etat);
    // Le choix de version sous « Envoyer » suit l'état qui vient d'être relu.
    afficherChoixVersionCourante();
    // Tranche D (US-53) : la disposition affichée est celle de la session
    // courante — sa copie propre si elle existe, le défaut global sinon.
    // `chargerDispositionPourSession` ne recharge que quand la cible change.
    await chargerDispositionPourSession();
    // Une relecture plus récente a pu partir pendant ce chargement : c'est elle
    // qui armera ou rangera le filet, sur un état plus récent que le nôtre.
    if (seq !== rafraichirSeq) return;
    // Le filet suit l'état qu'on vient de lire : armé pendant un tour, rangé après.
    surveillerLeTour();
  });
}

// un seul écouteur pour toute la liste des chantiers, comme pour les décisions
document.getElementById("chantiers").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-chantier]");
  if (bouton) ouvrirChantier(bouton.dataset.chantier);
});

document.getElementById("bouton-chantiers").onclick = () => basculerModule("chantiers");

// un seul écouteur pour toute la liste des équipes, comme pour les chantiers
document.getElementById("equipes").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-equipe]");
  if (bouton) rappelerEquipe(bouton.dataset.equipe);
});


// Les serveurs MCP : même geste que les équipes — un bouton qui ouvre, un bouton
// qui referme, et un seul écouteur pour toutes les lignes de la liste. `onclick`
// et non `addEventListener`, comme les autres gestes de cette page : le harnais
// (`tests/harnais_page.mjs`) rejoue les gestes déclarés en `on…`, et un écouteur
// qu'il ne voit pas serait un geste que personne ne vérifie.


document.getElementById("fichiers").onclick = surCoffre;
// On rouvre toujours à la racine — son chargeur, `ouvrirCoffre` : une position
// mémorisée mais invisible change le sens du premier clic.
// US-79 (phase 27) : « Fichiers » est une entrée de Configuration, née du registre.

