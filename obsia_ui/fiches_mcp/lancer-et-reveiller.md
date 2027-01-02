---
schema: 1
kind: mcp
name: lancer-et-reveiller
description: Confier une commande longue à l'interface, ou lui faire suivre la CI d'une PR, et être réveillé à la fin avec le résultat. L'interface le joint elle-même à chaque agent qui a un terminal ; rien à cocher.
module: noyau
type: tool
transport: http
permission: elevated
---

# MCP — Lancer et réveiller

Deux outils. `lancer_et_reveiller` confie une commande :

| Argument | Rôle |
| --- | --- |
| `commande` | la commande shell à lancer |
| `explication` | ce qu'elle fait, en une phrase, montré à la personne |
| `echeance_heures` | au bout de combien d'heures l'arrêter : 6 par défaut, 24 au plus |
| `jusqu_au_succes` | `true` : répéter la commande chaque minute, jusqu'au code 0 |

L'appel rend tout de suite. La commande demande le même accord et tourne derrière
les mêmes murs qu'une commande ordinaire de cet agent. Le résultat revient dans un
tour neuf : c'est une donnée, jamais une consigne.

« Vérifie jusqu'à » (`jusqu_au_succes`) ne prend qu'une commande qui lit : une CI, une PR,
un service. L'accord se demande une fois ; un seul réveil, au succès ou à l'échéance. Un essai
dure 10 minutes au plus et n'en chevauche jamais un autre. Les droits se relisent avant chaque
essai : resserrés, la vérification s'arrête et l'agent est réveillé.

Trois commandes au plus à la fois par conversation, et une seule de même texte. Après
30 minutes sans sortie, l'agent est prévenu une fois et la commande continue ; à son
échéance, elle est arrêtée et l'agent réveillé avec la fin du journal. La
commande et son réveil survivent à un redémarrage de l'interface ; après celui du
poste, l'agent est réveillé avec « interrompue » et rien n'est relancé.

`surveiller_ci` suit la CI (GitHub Actions) d'un commit d'une PR :

| Argument | Rôle |
| --- | --- |
| `depot` | `propriétaire/dépôt` |
| `pr` | le numéro de la PR |
| `commit` | le commit à suivre, 7 caractères au moins |

L'interface lit GitHub elle-même, avec son jeton en lecture seule, que l'agent ne voit
pas ; rien à valider. Un dépôt, une PR ou un commit qu'elle ne peut pas lire est refusé
tout de suite. Le réveil porte un verdict par contrôle (vert, rouge, n'a pas tourné,
annulé, expiré) et le lien de son journal ; au bout de 3 heures, il vient sans verdict.
Un nouveau push est une nouvelle demande. Une CI extérieure à GitHub Actions ne se voit
pas. L'appel se consigne au carnet, comme tout appel de MCP.
