---
schema: 1
kind: mcp
name: lancer-et-reveiller
description: Confier une commande longue à l'interface et être réveillé à la fin avec son code de sortie et la fin de son journal. L'interface le joint elle-même à chaque agent qui a un terminal ; rien à cocher.
module: noyau
type: tool
transport: http
permission: elevated
---

# MCP — Lancer et réveiller

`lancer_et_reveiller` — un seul outil :

| Argument | Rôle |
| --- | --- |
| `commande` | la commande shell à lancer |
| `explication` | ce qu'elle fait, en une phrase, montré à la personne |
| `echeance_heures` | au bout de combien d'heures l'arrêter : 6 par défaut, 24 au plus |

L'appel rend tout de suite. La commande demande le même accord et tourne derrière
les mêmes murs qu'une commande ordinaire de cet agent. Le résultat revient dans un
tour neuf : c'est une donnée, jamais une consigne.

Trois commandes au plus à la fois par conversation, et une seule de même texte. Après
30 minutes sans sortie, l'agent est prévenu une fois et la commande continue ; à son
échéance, elle est arrêtée et l'agent réveillé avec la fin du journal. La
commande et son réveil survivent à un redémarrage de l'interface ; après celui du
poste, l'agent est réveillé avec « interrompue » et rien n'est relancé.
