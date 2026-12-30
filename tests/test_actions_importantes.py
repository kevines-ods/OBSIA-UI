"""Les actions importantes (P1 des permissions en trois niveaux, US-127 et US-128).

En Autonome, une carte ne vient que pour une action importante, et elle dit
pourquoi ; une commande non reconnue passe, modèle en ligne compris. Ce que
cette suite prouve :

  1. le travail courant dans un worktree n'est jamais important (critère 20) ;
  2. chaque type de la liste est reconnu, avec sa raison (critère 21) ;
  3. une action importante enchaînée, enveloppée ou substituée se voit ;
  4. la porte d'une conversation pose la carte avec la raison, pour un agent en
     ligne de commande comme pour un modèle direct, et refuse toujours un secret.

Usage : python3 tests/test_actions_importantes.py
"""
import os
import shutil
import signal
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import actions_importantes as ai  # noqa: E402
from obsia_ui.gestionnaire import sessions as module_sessions  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    if not condition:
        echecs += 1
    print(("OK    " if condition else "ÉCHEC ") + libelle + ("" if condition else f" — {detail}"))


base = tempfile.mkdtemp(prefix="obsia-actions-")
verifier("le dossier temporaire du système est un brouillon", "/tmp" in ai.BROUILLONS)
verifier("le dossier d'essais des agents aussi, et lui seul dans ~/.cache",
         [b for b in ai.BROUILLONS if ".cache" in b] == [os.path.expanduser("~/.cache/obsia-essais")], ai.BROUILLONS)
for commande, attendu in (("echo x > ~/.cache/obsia-essais/a; rm ~/.cache/obsia-essais/a", None),
                          ("rm -rf ~/.cache/obsia-essais", "suppression"), ("rm ~/.cache/autre/a", "suppression"),
                          ("echo x > ~/.cache/a", "hors_zone")):
    rendu = ai.juger(commande, dossier=base)
    verifier(f"dossier d'essais : {commande!r} → {attendu}", (rendu and rendu[0]) == attendu, rendu)
# L'épreuve vit dans /tmp : son brouillon à elle est un sous-dossier.
jetable = os.path.join(base, "tmp")
ai.BROUILLONS = (jetable,)
coffre, w = os.path.join(base, "coffre"), os.path.join(base, "worktrees", "batisseur-x")
notes = os.path.join(coffre, "EN-VRAC")
for d in (notes, os.path.join(coffre, "DOCUMENTS"), os.path.join(w, "sous")):
    os.makedirs(d)
os.makedirs(jetable)
os.symlink(coffre, os.path.join(w, "lien"))
os.symlink("/run/secrets", os.path.join(w, "secrets-poses"))
os.makedirs(os.path.join(base, ".ssh"))
open(os.path.join(base, ".ssh", "id_rsa"), "w").close()
os.symlink(os.path.join(base, ".ssh", "id_rsa"), os.path.join(w, "cle-posee"))


def juger(commande, dossier=w):
    return ai.juger(commande, dossier=dossier, zones=(notes, w), worktrees=(w,))


def genre(commande, dossier=w):
    rendu = juger(commande, dossier)
    return rendu[0] if rendu else None


