"""Ce qui se répète sans accord à chaque fois ne fait que lire (RG5, US-141).

Usage : python3 tests/test_verification_sans_effet.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import verification  # noqa: E402

ECHECS = []


def verifier(nom, condition):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}")
    if not condition:
        ECHECS.append(nom)


LISENT = """test -f /srv/x/fini
grep -q 'Tout est vert' /tmp/journal && test -s /tmp/journal
! pgrep -x rsync
timeout 30 curl -fsS -o /dev/null https://exemple.fr/sante
curl -sSf --max-time 10 -H 'Accept: application/json' "https://exemple.fr/api?x=1" | jq -e '.pret'
curl -sI http://127.0.0.1:8081/
systemctl --user is-active obsia-ui.service
docker inspect -f '{{.State.Health.Status}}' web | grep -qx healthy
gh pr view 423 -R moi/depot --json state -q .state | grep -qx MERGED
gh pr checks 423 --repo=moi/depot --required
gh run view 12 --exit-status
gh api repos/moi/depot/commits/abc/status --jq .state | grep -qx success
git -C /srv/depot ls-remote --exit-code origin refs/heads/essai
git -C /srv/depot log --oneline -1 | grep -q abc
git merge-base --is-ancestor abc origin/main
ssh -o ConnectTimeout=5 pve 'systemctl is-active nginx'
cat /tmp/x 2>/dev/null | grep -q pret
bash -c 'test -f /tmp/fini'""".split("\n")
AGISSENT = r"""touch /tmp/x
rm -f /tmp/x
echo a > /tmp/x
echo a >> /tmp/x
cat /tmp/x > /tmp/y
grep -q a f > g
cat `rm x`
python3 essai.py
make test
./verifie.sh
cat /tmp/x | xargs rm
cat /tmp/x | tee /tmp/y
test -f x && rm x
! rm x
timeout 5 rm x
timeout -k 5 rm x
env rm x
test "$(rm x)" = a
cat <(rm x)
cat $X
PATH=/tmp cat x
sort -o x x
find . -delete
sed -i s/a/b/ x
awk 'BEGIN{system("id")}'
systemctl restart x
docker rm web
curl -X POST https://exemple.fr
curl -XDELETE https://exemple.fr
curl -d a=1 https://exemple.fr
curl -T x https://exemple.fr
curl -F a=@x https://exemple.fr
curl --json '{}' https://exemple.fr
curl -o x https://exemple.fr
curl -O https://exemple.fr/x
curl -fsSo x https://exemple.fr
curl -K x https://exemple.fr
curl -w '%output{x}a' https://exemple.fr
curl -w @x https://exemple.fr
curl -H @x https://exemple.fr
curl -c x https://exemple.fr
curl --dump-header x https://exemple.fr
curl file:///etc/passwd
curl smtp://exemple.fr
curl
gh pr merge 423
gh pr view 423 --web
gh pr view 423 -w
gh pr view 423 -cw
gh pr comment 423 -b a
gh run rerun 12
gh run cancel 12
gh api repos/moi/depot -X DELETE
gh api repos/moi/depot -f a=1
gh api --method=PATCH repos/moi/depot
gh api graphql -f query=x
gh auth token
gh
git fetch
git status
git diff --quiet
git describe --dirty
git push
git commit -m a
git branch x
git diff --output=x
git diff --outp=x
git log --ext-diff
git ls-remote --upload-pack=/tmp/x origin
git ls-remote --upload=/tmp/x origin
git ls-remote ext::/tmp/x
git -c core.pager=x log
git -c alias.log=x log
git
ssh pve 'rm x'
ssh pve
ssh -o ProxyCommand=x pve ls
sudo cat x
for i in 1 2; do rm x; done
eval 'rm x'
timeout
!""".split("\n")
for commande in LISENT:
    verifier(f"lit : {commande}", verification.sans_effet(commande))
for commande in [*AGISSENT, "", "   ", "cat x\nrm x", "bash -s <<'E'\nrm x\nE", "x" * 300_000]:
    verifier(f"refusée : {commande[:70]!r}", not verification.sans_effet(commande))

print(f"\n{len(ECHECS)} échec(s) : {ECHECS}" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
