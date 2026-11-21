#!/usr/bin/env bash
# This workspace was created before this machine had access to the group repo,
# so its branch has no common history with it yet. Run this ONCE after you can
# authenticate to GitHub (gh auth login, or an SSH key):
#
#   scripts/connect-remote.sh            replay the branch onto the group's default branch
#   scripts/connect-remote.sh --push     ...and push it (creates the remote branch)
#
# Nothing is pushed unless you pass --push.
set -euo pipefail
cd "$(dirname "$0")/.."
BRANCH="$(git rev-parse --abbrev-ref HEAD)"

git fetch origin || {
  echo "Cannot reach origin ($(git remote get-url origin))."
  echo "Authenticate first: 'gh auth login', or add an SSH key and run:"
  echo "  git remote set-url origin git@github.com:Rybread100/Project-Traceroute.git"
  exit 1
}
DEFAULT="$(git remote show origin | sed -n 's/.*HEAD branch: //p')"
if [ -z "$DEFAULT" ] || [ "$DEFAULT" = "(unknown)" ]; then
  echo "origin has no commits yet; the branch can be pushed as is."
elif git merge-base --is-ancestor "origin/$DEFAULT" HEAD 2>/dev/null; then
  echo "Already based on origin/$DEFAULT."
else
  echo "Replaying $BRANCH onto origin/$DEFAULT ..."
  # If the group repo already has e.g. a README.md, git stops here with a
  # normal conflict: fix the file, 'git add' it, then 'git rebase --continue'.
  git rebase --root --onto "origin/$DEFAULT"
fi
if [ "${1:-}" = "--push" ]; then
  git push -u origin "$BRANCH"
else
  echo "Done. Review with 'git log --oneline', then: git push -u origin $BRANCH"
fi
