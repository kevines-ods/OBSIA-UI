"""Les fichiers servis sans jeton (l'interface, les polices) et la liste
du coffre.

Méthodes du gestionnaire, étape 5 du découpage : une classe par domaine,
assemblée dans `Gestionnaire`. Les dépendances passent par `self.deps`.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from .. import coffre, voix

class StatiqueMixin:
    """Les fichiers servis sans jeton (l'interface, les polices) et la liste"""

    def _lire(self, texte: str) -> None:
        """Un texte entre, un son sort (US-29, phase 16).

        La réponse n'est **pas** du JSON : ce sont les octets du service de
        synthèse, tels quels, avec leur type. L'écran en fait une source
        d'audio et la joue ; il ne décode rien, il ne stocke rien.
        """
        # Un texte vide est une **faute du client**, pas du service : il n'a
        # rien demandé à lire. `voix.synthetiser` le refuse aussi (défense en
        # profondeur), mais il le refuserait en `ReponseInattendue` — un 502
        # qui accuserait le service d'un vide qu'il n'a pas causé.
        if not (texte or "").strip():
            self._json(400, {"erreur": "rien à lire : le texte est vide"})
            return
        try:
            audio, type_audio = voix.synthetiser(self.deps.config, texte)
        except voix.ServiceVocalInjoignable as exc:
            self._json(
                503,
                {"erreur": str(exc), "service": exc.nom, "adresse": exc.service},
            )
            return
        except voix.ReponseInattendue as exc:
            self._json(502, {"erreur": str(exc), "service": voix.NOM_ECOUTE})
            return
        self._octets(200, audio, type_audio)

    def _get_coffre(self, chemin: str, morceaux: list[str]) -> None:
        # Lire les fichiers du coffre, et rien d'autre (US-37,
        # critère 16). Les deux routes sont des GET ; il n'existe
        # aucune route qui écrive, renomme ou supprime — la lecture
        # seule n'est pas promise ici, elle est constatée par l'absence.
        demandes = parse_qs(urlparse(self.path).query, keep_blank_values=True)
        relatif = demandes.get("chemin", [""])[0]
        try:
            if morceaux == ["coffre", "fichier"]:
                self._json(200, coffre.lire(self.deps.config.chemin_coffre, relatif))
            else:
                self._json(200, coffre.lister(self.deps.config.chemin_coffre, relatif))
        except coffre.HorsCoffre as exc:
            # 403 : le chemin existe peut-être, mais il n'est pas dans
            # le coffre — et on le nomme tel qu'il a été demandé.
            self._json(403, {"erreur": str(exc)})
        except coffre.Absent as exc:
            self._json(404, {"erreur": str(exc)})
        except (
            coffre.PasUnDossier,
            coffre.PasUnFichier,
            coffre.TropGros,
            coffre.PasDuTexte,
        ) as exc:
            # 400 : la demande ne vise pas ce qu'il faut, ou ce qu'on
            # refuse de faire — la raison est dans le message.
            self._json(400, {"erreur": str(exc)})
        return
