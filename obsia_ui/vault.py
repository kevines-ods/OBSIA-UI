"""Lecture du coffre OBSIA — agents uniquement pour cette tranche.

Ne dépend d'aucune bibliothèque YAML (cf. docs/STACK.md, aucune dépendance) :
le frontmatter d'un agent suit un format volontairement simple, documenté au
§5 de VAULT-CONTRACT.md — clé: valeur, listes en «- élément» — et c'est ce
format précis, pas du YAML général, qu'on lit ici.

Les skills et le MCP ne sont pas chargés ici : le chargement est paresseux,
à la demande du modèle (docs/PLAN.md, décision structurante « Accès au
coffre »). Cette tranche ne les expose pas encore.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


class CoffreIntrouvable(Exception):
    pass


class AgentIntrouvable(Exception):
    pass


class FicheIllisible(Exception):
    """Un fichier de `IA/agents/` est là, mais son contenu ne se lit pas.

    Porte le **nom du fichier fautif**, parce que c'est la seule chose qui
    permette de le réparer : « une fiche ne se lit pas » sans le nom de la fiche
    laisse l'auteur du coffre chercher à l'aveugle dans un dossier qui en compte
    des dizaines. Une erreur qui ne nomme personne ne se corrige pas.

    Elle remplace les `ValueError` (frontmatter jamais refermé) et `KeyError`
    (clé `name` ou `description` absente) qui remontaient telles quelles : le
    serveur n'avait alors rien à dire à l'écran, alors qu'ici il a de quoi
    écrire une phrase utile — et la phrase nomme le fichier.
    """

    def __init__(self, fichier: str, raison: str):
        self.fichier = fichier
        self.raison = raison
        super().__init__(f"la fiche d'agent « {fichier} » ne se lit pas — {raison}")


@dataclass(frozen=True)
class Agent:
    nom: str
    description: str
    read_only: bool
    skills: list[str] = field(default_factory=list)
    #: Les serveurs MCP que l'agent déclare (phase 21) : une version n'en
    #: prend jamais d'autres.
    mcp: list[str] = field(default_factory=list)
    corps: str = ""  # le reste du fichier après le frontmatter — le prompt de base


def _dossier_agents(chemin_coffre: str) -> str:
    dossier = os.path.join(chemin_coffre, "OBSIA", "IA", "agents")
    if not os.path.isdir(dossier):
        raise CoffreIntrouvable(
            f"'{dossier}' n'existe pas — vérifier OBSIA_VAULT_PATH : il doit "
            "pointer vers le dossier qui CONTIENT OBSIA/, pas vers OBSIA/ "
            "lui-même."
        )
    return dossier


def lire_frontmatter(texte: str) -> tuple[dict, str]:
    """Découpe '---\\n...\\n---\\ncorps' en (champs, corps).

    Ne comprend que ce que le §5 du contrat autorise : clé: valeur sur une
    ligne, ou une liste de '- élément' sous une clé sans valeur.

    Publique, et non plus privée : les carnets du coffre se lisent ailleurs que
    par les agents (`chantiers.py`, phase 7), et la façon de lire une note du
    coffre ne se réécrit pas une deuxième fois.
    """
    lignes = texte.splitlines()
    if not lignes or lignes[0].strip() != "---":
        raise ValueError("frontmatter absent ou mal formé (pas de '---' initial)")

    fin = None
    for i in range(1, len(lignes)):
        if lignes[i].strip() == "---":
            fin = i
            break
    if fin is None:
        raise ValueError("frontmatter jamais refermé (pas de second '---')")

    champs: dict = {}
    cle_liste_courante = None
    for ligne in lignes[1:fin]:
        if not ligne.strip():
            continue
        if ligne.lstrip().startswith("- "):
            if cle_liste_courante is None:
                raise ValueError(f"élément de liste sans clé précédente : {ligne!r}")
            champs[cle_liste_courante].append(ligne.lstrip()[2:].strip())
            continue
        if ":" not in ligne:
            raise ValueError(f"ligne de frontmatter incompréhensible : {ligne!r}")
        cle, _, valeur = ligne.partition(":")
        cle = cle.strip()
        valeur = valeur.strip()
        if valeur == "":
            champs[cle] = []
            cle_liste_courante = cle
        else:
            champs[cle] = valeur
            cle_liste_courante = None

    corps = "\n".join(lignes[fin + 1 :]).strip("\n")
    return champs, corps


def _liste(valeur) -> list[str]:
    """Une clé de liste du frontmatter : `- a` sous la clé, ou `[]` écrit sur
    la ligne (un agent qui ne déclare rien) — jamais une chaîne lue lettre à
    lettre."""
    if isinstance(valeur, list):
        return [v for v in valeur if v]
    if isinstance(valeur, str) and valeur.strip() not in ("", "[]"):
        return [v.strip() for v in valeur.strip("[]").split(",") if v.strip()]
    return []


def lister_agents(chemin_coffre: str) -> list[Agent]:
    """Un agent par fichier de IA/agents/*.md — reflète exactement le coffre
    (US-5) : rien n'est mis en cache au-delà de l'appel courant.

    Un seul fichier mal formé suffit à rendre la liste illisible : on lit **tout**
    le dossier, et on ne peut pas répondre « voici les agents » en taisant celui
    qu'on n'a pas su lire — l'écran proposerait alors un coffre amputé sans que
    personne ne sache qu'il l'est. La liste est donc refusée **entière**, avec le
    nom du fichier fautif : même règle que la présence (« on ne peut compter sur
    personne »), sauf qu'ici elle dit pourquoi.
    """
    dossier = _dossier_agents(chemin_coffre)
    agents = []
    for nom_fichier in sorted(os.listdir(dossier)):
        if not nom_fichier.endswith(".md"):
            continue
        chemin = os.path.join(dossier, nom_fichier)
        try:
            with open(chemin, "r", encoding="utf-8") as f:
                champs, corps = lire_frontmatter(f.read())
            nom = champs["name"]
            description = champs["description"]
        except (ValueError, KeyError, OSError, UnicodeDecodeError) as exc:
            raise FicheIllisible(nom_fichier, _raison_de_lecture(exc)) from exc
        agents.append(
            Agent(
                nom=nom,
                description=description,
                # `read_only` reste **obligatoire** (`champs[...]`, pas `.get`) :
                # une fiche qui l'omet ne doit pas devenir silencieusement
                # modifiable. Elle est mal formée, et `FicheIllisible` le dit en
                # la nommant — refuser bruyamment vaut mieux que deviner.
                read_only=champs["read_only"] == "true",
                skills=champs.get("skills", []),
                mcp=_liste(champs.get("mcp")),
                corps=corps,
            )
        )
    return agents


def _raison_de_lecture(exc: Exception) -> str:
    """La raison de la panne, en une phrase qui dit **quoi** corriger.

    Sans cela, l'auteur du coffre lit `KeyError: 'name'` et doit deviner dans
    quel fichier, et laquelle des clés du frontmatter est en cause.
    """
    if isinstance(exc, KeyError):
        return f"la clé {exc.args[0]!r} manque au frontmatter"
    if isinstance(exc, UnicodeDecodeError):
        return "le fichier n'est pas de l'UTF-8"
    if isinstance(exc, OSError):
        return f"le fichier ne s'ouvre pas ({exc.strerror})"
    return str(exc)


def lire_agent(chemin_coffre: str, nom: str) -> Agent:
    for agent in lister_agents(chemin_coffre):
        if agent.nom == nom:
            return agent
    raise AgentIntrouvable(f"agent '{nom}' absent de IA/agents/ dans le coffre")