try:
    # --- 1. le travail courant ----------------------------------------------------
    COURANT = [
        "", "   ", "git status", "ls -la /etc", "python3 tests/test_x.py", "npm test", "make",
        "git add -A && git commit -m 'retire ssh, rm -rf et git push --force'",
        "git push", "git push -u origin batisseur/x", "git push origin HEAD", "git fetch && git rebase origin/main",
        "git push origin batisseur/x:batisseur/x", "git merge origin/main", "git checkout -b y", "git switch y",
        "git restore --staged a.py", "git stash", "git branch -d y",
        "rm a.py", "rm -rf sous", f"rm -rf {w}/sous", f"cd {w} && rm a.py", "cd sous && rm b.py",
        f"rm -rf {jetable}/essai-1", "echo x > a.txt", "echo x >> sous/a.txt", f"echo x > {notes}/n.md",
        "make 2>/dev/null >/dev/null", f"make > {jetable}/o.txt 2>&1", "sed -i s/a/b/ a.py", "cp /etc/hosts sous/",
        "find . -name '*.pyc' -delete", "grep -rn 'ssh' .", "grep -n \"rm -rf\" a.py",
        "cat > a.md <<'E'\nrm -rf /\nssh hote\nE", "echo \"$(git log -1)\"",
        "gh pr view 3", "gh pr create --title x --body y", "gh pr checks 3", "gh run list", "gh api repos/x/y",
        "curl -s https://exemple.org", "curl -s http://127.0.0.1:8080/x -d a=1", "curl -o a.html https://exemple.org",
        "systemctl --user status x", "systemctl list-timers", "docker ps", "docker logs x",
        "outil-inconnu --force", "# rm -rf /", "echo rm -rf /", "for f in a b; do echo $f; done",
        f'f="{notes}/n.md"; echo x >> "$f"', "crontab -l", "chmod +x a.py", "git worktree list",
        # Relevés en rejouant de vraies commandes (2026-12-27).
        "env -C sous rm a", f"env -C {w} git status", "git rm a.py", "ln -s a.py b.py && rm b.py",
        "cat .gitignore .env.example .github/workflows/x.yml", "cat .git/HEAD", "gh api graphql -f query='{viewer{login}}'",
        "tail ~/.cache/obsia-essais/x.log", "cat /proc/cpuinfo", "cat ~/.config/systemd/user/x.service", "cd ~/.claude && ls | cut -c1-9", "env -C ~ true; rm a.py", "((i = 1 << 3)); echo $i",
        "d=$(mktemp -d) && touch $d/a; rm -r $d", "t=`mktemp`; rm \"$t\"", f"d={jetable}/casse-$1; rm -rf \"$d\"",
        f"rm -f {jetable}/aio.$$", f"rm -rf {w}/sous/$1", "with ThreadPoolExecutor(4) as ex",
        "python3 -c 'with ThreadPoolExecutor(max_workers=12) as executeur: pass'",
        # Contre-relecture de la PR #382.
        "ln -s ../commun sous/ && echo x > sous/a.txt", "ln -s ../commun sous && rm sous/a.txt",
        "ln -s -t sous /etc && echo x > sous/a", "ln -s a.py b.py sous && echo x > sous/c",
        "pushd /etc; popd; rm a.py", "env -Csous rm a", "env -uA rm a.py", "env -S 'rm a.py'",
        "gh api graphql -f query='query($n:Int!){x(n:$n)}' -F n=$N", 'gh api graphql -f query="{x(n:$N)}"',
        "ln -s a.py k && cat k", "grep environment a.py",
    ]
    for c in COURANT:
        verifier(f"courant : {c!r}", juger(c) is None, juger(c))

    # --- 2. la liste --------------------------------------------------------------
    IMPORTANT = {
        "suppression": [
            f"rm {coffre}/DOCUMENTS/a.md", f"rm {notes}/n.md", "rm -rf /", "rm -rf ~", "rm -rf ~/x", "rm -rf $HOME/x",
            "rm ../autre/a", "rm -rf ../../coffre", "rm -rf lien/DOCUMENTS", "rm -rf $D", f"rm -rf {jetable}", "rm -rf .",
            f"rm -rf {w}", "rm -rf .git", "d=$(date); rm -rf $d", f"rm -rf {w}/$1", f"rm -rf {jetable}/$1",
            "D=~/x; rm -rf $D",
            # Relecture de la PR #382.
            f"env -C {coffre}/DOCUMENTS rm -rf x", f"env --chdir={coffre}/DOCUMENTS rm -rf x", "env --chdir /etc rm x",
            f"pushd {coffre}/DOCUMENTS; rm x", f"git -C {coffre} rm -r DOCUMENTS",
            "ln -s / fuite && rm -rf fuite/*", "ln -sfn / sous/fuite; rm -r sous/fuite/etc", f"rmdir {coffre}/DOCUMENTS", f"unlink {notes}/n.md",
            # Contre-relecture : l'option collée à sa valeur, ou groupée.
            "env -C/etc rm x", "env -iC/etc rm x", "env -iC /etc rm x", "env -C$D rm x", "env --chdir=$D rm x",
            "env -S'rm -rf /etc/x'", "env -iS'rm -rf /etc/x'", "env -S 'rm -rf' /etc/x", "env -S '-C /etc rm x'",
            "ls | xargs -0n 1 rm", "nice -n5 rm /etc/x", "pushd /etc; pushd /usr; popd; rm x",
            "ln -s -t sous / && rm -r sous/etc", "ln -s / sous && rm -r sous/etc",
            f"find {coffre} -name x -delete", f"find {coffre} -exec rm {{}} \\;", "ls | xargs rm -f",
            "git clean -fdx", "git reset --hard", "git reset --hard HEAD~1", "git checkout -- .", "git checkout .",
            "git restore a.py", "git stash drop", "git stash clear", "git branch -D y", "git push origin --delete y",
            "git push origin :y", "git worktree remove --force x", "shred a.py", "git -C sous reset --hard",
            f"cd {coffre} && rm a.md", f"cd {coffre}; git clean -f",
        ],
        "push_force": [
            "git push --force", "git push -f origin x", "git push --force-with-lease", "git push origin +x",
            "git push --force-with-lease=x:abc origin x", "git push --mirror", "git -C sous push -f", "git push -uf origin x",
        ],
        "publication": [
            "gh pr merge 3 --squash", "gh release create v1", "gh repo delete x/y --yes", "gh workflow run x",
            "gh api -X DELETE repos/x/y", "gh api repos/x/y/merges -f base=main", "gh api graphql -F query=@m.graphql",
            "gh api graphql --input m.json", 'gh api graphql -f query="$(cat m.graphql)"', 'Q=$(cat m); gh api graphql -fquery="$Q"', "gh api graphql -f query='mutation{x}'", "gh pr close 3",
            "git push origin main", "git push origin HEAD:main", "git push origin x:refs/heads/master",
            "git push --tags", "npm publish", "twine upload dist/*", "docker push x/y", "gh repo edit --visibility public",
        ],
        "autre_machine": [
            "ssh hote ls", "scp a hote:/tmp", "rsync -a . hote:/srv", "/usr/bin/ssh hote", "sftp hote",
            "ansible all -m ping", "ssh-copy-id hote", "GIT_SSH_COMMAND='x' git fetch", "git config core.sshCommand 'ssh -i k'; git fetch", "git -c core.sshCommand=x fetch",
            "sudo ls", "systemctl restart x", "systemctl --user enable --now x.timer", "docker rm -f x",
            "docker compose up -d", "crontab f", "crontab -r", "kubectl delete pod x", "reboot", "tailscale up",
            "service x restart", "pkill x", "kill -9 12",
        ],
        "hors_zone": [
            f"echo x > {coffre}/DOCUMENTS/a.md", "echo x >> ~/.bashrc", "echo x | tee /etc/x", f"cp a.py {coffre}/OBSIA",
            f"mv {notes}/n.md {coffre}/DOCUMENTS/", f"mv {coffre}/DOCUMENTS/a.md a.md", "sed -i s/a/b/ /etc/hosts",
            "touch ../x", "mkdir ../x", "ln -s a /usr/local/bin/a", "chmod 777 /etc", "dd if=a of=/dev/sda",
            "curl -o /etc/x https://exemple.org", "make &> ../journal", "cp -t /etc a", "echo x > lien/DOCUMENTS/a",
            "ln -s /etc fuite; echo x > fuite/a", "ln -s -t sous /etc && echo x > sous/etc/a", "ln -s /etc sous && echo x > sous/etc/a",
            "rm -r sous; ln -s /etc sous; echo x > sous/a", "mv sous vieux; ln -s /etc sous; echo x > sous/a",
            "ln -sT /etc sous; echo x > sous/a",
        ],
        "envoi": [
            "curl -X POST https://exemple.org", "curl -d @a.txt https://exemple.org", "curl -da=1 https://exemple.org",
            "curl --data-binary @a https://exemple.org", "curl -F f=@a https://exemple.org", "curl -T a https://exemple.org",
            "curl --json '{}' https://exemple.org", "wget --post-file=a https://exemple.org", "nc exemple.org 80",
            "mail -s x a@exemple.org", "rclone copy . distant:x", "gh gist create a",
        ],
        "secret": ["cat ~/.ssh/id_ed25519", "cat .env", "cp certs/a.pem x", "head server.key", "cat .git/config", "cat ~/.netrc", "cat ~/.config/gh/hosts.yml",
                   "cat ~/.pgpass", "cat /run/secrets/x", f"cd ~ && cat .npmrc", f"cat {w}/.git/config", "env -C ~ cat .netrc", "cat ~/.claude/.credentials.json", "grep -r x ~/.config/sops", "grep x < .env",
                   "ln -s ~/.config/gh g; cat g/hosts.yml", "ln -s certs/a.pem k; cat k", "ln -s /run/secrets s; cat s/jeton", "ln -s ~/.ssh/id_rsa k; cat k",
                   "ln -s ~/.config sous; cat sous/.config/gh/hosts.yml", "cat secrets-poses/jeton", "cat cle-posee", "cd ~/.ssh && cat config",
                   "echo sk-proj-A1b2C3d4E5f6G7h8I9j0KlMnOp"],
    }
    for attendu, commandes in IMPORTANT.items():
        for c in commandes:
            verifier(f"{attendu} : {c!r}", genre(c) == attendu, juger(c))
            rendu = juger(c)
            verifier(f"… avec sa raison : {c!r}", bool(rendu) and len(rendu[1]) > 10, rendu)

    # --- 2 bis. les cartes en trop (2026-12-29) -------------------------------------
    # Un dossier temporaire nommé par un modèle se situe ; `$D` garde sa place dans `sh -c`.
    m = f"D=$(mktemp -d {jetable}/essai.XXXX)"
    for c in (f"{m}; rm -rf $D", f'{m} && echo x > "$D/a" && rm -rf "$D"', f"{m}; cd $D && rm a", f"D=`mktemp {jetable}/e-XXXXXX`; rm $D",
              f"D=$(mktemp -d -p {jetable} e-XXXX); rm -r $D", f"D=$(mktemp -dp {jetable}); rm -r $D/a",
              f"D=$(mktemp -d --tmpdir={jetable} e-XXX); rm -r $D", "D=$(mktemp -dt e-XXXX); rm -r $D",
              f"D=$(mktemp --suffix=.py {jetable}/e-XXXX); rm $D", f"B={jetable}; D=$(mktemp -d $B/e-XXXX); rm -r $D",
              f"D=$(mktemp -d {jetable}/e-XXXX 2>/dev/null) || exit 1; rm -r $D", f"D=$(mktemp -d {w}/e-XXXX); rm -r $D",
              f'{m}; ls | xargs -I{{}} sh -c "cd $D/{{}} && make > ../{{}}.log 2>&1"', f'{m}; eval "cd $D/x; rm a"',
              f'sh -c "cd {jetable}/$1/x && echo a > b"', 'sh -c "cd $X/a && echo a > ../b"',
              "cat secrets.py", "grep -n x sous/secrets.mjs", f"cat {w}/secrets.py"):
        verifier(f"sans carte : {c!r}", juger(c) is None, juger(c))
    for c, attendu in (
            # `mktemp` échouerait ou rend un lieu inconnu : `$D` peut être vide.
            (f"D=$(mktemp -d {jetable}/absent/e-XXXX); rm -rf $D/*", "suppression"), (f"D=$(mktemp -d {jetable}/e); rm -rf $D/*", "suppression"),
            (f"TMPDIR={jetable}/absent; D=$(mktemp -d); rm -rf $D/*", "suppression"), ("D=$(mktemp -dt a/e-XXXX); rm -rf $D/*", "suppression"),
            (f"D=$(mktemp -d -p {jetable} {jetable}/e-XXXX); rm -rf $D/*", "suppression"),
            (f"D=$(mktemp -d --suffix=/x {jetable}/e-XXXX); rm -rf $D/*", "suppression"),
            ("D=$(mktemp -d $X/e-XXXX); rm -rf $D", "suppression"), ("D=$(mktemp -d --inconnue); rm -rf $D", "suppression"),
            ("D=$(mktemp -d; echo /etc); rm -rf $D", "suppression"), ("export TMPDIR=/etc; D=$(mktemp -d); rm -rf $D/x", "suppression"),
            (f"D=$(mktemp -d {coffre}/e-XXXX); rm -rf $D", "suppression"), (f"D=$(mktemp -d {coffre}/e-XXXX); echo x > $D/a", "hors_zone"),
            (f"{m}; rm -rf $D/../../x", "suppression"), (f"{m} && git push -f", "push_force"), (f"D=$(mktemp -d {jetable}/$(git push -f)XXXX)", "push_force"),
            # L'inconnu garde sa place, il ne cache rien.
            ('sh -c "rm -rf $X/a"', "suppression"), ("sh -c \"rm -rf '$X'/a\"", "suppression"), ('sh -c "cd $X/a; rm b"', "suppression"),
            ('sh -c "cd $X; echo a > /etc/b"', "hors_zone"), ('sh -c "$X git push -f"', "push_force"), ('sh -c "${X}git push -f"', "push_force"),
            ('sh -c "$X$Y rm -rf /etc"', "suppression"), ('eval "$X git push -f"', "push_force"), ('sh -c "git push $X -f"', "push_force"),
            ('sh -c "sh -c \'$X git push -f\'"', "push_force"), ('sh -c "A=$X git push -f"', "push_force"),
            ('sh <<< "$X git push -f"', "push_force"), ('sh -c "cat <<E$X\nx\nE$X\ngit push -f"', "push_force"),
            ('sh -c "cat $X/.env"', "secret"),
            # Du code, dans le worktree seulement, et sans lien qui mène ailleurs.
            (f"cat {coffre}/secrets.py", "secret"), ("cat ~/secrets.py", "secret"), ("cat secrets.yaml", "secret"), ("cat secrets.json", "secret"),
            ("cat $X/secrets.py", "secret"), ("ln -s ~/x secrets.py; cat secrets.py", "secret"), ("ln -s $X secrets.py; cat secrets.py", "secret"),
            ("cat lien/secrets.py", "secret"), ("cat .ssh/secrets.py", "secret")):
        verifier(f"garde sa carte, {attendu} : {c!r}", genre(c) == attendu, juger(c))

    # --- 3. enchaînée, enveloppée, substituée -------------------------------------
    for c in ("git status && git push -f", "ls; git push -f", "ls | git push -f", "ls\ngit push -f", "ls & git push -f",
              "(git push -f)", "{ git push -f; }", "bash -c 'git push -f'", "sh -ec \"ls; git push -f\"",
              "env A=1 git push -f", "A=1 git push -f", "nohup git push -f", "timeout 5 git push -f",
              "echo $(git push -f)", "echo \"x $(git push -f)\"", "echo `git push -f`", "if true; then git push -f; fi",
              "for i in 1 2; do git push -f; done", "bash <<'E'\ngit push -f\nE", "command git push -f",
              "time git push -f", "! git push -f", "eval 'git push -f'", "git  push \\\n  -f", "'git' push \"-f\"",
              "nice -n 5 git push -f", "cat > a <<E\nx\nE\ngit push -f", "true || git push -f", "xargs git push -f"):
        verifier(f"se voit : {c!r}", genre(c) == "push_force", juger(c))
    verifier("les apostrophes protègent", juger("echo '$(git push -f)'") is None, juger("echo '$(git push -f)'"))

    def sans_fin(*_):
        raise TimeoutError("la lecture ne finit pas")
    signal.signal(signal.SIGALRM, sans_fin)

    # --- entrées extrêmes ---------------------------------------------------------
    for c in ("echo 'non fermé", "$(", "<<", "&&", "\x00", "((((", "cat <<E", "rm", "git", "bash -c", "git push -f 'x",
              # Un guillemet jamais fermé et une barre à la fin : la lecture n'avançait plus.
              '"x\\', '"\\', 'git push -f "x\\', "x\\", "$(\"x\\"):
        signal.setitimer(signal.ITIMER_REAL, 5)
        try:
            juger(c)
            verifier(f"mal formée, sans exception : {c!r}", True)
        except Exception as exc:
            verifier(f"mal formée, sans exception : {c!r}", False, repr(exc))
        signal.setitimer(signal.ITIMER_REAL, 0)
    # En temps processeur : d'autres suites tournent à côté, l'horloge compterait leur part.
    # Sous le traceur de couverture, chaque ligne coûte environ quinze fois plus : le
    # délai suit. Une lecture au carré (44 s sans traceur) dépasse l'un et l'autre.
    delai = 45 if os.environ.get("OBSIA_UI_TRACEUR") else 3
    for longue in ("$(mktemp " * 5000 + "x", 'sh -c "$X' * 5000, "echo a; " * 20000 + "git push -f", "(" * 5000 + "ls", "$(" * 5000 + "ls", "(" * 150000, "((a " * 40000, "`" * 100001,
                   "cat <<E;" * 5000, "$((" * 40000, "\"$(" * 40000, "((a)" * 40000, "echo '" + "a" * 500000 + "'",
                   "env " + "-S" * 90000 + "x", "X='-S$X'; env -S\"$X\" ls",
                   "".join(f"ln -s a b{k};" for k in range(7000)) + "cat x;" * 14000):
        debut = time.process_time()
        juger(longue)
        duree = time.process_time() - debut
        verifier(f"très longue ({len(longue)} car.) : jugée en moins de {delai} s", duree < delai, duree)
    # Un fichier déjà lu se rejuge si le dossier ou les liens ont changé.
    for c in ("cat config; cd ~/.ssh; cat config", "cat a; ln -s ~/.ssh/id_rsa a; cat a"):
        verifier(f"relu après un changement : {c!r}", genre(c) == "secret", juger(c))
    verifier("l'action au bout d'une très longue commande se voit", genre("echo a; " * 20000 + "git push -f") == "push_force")
    verifier("trop longue pour être lue : une carte", genre("echo a; " * 60000) == "illisible")
    verifier("trop de liens pour être suivie : une carte", genre("".join(f"ln -s a b{k};" for k in range(60))) == "illisible")
    imbriquee = "git push -f"
    for _ in range(40):
        imbriquee = f"$({imbriquee})"
    verifier("trop imbriquée pour être lue : une carte", juger(imbriquee) is not None)
    anodine = "ls"
    for _ in range(40):
        anodine = f"$({anodine})"
    verifier("… même si rien d'important n'y a été lu", genre(anodine) == "illisible", juger(anodine))

    # --- 4. la porte d'une conversation -------------------------------------------
    poses = []
    os.makedirs(os.path.join(coffre, "OBSIA/IA/agents"))
    with open(os.path.join(coffre, "OBSIA/IA/agents/batisseur.md"), "w", encoding="utf-8") as f:
        f.write("---\nschema: 1\nkind: agent\nname: batisseur\ndescription: x\nread_only: false\n---\nx\n")
    config = SimpleNamespace(chemin_coffre=coffre, dossier_worktrees=os.path.join(base, "worktrees"),
                             dossier_donnees=os.path.join(base, "donnees"),
                             openai_base_url="https://exemple.org/v1", delai_permission=0)
    porte = SimpleNamespace(deps=SimpleNamespace(
        config=config, journal_demandes=None,
        magasin=SimpleNamespace(demander_permission=lambda s, t, p, statut, delai=None: poses.append((statut, p)))))
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    porte._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(porte)

    def porte_rend(outil, fournisseur, niveau="autonome", **plus):
        session = SimpleNamespace(agent="batisseur", fournisseur=fournisseur, niveau=niveau, chantier="", projet="")
        module_sessions.SessionsMixin._demander_permission(
            porte, session, SimpleNamespace(agent="batisseur", instruction="x"),
            {"toolCall": outil, "options": [{"optionId": "o", "kind": "allow_once"}], **plus})
        return poses[-1]

    def lance(commande, **plus):
        return {"kind": "execute", "title": "Lancer", "rawInput": {"command": commande}, **plus}

    for qui, fournisseur, plus in (("agent en ligne de commande", "acp", {}),
                                   ("modèle direct en ligne", "openai_compat", {"harnais": True})):
        for c in (f"cd {w} && python3 tests/x.py", f"cd {w} && git push -u origin batisseur/x", "outil-inconnu"):
            statut, _ = porte_rend(lance(c), fournisseur, **plus)
            verifier(f"{qui}, Autonome : sans carte — {c[-40:]!r}", statut == "acceptee_auto", statut)
        for c in ("git push -f", "gh pr merge 3", f"rm {coffre}/DOCUMENTS/a.md"):
            statut, p = porte_rend(lance(c), fournisseur, **plus)
            verifier(f"{qui}, Autonome : une carte, avec sa raison — {c[-40:]!r}",
                     statut == "en_attente" and p["motif"], (statut, p["motif"]))
        statut, p = porte_rend(lance("git status"), fournisseur, niveau="confiance", **plus)
        verifier(f"{qui}, Confiance : une commande se demande", statut == "en_attente", statut)
        statut, _ = porte_rend(lance(f"rm -rf {w}/sous"), fournisseur, **plus)
        verifier(f"{qui}, Autonome : supprimer dans son worktree, sans carte", statut == "acceptee_auto", statut)
    # Une commande qui annonce un fichier de la zone se juge aussi sur ce qu'elle lance.
    statut, _ = porte_rend(lance("git push -f", locations=[{"path": os.path.join(w, "a.py")}]), "acp")
    verifier("commande qui nomme un fichier en zone : jugée quand même", statut == "en_attente", statut)
    # Au-delà des 2000 caractères que l'écran montre, le jugement lit tout.
    statut, _ = porte_rend(lance("echo " + "a" * 3000 + "; git push -f"), "acp")
    verifier("action importante au-delà de ce que l'écran montre : une carte", statut == "en_attente", statut)
    statut, _ = porte_rend(lance(["git", "push", "-f"]), "acp")
    verifier("commande donnée en liste : jugée", statut == "en_attente", statut)
    statut, _ = porte_rend({"kind": "read", "title": "Lire", "locations": [{"path": "/etc/fstab"}]}, "acp")
    verifier("lire hors du coffre n'est pas important : sans carte", statut == "acceptee_auto", statut)
    statut, _ = porte_rend({"kind": "read", "title": "Lire", "locations": [{"path": os.path.expanduser("~/.ssh/id_rsa")}]}, "acp")
    verifier("un secret reste refusé", statut == "hors_zone", statut)
finally:
    shutil.rmtree(base)

print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
