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

// Le direct (tranche 1 du 2026-11-12) : le flux pousse chaque fragment de
// réponse et de raisonnement, et il serait absurde de payer un `GET
// /sessions/<id>` complet — l'état de **toute** la conversation — pour un
// fragment que le serveur vient de nous donner. Le morceau s'ajoute donc au
// tour en cours **en page**, et la relecture complète reste réservée à
// l'ouverture, à la coupure, à la fin du tour et au repli.
//
// Le repli est la garde : un morceau qui n'a pas son tour (état jamais relu,
// conversation changée pendant l'appel, tour déjà terminé) rend `false`, et
// l'appelant retombe sur `rafraichir()` — un fragment ne se perd jamais, il
// coûte au pire une relecture.
//
// Le reste de l'état (présence des agents, niveau, usage du contexte) reste
// celui de la dernière relecture : c'est le contrat, un fragment de texte
// n'écrit rien dans le coffre — ce qui écrit relit, comme avant.
function appliquerMorceau(type, morceau) {
  if (typeof morceau !== "string") return false;
  if (!dernierEtat || dernierEtat.id !== idSessionCourante) return false;
  const tours = dernierEtat.tours || [];
  for (let i = tours.length - 1; i >= 0; i--) {
    if (!tours[i].termine) {
      // Un morceau appliqué rend caduque toute relecture **en vol** : partie
      // avant le morceau, elle porte un état plus ancien que l'écran, et
      // l'appliquer ferait disparaître un texte déjà lu (PR #128, même garde :
      // son numéro est dépassé, elle se taira à son retour). C'est la course
      // que la relecture adverse a nommée : le filet du tour et le `open`
      // d'après coupure relisent, eux, **après** le morceau, donc sur un
      // numéro frais.
      rafraichirSeq += 1;
      if (type === "reponse") tours[i].reponse = (tours[i].reponse || "") + morceau;
      else tours[i].raisonnement = (tours[i].raisonnement || "") + morceau;
      rendreTache(dernierEtat);
      return true;
    }
  }
  return false;
}

// Le cran « sorties assumées » (2026-11-22) : le serveur dit son échéance, la
// page dit ce qu'il reste. Une échéance passée, absente ou illisible ne s'affiche
// pas — dans le doute, la carte se pose et l'écran ne doit pas mentir sur un
// cran qui n'est plus. La minute suffit : ce qui compte, c'est la retombée visible.
function majSortiesAssumees(expiration) {
  const el = document.getElementById("sorties-assumees");
  const moment = new Date(expiration || "").getTime();
  const restantes = isNaN(moment) ? 0 : Math.max(0, moment - Date.now());
  if (!expiration || restantes <= 0) {
    el.hidden = true;
    el.textContent = "";
    return false;
  }
  const minutes = Math.ceil(restantes / 60000);
  const reste = minutes >= 60 ? `${Math.floor(minutes / 60)} h ${minutes % 60} min` : `${minutes} min`;
  el.hidden = false;
  el.textContent = `Sorties assumées : plus aucune carte, ${reste} restantes (secrets refusés ou masqués).`;
  return true;
}

// Le temps restant avance tout seul : le cran expire aussi quand aucun
// événement ne retrace l'état — une session ouverte et oubliée ne doit pas
// afficher un cran échu.
setInterval(() => { if (dernierEtat) majSortiesAssumees(dernierEtat.sorties_assumees || ""); }, 60000);

// Une relecture à la fois (2026-12-16) : chaque événement du flux qui n'est pas
// un morceau de texte demande une relecture, et un tour à outils en pousse des
// dizaines — 249 `GET` de 530 Ko en cinq minutes avaient figé le navigateur du
// téléphone. Une demande faite pendant qu'une relecture est en vol attend donc
// son retour, et toutes celles qui arrivent entre-temps n'en font qu'**une**,
// partie après : elle lit un état au moins aussi récent que chacune d'elles.
// On n'attend que la relecture de la conversation **ouverte** : celle d'une
// conversation qu'on vient de quitter ne retarde pas l'ouverture de la suivante.
// Une relecture qui ne revient pas (connexion morte sans se fermer) ne retient
// pas la suite au-delà de `RELECTURE_BLOQUEE_MS` : la suivante part quand même,
// et `rafraichirSeq` fera taire la vieille si elle finit par revenir.
// Les demandes en attente ne sont pas accrochées à la relecture en vol : elles
// sont servies par la **prochaine relecture qui part**, quelle qu'elle soit —
// celle d'après le retour, celle de secours, celle d'une autre conversation.
// Accrochées à une relecture bloquée, elles resteraient suspendues avec elle
// (relecture de la PR #336).
const RELECTURE_BLOQUEE_MS = 30000;
let relectureEnVol = null;
let relectureEnVolPour = null;
let relectureEnVolDepuis = 0;
let relectureEnAttente = null;  // { promesse, servir } : les demandes à servir
function rafraichir() {
  if (!relectureEnVol || relectureEnVolPour !== idSessionCourante
      || Date.now() - relectureEnVolDepuis > RELECTURE_BLOQUEE_MS) return lancerRelecture();
  if (!relectureEnAttente) {
    let servir;
    const promesse = new Promise((resoudre) => { servir = resoudre; });
    relectureEnAttente = { promesse, servir };
  }
  return relectureEnAttente.promesse;
}

function lancerRelecture() {
  // Partie maintenant, cette relecture lit un état postérieur à toutes les
  // demandes en attente : c'est elle qui les sert.
  const servies = relectureEnAttente;
  relectureEnAttente = null;
  const relecture = tenter(async () => {
    try {
      await relireLEtat();
    } finally {
      if (servies) servies.servir();
      // Une relecture abandonnée (bloquée, ou d'une conversation quittée) qui
      // revient enfin ne relance rien : ses successeurs sont déjà partis.
      if (relectureEnVol === relecture) {
        relectureEnVol = null;
        // La suivante part **dans** cette action, avant que `tenter` la clôture :
        // elle est intérieure à l'enchaînement, comme quand deux relectures se
        // chevauchaient, et ne lève donc pas le refus que celle-ci vient de
        // rencontrer (CI de la PR #336, `test_disposition_par_chantier_page`, 11).
        if (relectureEnAttente) lancerRelecture();
      }
    }
  });
  relectureEnVol = relecture;
  relectureEnVolPour = idSessionCourante;
  relectureEnVolDepuis = Date.now();
  return relecture;
}

// Le corps d'une relecture : lire la conversation ouverte et la redessiner.
async function relireLEtat() {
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
  marquerLu(etat);
  const choixNiveau = document.getElementById("choix-niveau");
  if (document.activeElement !== choixNiveau) choixNiveau.value = etat.niveau || "prudent";
  if (typeof majLigneNiveau === "function") majLigneNiveau();
  majSortiesAssumees(etat.sorties_assumees || "");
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

