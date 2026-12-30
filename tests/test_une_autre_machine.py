"""Une autre machine (P2 des permissions en trois niveaux, US-133, critère 26).

En Autonome, consulter une machine demande **un** accord, valable pour cette
machine et cette conversation ; chaque modification a sa carte. Ce que cette
suite prouve :

  1. ce qui est une simple lecture distante, et tout ce qui n'en est pas une ;
  2. la même machine sous deux noms n'en fait qu'une ;
  3. la porte : dix lectures, une carte ; deux modifications, deux de plus ;
     un refus n'ouvre rien ; une autre conversation redemande ;
  4. l'accord survit à un redémarrage de l'interface.

Usage : python3 tests/test_une_autre_machine.py
"""
import json
import os
import shlex
import shutil
import sys
import tempfile
import threading
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import actions_importantes as ai, lecture_distante as ld  # noqa: E402
from obsia_ui.gestionnaire import sessions as module_sessions  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Session  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    if not condition:
        echecs += 1
    print(("OK    " if condition else "ÉCHEC ") + libelle + ("" if condition else f" — {detail}"))


base = tempfile.mkdtemp(prefix="obsia-machine-")
try:
    ld.CONFIG_SSH = os.path.join(base, "config")
    with open(ld.CONFIG_SSH, "w", encoding="utf-8") as f:
        f.write("Host pve hyperviseur\n  HostName 10.0.0.5\n  User root\n"
                "Host nas\n  HostName NAS.maison\n  Port 2222\nHost ct-*\n  HostName %h.maison\nHost *\n  User x\n")

    def lu(commande):
        """Les machines consultées, ou le type de l'action importante."""
        j = ai.examiner(commande, dossier=base, zones=(base,), worktrees=(base,))
        return j.importante[0] if j.importante else sorted(j.machines)

    PVE = ["10.0.0.5"]
    # --- 1. les lectures ----------------------------------------------------------
    LECTURES = [
        "ssh pve uptime", "ssh root@pve 'df -h; free -m'", "ssh -q -T pve uname -a", "ssh -o ConnectTimeout=5 pve uptime",
        "ssh -oBatchMode=yes -l root pve id", "/usr/bin/ssh pve ls -la /var/log", "ssh pve 'cat /etc/hosts | grep pve'",
        "ssh pve \"grep -rn 'erreur' /var/log/syslog | tail -20\"", "ssh pve 'ls /x 2>/dev/null'", "ssh pve 'ls /x 2>&1 | head'",
        "ssh pve 'cd /var/log && ls -t | head -5'", "ssh pve qm list", "ssh pve 'pct config 101'", "ssh pve pvesm status",
        "ssh pve 'zpool status; zfs list'", "ssh pve systemctl status nginx --no-pager", "ssh pve systemctl --user list-timers",
        "ssh pve systemctl --failed", "ssh pve 'journalctl -u nginx -n 50 --no-pager --since today'",
        "ssh pve \"docker ps --format '{{.Names}} {{.Status}}'\"", "ssh pve docker logs --tail 50 web",
        "ssh pve docker compose -f /srv/x/compose.yml ps", "ssh pve \"find /srv -name '*.yml' -maxdepth 2\"",
        "ssh pve \"awk '{print \\$1}' /etc/hosts\"", "ssh pve \"sed -n '1,20p' /etc/fstab\"", "ssh pve \"cat /etc/hosts | sed 's/a/b/g'\"",
        "ssh pve 'ip -br a'", "ssh pve ip route show", "ssh pve 'ss -tlnp'", "ssh pve 'date +%F'", "ssh pve hostname -f",
        "ssh pve 'ps aux | sort -rnk 3 | head'", "ssh pve crontab -l", "ssh pve 'top -bn1 | head'", "ssh pve dpkg -l",
        "ssh pve \"echo '---'; uptime\"", "cd /tmp; ssh pve uptime | head -3", "ssh pve 'ls /var/log/*.log'",
        "ssh pve \"grep '[[:space:]]' /etc/hosts\"", "timeout 10 ssh pve uptime", "ssh pve 'dmesg -T | tail'",
        # Relevés en rejouant de vraies commandes : la lecture enveloppée dans un shell.
        "ssh pve bash -s <<'EOF'\ncd /srv\nls | head; echo ===; grep -n \"x\\|y\" a\nEOF", "ssh pve 'bash -s' <<\"E\"\ndf -h\nE",
        "ssh pve bash <<'E'\nawk '{print $1}' /etc/hosts\nE", "ssh pve sh -s <<E\nuptime\nE", "ssh pve 'bash -c \"df -h; ls /x\"'",
        "ssh pve bash -s <<< uptime", "ssh pve 'bash -c \"ls /x/.env\"'", "ssh pve systemctl --failed --no-legend", "ssh pve \"grep '' /etc/hosts\"",
    ]
    for c in LECTURES:
        verifier(f"lecture : {c!r}", lu(c) == PVE, lu(c))

    IMBRIQUEE = "ls"
    for _ in range(6):
        IMBRIQUEE = "bash -c " + shlex.quote(IMBRIQUEE)
    IMBRIQUEE = "ssh pve " + shlex.quote(IMBRIQUEE)
    # --- et ce qui n'en est pas ---------------------------------------------------
    AUTRES = [
        "ssh pve", "ssh pve reboot", "ssh pve 'uptime; reboot'", "ssh pve 'uptime && rm -rf /x'", "ssh pve 'ls\nrm x'", "ssh pve 'ls & rm x'",
        "ssh pve outil-inconnu", "ssh pve 'echo x > /etc/x'", "ssh pve 'ls >> /x'", "ssh pve 'ls &> /x'", "ssh pve 'echo $(rm x)'",
        "ssh pve 'echo `rm x`'", "ssh pve \"$CMD\"", "ssh pve cat $F", "ssh $H uptime", "ssh pve 'cat $X'", "ssh pve 'X=1 ls'",
        "ssh pve sudo ls",  "ssh pve 'bash -s' < a.sh", "ssh pve bash", "ssh pve bash a.sh",
        "ssh pve 'bash -c \"ls; rm x\"'", "ssh pve 'bash -c \"bash -c \\\"rm x\\\"\"'", "ssh pve bash -s <<'E'\nls\nrm x\nE", "ssh pve bash -s x <<'E'\nls\nE",
        "ssh pve 'ls; bash' <<'E'\nls\nE", "ssh pve cat <<'E'\nx\nE", "ssh pve bash -s <<'E'\nls $X\nE", "ssh pve bash -s <<'E'\nif x; then ls; fi\nE",
        # Sans apostrophes, bash d'ici développe le texte avant de l'envoyer.
        "ssh pve bash -s <<E\nls '$X'\nE", "ssh pve bash -s <<E\nls \\`rm x\\`\nE", "ssh pve bash -s <<< \"$X\"", "ssh pve bash -s <<'E' <<'F'\nls\nE\nrm x\nF",
        "ssh pve 'bash -c \"ls\" x'", "echo x | ssh pve bash -s",
        "ssh pve 'ls $(mktemp)'", "ssh pve '[[ $(rm x) ]]; ls'", "ssh pve 'bash; ls' <<'E'\nls\nE",
        "ssh pve bash -s <<'E'\nls\nE\nssh pve bash -s <<'F'\nrm x\nF", IMBRIQUEE, "ssh pve 'cat <<E\nx\nE'",
        "ssh pve 'ls | xargs rm'", "ssh pve 'ls | sh'", "ssh pve 'ls | tee /x'", "ssh pve './ls'", "ssh pve /tmp/ls", "ssh pve 'if true; then ls; fi'",
        # Les commandes de lecture qui savent écrire ou lancer.
        "ssh pve find / -delete", "ssh pve 'find / -exec rm {} \\;'", "ssh pve find / -fprint /x", "ssh pve 'find / -del{ete,}'",
        "ssh pve 'find / {-delete,}'", "ssh pve \"find / $'-delete'\"", "ssh pve sort -o /x /y", "ssh pve sort -uo/x /y", "ssh pve sort --outp=/x /y",
        "ssh pve sort --compress-program=sh /y", "ssh pve uniq /a /b", "ssh pve date -s 2020-01-01", "ssh pve date 01010000", "ssh pve hostname neuf",
        "ssh pve sed -i s/a/b/ /x", "ssh pve \"sed 's/a/b/w /x' /y\"", "ssh pve \"sed 's/a/id/e' /y\"", "ssh pve \"sed -n '1w /x' /y\"", "ssh pve sed -f x /y",
        "ssh pve \"awk 'BEGIN{system(1)}'\"", "ssh pve \"awk '{print > 1}' /x\"", "ssh pve \"awk '{print | 1}' /x\"", "ssh pve awk -f x /y",
        "ssh pve awk -i inplace 1 /y", "ssh pve ss -K", "ssh pve ss -D /x", "ssh pve ip link set eth0 down", "ssh pve ip netns exec x ls", "ssh pve ip a add 1.2.3.4 dev x",
        "ssh pve journalctl --vacuum-time=1s", "ssh pve journalctl --rotate", "ssh pve journalctl --cursor-file=/x", "ssh pve dmesg -C", "ssh pve dmesg -c",
        "ssh pve crontab f", "ssh pve crontab -r", "ssh pve mount /x", "ssh pve top", "ssh pve zfs destroy x", "ssh pve zpool scrub x",
        "ssh pve qm stop 101", "ssh pve pct exec 101 ls", "ssh pve pvesh set /x", "ssh pve systemctl restart x", "ssh pve systemctl", "ssh pve docker -l info rm x",
        "ssh pve docker --log-level info rm x", "ssh pve docker exec web ls", "ssh pve docker build .", "ssh pve docker compose up -d", "ssh pve kubectl get secret x",
        "ssh pve '((rm x) )'", "ssh pve '[[ a ]] ; rm x'", "ssh pve 'ls() { rm x; }; ls'",
        # La ligne ssh elle-même.
        "ssh -A pve ls", "ssh -J x pve ls", "ssh -L 1:x:1 pve ls", "ssh -o ProxyCommand=id pve ls", "ssh -oLocalCommand=id pve ls", "ssh -F x pve ls",
        "ssh pve -oProxyCommand=id ls", "ssh pve -- ls", "ssh pve {-oProxyCommand=id,} ls", "ssh {pve,-A} ls", "ssh -f pve ls", "ssh ssh://pve ls",
        "PATH=. ssh pve ls", "env PATH=. ssh pve ls", "./ssh pve ls", "/srv/ssh pve ls", "echo pve | xargs ssh", "echo ls | xargs ssh pve",
        "ssh pve cat x{,';rm y'}", "ssh pve ls *", "ssh pve ls /x/*", "echo -delete | xargs ssh pve find /", "ssh pve \"find / -$'delete'\"", "ssh -p ls pve", "ssh -p", "ssh",
        "scp pve:/x .", "scp x pve:/y", "rsync -a pve:/x .", "sftp pve", "ansible all -m ping",
        "ssh pve ls; ssh pve reboot", "ssh pve ls && ssh-copy-id nas",
    ]
    for c in AUTRES:
        verifier(f"pas une lecture : {c!r}", lu(c) == "autre_machine", lu(c))
    for c in ("ssh pve cat /etc/shadow", "ssh pve cat /home/x/.ssh/id_rsa", "ssh pve 'cat .env'", "ssh pve 'grep x < /etc/shadow'",
              "ssh pve cat ~/.ssh/config", "ssh pve \"awk 1 /etc/shadow\"", "ssh pve cat /proc/1/environ",
              # Un joker, une recherche récursive, un `cd` : le secret n'est pas écrit en toutes lettres.
              "ssh pve 'cat /etc/shad*'", "ssh pve 'cat /etc/sh?dow'", "ssh pve 'tail /etc/*'", "ssh pve 'cat /e*/ssh/*'",
              "ssh pve 'cat /home/x/.ss*/id*'", "ssh pve 'cat /srv/x/.e*'", "ssh pve 'cat /srv/x/.?nv'", "ssh pve 'cd /srv; cat credentials'", "ssh pve 'cat /srv/id_*'", "ssh pve 'cat < /etc/shad*'",
              "ssh pve 'cat .ss*/config'", "ssh pve 'cat /root/*'", "ssh pve 'cat /home/x/.netr[c]'",
              "ssh pve 'grep -r . /etc'", "ssh pve 'grep -rn mot /'", "ssh pve 'grep -R mot /home/x'", "ssh pve 'grep -rn mot /root'",
              "ssh pve 'grep --recursive mot /etc/'", "ssh pve 'grep -rn mot'", "ssh pve 'grep -rn mot .'", "ssh pve 'grep -d recurse mot /etc'",
              "ssh pve 'grep -r -e mot /etc'", "ssh pve 'cd /srv; grep -r -emot /etc'", "ssh pve 'grep -r --regexp=mot /etc'", "ssh pve 'grep -A 3 -r mot /etc'", "ssh pve 'diff -r /etc /srv/x'", "ssh pve 'grep -r mot /et*'",
              "ssh pve 'cd /etc; cat shadow'", "ssh pve 'cd /etc && cat shad*'", "ssh pve 'cd /root/.ssh; cat config'",
              "ssh pve 'cd /etc; cd ssh; cat ssh_host_x'", "ssh pve 'cd /etc; grep -r mot'", "ssh pve 'cd /srv; cat ../etc/ssh/x'",
              "ssh pve 'cd /etc/ssh; cat < x'", "ssh pve 'bash -c \"cd /etc/ssh; cat x\"'", "ssh pve 'cd /srv; cd; grep -r mot .'",
              # Le dossier suivi est celui du shell qui lit : `cd -`, un sous-shell, un autre utilisateur.
              "ssh pve 'cd /etc/ssh; cd /srv; cd -; cat x'", "ssh pve 'cd /etc/ssh; cd /srv; cd ~-; cat x'", "ssh pve 'cd /etc/ssh; bash -c \"cd /tmp\"; cat x'",
              "ssh pve 'cd /etc/ssh; (cd /tmp; ls); cat x'", "ssh pve '(cd /etc/ssh; cat x)'", "ssh pve 'cd /etc/ssh; (ls; (cat x))'",
              "ssh pve 'cd /etc/ssh; bash -c \"cat x\"'", "ssh pve 'cd /etc/ssh; bash -c \"(cat x)\"'", "ssh pve 'cd ~root; cat x'", "ssh pve 'cat ~root/x'",
              "ssh pve 'grep -r mot ~x'", "ssh pve 'grep -r mot ~/'",
              # Sans fichier nommé, ou l'extension laissée au joker.
              "ssh pve getent shadow", "ssh pve 'getent gshadow x'", "ssh pve 'cat /etc/nginx/server.*'", "ssh pve 'cat /srv/x/prod.e*'",
              "ssh pve 'cat /srv/x/*.pe?'", "ssh pve 'cat /srv/x/sec*'"):
        verifier(f"un secret distant : une carte à lui — {c!r}", lu(c) == "secret", lu(c))
    for c in ("ssh pve 'cat /var/log/*.log'", "ssh pve 'tail -n 5 /var/log/*'", "ssh pve 'grep -rn mot /var/log'", "ssh pve 'grep -rn . /srv/x'",
              "ssh pve 'ls /etc/*'", "ssh pve 'ls -la /root'", "ssh pve 'cat /etc/*.conf'", "ssh pve 'cat /srv/app/*.yml'", "ssh pve 'cd /srv/x; grep -rn mot .'",
              "ssh pve 'cd /srv/x && cat ./*.yml'", "ssh pve 'grep -rn mot srv'", "ssh pve 'cd /etc; ls; cat hosts'", "ssh pve 'cd /etc; ps aux | grep shadow'",
              "ssh pve 'cd /root; systemctl status nginx; uptime | tail -n 3'", "ssh pve 'cd /etc/ssh; cd /srv; cat x'", "ssh pve 'cat /etc/network/*'", "ssh pve 'cat /et*'", "ssh pve getent passwd", "ssh pve 'getent hosts shadow'",
              "ssh pve 'bash -c \"cd /root\"; cat notes'", "ssh pve '(cd /etc/ssh); cat x'", "ssh pve '(cd /etc/ssh; ls) | tail; (cat x)'",
              "ssh pve 'cd /etc/ssh; cd /srv; cd -; cd -; cat x'", "ssh pve 'cat /var/log/syslog.*'", "ssh pve 'cat /srv/x/*.y*'", "ssh pve 'cat /srv/x.*/a.txt'",
              "ssh pve 'ls; ); cat x'", "ssh pve 'grep -r -e . /srv/x'", "ssh pve 'grep -r -e x -e . /srv/x'",
              "ssh pve 'grep -r --include=*.log mot /var/log'"):
        verifier(f"un joker, une recherche ou un `cd` sans secret : une lecture — {c!r}", lu(c) == PVE, lu(c))
    verifier("écrire ici ce qu'on lit là-bas se juge ici", lu("ssh pve cat /x > /etc/x") == "hors_zone", lu("ssh pve cat /x > /etc/x"))
    verifier("une autre action importante l'emporte", lu("ssh pve ls; git push -f") == "push_force", lu("ssh pve ls; git push -f"))
    verifier("`juger` rend encore une action", (ai.juger("ssh pve ls") or [""])[0] == "autre_machine", ai.juger("ssh pve ls"))
    # Des textes tous différents : un même `ssh` répété n'est jugé qu'une fois. Et sous
    # `LONGUEUR`, au-delà de quoi rien ne se lit.
    LONGUES = [("ssh pve '" + "ls;" * 60000 + "'", PVE), (";".join(f"ssh pve ls /{i}" for i in range(9000)), PVE),
               ("ssh pve '" + "".join(f"cat /x{i}/a*;" for i in range(5000)) + "'", PVE),
               ("ssh pve '" + "cd a;" * 39000 + "cat b'", PVE), ("ssh pve 'cat /" + "a*" * 2000 + "x'", PVE),
               ("ssh pve '" + "(ls;" * 40000 + "'", PVE), ("ssh pve '" + "(" * 150000 + "ls'", PVE),
               ("ssh pve '" + "(cd a);" * 25000 + "cat b'", PVE)]
    delai = 45 if os.environ.get("OBSIA_UI_TRACEUR") else 3
    for longue, attendu in LONGUES:
        debut = time.process_time()  # l'horloge compterait la part des suites voisines
        rendu = lu(longue)
        duree = time.process_time() - debut
        verifier(f"longue ({longue[:24]!r}…) : lue pour de bon, en moins de {delai} s",
                 len(longue) < ai.LONGUEUR and rendu == attendu and duree < delai, (rendu, duree))

    # --- 2. la même machine sous deux noms ------------------------------------------
    for c, attendu in (("ssh hyperviseur ls", PVE), ("ssh 10.0.0.5 ls", PVE), ("ssh root@10.0.0.5 ls", PVE), ("ssh PVE. ls", ["pve"]),
                       # Comme `ssh -G` : un alias tient à sa casse, et le premier port gagne.
                       ("ssh PVE ls", ["pve"]), ("ssh -p 22 -p 2222 pve ls", PVE), ("ssh -p 2222 -p 22 pve ls", ["10.0.0.5:2222"]),
                       ("ssh nas ls", ["nas.maison:2222"]), ("ssh -p 2222 nas.maison ls", ["nas.maison:2222"]), ("ssh nas.maison ls", ["nas.maison"]),
                       ("ssh -p22 pve ls", PVE), ("ssh ct-web ls", ["ct-web.maison"]), ("ssh inconnue ls", ["inconnue"]),
                       ("ssh pve ls; ssh nas ls; ssh hyperviseur df", ["10.0.0.5", "nas.maison:2222"])):
        verifier(f"machine de {c!r}", lu(c) == attendu, lu(c))
    ld.CONFIG_SSH = os.path.join(base, "absente")
    verifier("sans configuration ssh : le nom tel quel", lu("ssh pve ls") == ["pve"], lu("ssh pve ls"))
    ld.CONFIG_SSH = os.path.join(base, "config")

    # --- 3. la porte ----------------------------------------------------------------
    coffre = os.path.join(base, "coffre")
    os.makedirs(os.path.join(coffre, "OBSIA/IA/agents"))
    for nom, ro in (("administrateur", "false"), ("contradicteur", "true")):
        with open(os.path.join(coffre, f"OBSIA/IA/agents/{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nschema: 1\nkind: agent\nname: {nom}\ndescription: x\nread_only: {ro}\n---\nx\n")
    config = SimpleNamespace(chemin_coffre=coffre, dossier_worktrees=os.path.join(base, "worktrees"),
                             dossier_donnees=os.path.join(base, "donnees"),
                             openai_base_url="https://exemple.org/v1", delai_permission=0)
    magasin = MagasinDeSessions(config.dossier_donnees)
    poses, reponse = [], [True]

    def repondre(session, tour, permission, statut, delai=None):
        poses.append((statut, permission))
        return {"acceptee_auto": True, "hors_zone": False}.get(statut, reponse[0])
    magasin.demander_permission = repondre
    porte = SimpleNamespace(deps=SimpleNamespace(config=config, journal_demandes=None, magasin=magasin))
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    porte._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(porte)

    def ouvrir(niveau="autonome", agent="administrateur"):
        return magasin.creer(agent, "acp", "claude", niveau=niveau)

    def lancer(session, commande, **plus):
        """Vrai si une carte s'est posée."""
        module_sessions.SessionsMixin._demander_permission(
            porte, session, SimpleNamespace(agent=session.agent, instruction="x"),
            {"toolCall": {"kind": "execute", "title": "Lancer", "rawInput": {"command": commande}},
             "options": [{"optionId": "o", "kind": "allow_once"}], **plus})
        return poses[-1][0] == "en_attente"

    s = ouvrir()
    cartes = [lancer(s, c) for c in LECTURES[:10]]
    verifier("dix lectures : une carte, la première", cartes == [True] + [False] * 9, cartes)
    premiere = next(p for statut, p in poses if statut == "en_attente")
    verifier("elle nomme la machine et ce que l'accord ouvre",
             "pve" in premiere["motif"] and "consult" in premiere["motif"].lower() and "conversation" in premiere["motif"], premiere["motif"])
    verifier("deux modifications : deux cartes de plus", [lancer(s, "ssh pve reboot"), lancer(s, "ssh pve reboot")] == [True, True])
    verifier("lecture suivie d'une modification : une carte", lancer(s, "ssh pve 'uptime; reboot'"))
    verifier("commande non reconnue : une carte", lancer(s, "ssh pve outil-inconnu"))
    verifier("la même machine sous un autre nom : sans carte", not lancer(s, "ssh root@10.0.0.5 uptime"))
    verifier("une autre machine : une carte", lancer(s, "ssh nas uptime") and not lancer(s, "ssh nas uptime"))
    verifier("une autre conversation : une carte", lancer(ouvrir(), "ssh pve uptime"))
    verifier("pour un modèle direct « accès distant » aussi", lancer(ouvrir(), "ssh pve uptime", harnais=True))

    # Deux demandes parties ensemble : deux cartes, un seul accord gardé, et rien de perdu.
    s, porte_fermee = ouvrir(), threading.Barrier(2, timeout=20)
    simple = magasin.demander_permission

    def ensemble(*a, **k):
        porte_fermee.wait()
        return simple(*a, **k)
    magasin.demander_permission = ensemble
    fils = [threading.Thread(target=lancer, args=(s, c)) for c in ("ssh pve uptime", "ssh pve ls; ssh nas ls")]
    for fil in fils:
        fil.start()
    for fil in fils:
        fil.join()
    magasin.demander_permission = simple
    verifier("deux demandes ensemble : les deux accords, sans doublon", sorted(s.machines_consultees) == ["10.0.0.5", "nas.maison:2222"],
             s.machines_consultees)

    s = ouvrir()
    for non in (False, None):
        reponse[0] = non
        verifier(f"refusée ({non}) : redemandée", lancer(s, "ssh pve uptime") and lancer(s, "ssh pve uptime"))
    reponse[0] = True
    verifier("… puis acceptée : ouverte", lancer(s, "ssh pve uptime") and not lancer(s, "ssh pve uptime"))

    s = ouvrir()
    lancer(s, "ssh pve reboot")
    verifier("accepter une modification n'ouvre pas les lectures", lancer(s, "ssh pve uptime"))
    s = ouvrir()
    lancer(s, "ssh pve uptime; git push -f")
    verifier("accepter une autre action importante non plus", lancer(s, "ssh pve uptime"))
    s = ouvrir()
    verifier("deux machines d'un coup : une carte qui les nomme", lancer(s, "ssh pve ls; ssh nas ls")
             and all(m in poses[-1][1]["motif"] for m in ("pve", "nas")), poses[-1])
    verifier("… et les deux s'ouvrent", not lancer(s, "ssh pve ls") and not lancer(s, "ssh nas ls"))
    s = ouvrir()
    lancer(s, "ssh pve ls")
    verifier("une ouverte, l'autre non : une carte", lancer(s, "ssh pve ls; ssh nas ls"))

    s = ouvrir("confiance")
    lancer(s, "ssh pve uptime")
    verifier("en Confiance : chaque commande se demande, et n'ouvre rien",
             lancer(s, "ssh pve uptime") and s.machines_consultees == [], s.machines_consultees)
    s = ouvrir(agent="contradicteur")
    verifier("un agent en lecture seule : chaque commande se demande, et n'ouvre rien",
             lancer(s, "ssh pve uptime") and lancer(s, "ssh pve uptime") and s.machines_consultees == [], s.machines_consultees)

    # --- 4. le redémarrage ----------------------------------------------------------
    s = ouvrir()
    lancer(s, "ssh pve uptime")
    relue = MagasinDeSessions(config.dossier_donnees).obtenir(s.id)
    verifier("après un redémarrage, l'accord tient", relue.machines_consultees == PVE and not lancer(relue, "ssh pve uptime"),
             relue.machines_consultees)
    for abime in ("pve", None, 3, {"pve": 1}, [1, None]):
        d = json.loads(json.dumps(s.vers_dict()))
        d["machines_consultees"] = abime
        verifier(f"accord illisible ({abime!r}) : aucun", Session.depuis_dict(d).machines_consultees == [])
    d.pop("machines_consultees")
    verifier("conversation d'avant la tranche : aucun", Session.depuis_dict(d).machines_consultees == [])
finally:
    shutil.rmtree(base)

print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
