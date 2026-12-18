#!/usr/bin/env bash
# Push factory-harness main to GitHub after checking the outgoing commits for secrets.
#   tools/safe-push.sh            check, rebase on origin/main if it moved, push main
# Refuses when an outgoing commit adds a token (fpc_/fpr_), a private key, a known API-key shape,
# tokens.json, a ledger (*.jsonl) or anything under .factory-data/ or .factory-work/.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
branch=${1:-main}
git fetch -q origin "$branch"
check() {
  local range="origin/$branch..$branch"
  local files; files=$(git diff --name-only "$range")
  if echo "$files" | grep -Eq '(^|/)(\.factory-data|\.factory-work)/|(^|/)tokens\.json$|\.jsonl$|\.pem$|\.key$'; then
    echo "REFUSED: outgoing commits include data, ledger, token or key files:"; echo "$files" | grep -E '(\.factory-data|\.factory-work)/|tokens\.json|\.jsonl$|\.pem$|\.key$'; exit 1
  fi
  if git diff "$range" | grep -E '^\+' | grep -Eq 'fp[cr]_[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[bp]-[A-Za-z0-9-]{10,}'; then
    echo "REFUSED: an outgoing line looks like a secret:"; git diff "$range" | grep -E '^\+' | grep -En 'fp[cr]_[A-Za-z0-9_-]{20,}|PRIVATE KEY|sk-[A-Za-z0-9]{20,}|ghp_|github_pat_|AKIA|xox[bp]-' | cut -c1-120; exit 1
  fi
  echo "secret check: $(git rev-list --count "$range") commit(s), $(echo "$files" | grep -c . || true) file(s), clean"
}
if ! git merge-base --is-ancestor "origin/$branch" "$branch"; then
  echo "origin/$branch moved; rebasing"
  git pull -q --rebase --autostash origin "$branch"
fi
check
for i in 1 2 3 4; do
  git push -q origin "$branch" && { echo "pushed $branch -> origin ($(git rev-parse --short "$branch"))"; exit 0; }
  sleep $((2 ** i)); git pull -q --rebase --autostash origin "$branch" || true; check
done
echo "push failed"; exit 1
