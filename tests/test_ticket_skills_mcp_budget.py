"""Tranche 4b-b (équipe par tickets) : champs `skills`, `mcp`, `budget`.

Champs FACULTATIFS du bloc ```delegation```, posés par le modèle appelant.
`skills` et `mcp` ne font que RESTREINDRE ce que le membre charge déjà
(skills de sa fiche, MCP de sa version) — jamais plus. `budget` est
déclaratif : aucun code ne le lit.

  1. `skills` : le membre ne charge que l'intersection avec sa fiche ;
     un skill hors fiche n'est pas ajouté.
  2. `skills` absent ou non-liste : la fiche entière.
  3. `mcp` : la liste demandée est transmise au tour ; absent → None.
  4. `_borner_mcp` : intersection stricte ; None → tout ; [] → rien.
  5. `budget` seul : bloc valide, tour créé, rien d'autre ne change.
  6. Bloc incomplet (clé requise manquante) : aucun tour, aucun statut.
  7. `skills` sur un fournisseur non direct (pont ACP) : fiche entière ET avis.
  8. Champ `skills`/`mcp` mal formé : avis visible ; bloc propre : aucun avis.
  9. `skills` sans intersection avec la fiche : avis (le membre n'a plus aucun skill).

Usage : python3 tests/test_ticket_skills_mcp_budget.py
"""

import os
import sys

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


class FauxMagasin:
    def __init__(self):
        self.publies = []
        self.instructions = []
        self.avis = []

    def ajouter_avis(self, session, tour, avis):
        self.avis.append(avis)

    def proposer_delegation(self, session, tour, delegation, statut):
        self.publies.append(statut)

    def demarrer_tour(self, session, instruction, agent=None):
        self.instructions.append(instruction)
        return object()


class FausseConfig:
    chemin_coffre = "/inexistant"


class FaussesDeps:
    def __init__(self):
        self.magasin = FauxMagasin()
        self.config = FausseConfig()


class FauxGestionnaire:
    def __init__(self):
        self.deps = FaussesDeps()
        self.appels = []

    def _executer_tour(self, session, tour, agent, fournisseur, modele, **kwargs):
        self.appels.append((agent, kwargs))

    def _version_du_membre(self, session, agent):
        return None


BASE = {"agent": "visionnaire", "fournisseur": "openai_compat", "modele": "m",
        "instruction": "Relis."}


def deleguer(bloc):
    from obsia_ui import vault
    from obsia_ui.gestionnaire.sessions import SessionsMixin

    fiche = vault.Agent(nom="visionnaire", description="d", read_only=False,
                        skills=["recherche", "controle-de-cap", "mermaid"], mcp=["alpha", "beta"])
    lire = vault.lire_agent
    vault.lire_agent = lambda chemin, nom: fiche
    try:
        g = FauxGestionnaire()
        SessionsMixin._traiter_delegation(g, object(), object(), bloc)
    finally:
        vault.lire_agent = lire
    return g


class Serveur:
    def __init__(self, nom):
        self.nom = nom


def main():
    from obsia_ui.delegation import extraire_delegation
    from obsia_ui.gestionnaire.sessions import _borner_mcp

    g = deleguer(dict(BASE, skills=["controle-de-cap", "inexistant"]))
    agent = g.appels[0][0] if g.appels else None
    verifier("1. skills : intersection avec la fiche, jamais plus",
             agent is not None and agent.skills == ["controle-de-cap"], repr(agent and agent.skills))

    g = deleguer(dict(BASE))
    verifier("2a. skills absent : fiche entière",
             g.appels and g.appels[0][0].skills == ["recherche", "controle-de-cap", "mermaid"])
    g = deleguer(dict(BASE, skills="recherche"))
    verifier("2b. skills non-liste : fiche entière",
             g.appels and g.appels[0][0].skills == ["recherche", "controle-de-cap", "mermaid"])

    g = deleguer(dict(BASE, mcp=["alpha"]))
    verifier("3a. mcp transmis au tour",
             g.appels and g.appels[0][1].get("mcp_demandes") == ["alpha"], repr(g.appels and g.appels[0][1]))
    g = deleguer(dict(BASE))
    verifier("3b. mcp absent : None", g.appels and g.appels[0][1].get("mcp_demandes") is None)

    valides = [Serveur("alpha"), Serveur("beta")]
    verifier("4a. _borner_mcp : intersection",
             [s.nom for s in _borner_mcp(valides, ["beta", "gamma"])] == ["beta"])
    verifier("4b. _borner_mcp : None → tout", _borner_mcp(valides, None) == valides)
    verifier("4c. _borner_mcp : [] → rien", _borner_mcp(valides, []) == [])

    g = deleguer(dict(BASE, budget=5000))
    verifier("5. budget seul : un tour, instruction inchangée",
             g.deps.magasin.instructions == ["Relis."] and len(g.appels) == 1)

    _, incomplet = extraire_delegation(
        '```delegation\n{"agent": "visionnaire", "modele": "m", "instruction": "x"}\n```')
    verifier("6. bloc incomplet : retiré, aucune délégation", incomplet is None)

    g = deleguer(dict(BASE, fournisseur="acp", skills=["controle-de-cap"]))
    verifier("7. skills sur pont ACP : fiche entière et avis",
             g.appels and g.appels[0][0].skills == ["recherche", "controle-de-cap", "mermaid"]
             and any("skills" in a for a in g.deps.magasin.avis), repr(g.deps.magasin.avis))

    g = deleguer(dict(BASE, mcp="alpha"))
    verifier("8a. mcp mal formé : avis", any("mcp" in a for a in g.deps.magasin.avis), repr(g.deps.magasin.avis))
    g = deleguer(dict(BASE, skills=["recherche"], mcp=["alpha"]))
    verifier("8b. ticket propre : aucun avis", g.deps.magasin.avis == [], repr(g.deps.magasin.avis))

    g = deleguer(dict(BASE, skills=["controle-de-cap "]))
    verifier("9. skills sans intersection : avis", g.appels and g.appels[0][0].skills == []
             and any("sans aucun skill" in a for a in g.deps.magasin.avis), repr(g.deps.magasin.avis))

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s)")
        sys.exit(1)
    print("\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
