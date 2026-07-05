#!/usr/bin/env bash
# Periodically pull new features from the upstream repo (TauricResearch/TradingAgents)
# into this fork's main WITHOUT ever overwriting local work.
#
# Strategy: fetch upstream, then merge upstream/main into main ONLY when it merges
# cleanly. A clean merge is purely additive — it brings in upstream's new commits
# and keeps every local commit. If the merge would conflict, the script aborts the
# merge (leaving main exactly as it was) and logs which files need manual attention,
# so nothing is silently clobbered.
#
# Manual run:   scripts/sync-upstream.sh
# Scheduled:    see the crontab entry installed alongside this script.

set -uo pipefail

REPO_DIR="/Users/yuyings/trade/TradingAgents"
UPSTREAM_REMOTE="upstream"
FORK_REMOTE="myfork"
BRANCH="main"
LOG="${REPO_DIR}/scripts/sync-upstream.log"

# Make git / gh available under cron's minimal PATH.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >>"$LOG"; }

cd "$REPO_DIR" || { echo "cannot cd to $REPO_DIR"; exit 1; }

log "=== sync-upstream start ==="

# 1. Refuse to touch a dirty working tree — never risk local edits.
if [ -n "$(git status --porcelain)" ]; then
  log "SKIP: working tree not clean; commit or stash first."
  exit 0
fi

# 2. Must be on the target branch.
current="$(git rev-parse --abbrev-ref HEAD)"
if [ "$current" != "$BRANCH" ]; then
  log "SKIP: on branch '$current', not '$BRANCH'."
  exit 0
fi

# 3. Fetch upstream.
if ! git fetch "$UPSTREAM_REMOTE" --prune >>"$LOG" 2>&1; then
  log "ERROR: git fetch $UPSTREAM_REMOTE failed."
  exit 1
fi

# 4. How many new upstream commits are we missing?
behind="$(git rev-list --count "${BRANCH}..${UPSTREAM_REMOTE}/${BRANCH}")"
if [ "$behind" -eq 0 ]; then
  log "Up to date — no new upstream commits."
  exit 0
fi
log "Upstream has $behind new commit(s); attempting a clean merge."

# 5. Attempt the merge. --no-commit --no-ff lets us inspect before committing;
#    if it conflicts or can't proceed, abort and leave main untouched.
if git merge --no-ff --no-commit "${UPSTREAM_REMOTE}/${BRANCH}" >>"$LOG" 2>&1; then
  git commit --no-edit >>"$LOG" 2>&1
  log "MERGED $behind upstream commit(s) cleanly into $BRANCH."
  # Best-effort push to the fork; don't fail the run if auth/network hiccups.
  if git push "$FORK_REMOTE" "$BRANCH" >>"$LOG" 2>&1; then
    log "Pushed to $FORK_REMOTE/$BRANCH."
  else
    log "NOTE: local merge done but push failed — run 'git push $FORK_REMOTE $BRANCH' manually."
  fi
else
  conflicts="$(git diff --name-only --diff-filter=U | tr '\n' ' ')"
  git merge --abort >>"$LOG" 2>&1
  log "CONFLICT: merge aborted, main left untouched. Resolve manually:"
  log "  conflicting files: ${conflicts:-<none captured>}"
  log "  to do it by hand:  git fetch upstream && git merge upstream/main"
  exit 2
fi

log "=== sync-upstream done ==="
