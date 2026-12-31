# Les fiches des outils que l'interface sert elle-même

Un outil servi par l'interface est déclaré **ici**, pas dans le coffre : le
contrat d'OBSIA (§5) admet deux déclarants, et le critère est *qui sert
l'outil*. Les serveurs que le coffre sert lui-même, ou qu'un tiers sert,
gardent leur fiche dans `OBSIA/IA/MCP/`.

Une fiche a le format d'une fiche d'OBSIA — frontmatter `schema`, `kind: mcp`,
`name` (le nom du fichier), `description`, `module`, `transport`,
`permission` (`normal` ou `elevated`), et les classes d'outils —, contrôlé par
`tests/test_outils_de_l_interface.py`. Elle s'écrit par une PR de ce dépôt,
jamais depuis l'interface en marche.

Un même nom déclaré plusieurs fois, ici, dans le coffre ou des deux côtés, est
refusé (US-136).
