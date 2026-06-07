#!/usr/bin/env bash
# Sync the Obsidian memory store with its git remote.
#
# Usage:
#   memory-sync.sh pull   <repo-dir>             # pull latest before a session
#   memory-sync.sh save   <repo-dir> [message]   # commit + push after a session
#
# Useful in web/headless Claude sessions (Pattern A in SETUP-web.md) so memory
# notes round-trip through git to your local Obsidian (Obsidian Git plugin).
set -euo pipefail

cmd="${1:-}"
dir="${2:-}"
msg="${3:-chore(memory): update project notes}"

if [[ -z "$cmd" || -z "$dir" ]]; then
  echo "usage: memory-sync.sh {pull|save} <repo-dir> [commit-message]" >&2
  exit 2
fi

cd "$dir"

case "$cmd" in
  pull)
    git fetch origin
    git pull --rebase --autostash origin "$(git rev-parse --abbrev-ref HEAD)"
    ;;
  save)
    if git diff --quiet && git diff --cached --quiet; then
      echo "memory-sync: nothing to commit"
      exit 0
    fi
    git add -A
    git commit -m "$msg"
    git push -u origin "$(git rev-parse --abbrev-ref HEAD)"
    ;;
  *)
    echo "memory-sync: unknown command '$cmd'" >&2
    exit 2
    ;;
esac
