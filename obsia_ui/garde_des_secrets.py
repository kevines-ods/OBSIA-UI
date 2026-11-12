"""La garde des secrets avant une écriture (contrat §4).

Un secret ne se recopie **jamais** dans une note, un aperçu, une copie ou un
journal : la seule chose qu'on sait faire honnêtement est de **refuser**
d'écrire ce qui en porte la forme. On reconnaît donc quelques formes très
caractéristiques — celles qu'un humain reconnaîtrait à l'œil — et on ne prétend
rien de plus : une valeur inventée sans forme connue passera.

Ce que la garde rend, quand elle reconnaît quelque chose, est le **nom de la
forme** (« clé privée PEM », « jeton GitHub »…), jamais la valeur : un message de
refus qui recopierait le secret ferait exactement ce qu'on veut éviter.
"""

import re

#: Les formes reconnues, du plus sûr au plus large. Elles servent à deux endroits :
#: la ligne de tour (`ligne_de_tour.py`) et l'archivage du courrier (`courrier.py`).
FORMES = (
    (re.compile(r"age-secret-key-1", re.IGNORECASE), "clé d'âge chiffrante"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "clé privée PEM"),
    (re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"), "jeton GitHub"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "clé d'API à préfixe sk-"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "clé d'accès AWS"),
)

def forme_reconnue(texte: str) -> str:
    """Le nom de la forme de secret trouvée dans `texte`, ou "" — jamais la valeur."""
    if not isinstance(texte, str):
        return ""
    for motif, nom in FORMES:
        if motif.search(texte):
            return nom
    return ""
