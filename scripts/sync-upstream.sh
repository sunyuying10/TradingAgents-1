#!/usr/bin/env bash
# Daily pull of new UPSTREAM features (TauricResearch/TradingAgents) into the
# local working branch — additively, and ONLY when it is safe.
#
# Safety model ("add features, never break what works"):
#   1. Refuse to run on a dirty tree or the wrong branch (never clobber edits).
#   2. Merge upstream ONLY if it applies cleanly. A conflict => abort, branch
#      left byte-for-byte unchanged, notify for manual resolution.
#   3. A clean merge is still GATED on the test suite: run pytest; commit the
#      merge only if green. If tests fail, abort the merge (undo it) and notify.
#   4. Never pushes to any remote and never deploys. Deploy = manual rsync to
#      DGX1 after you've reviewed the merge. This job only advances the LOCAL
#      branch so a subtle regression can't reach production on its own.
#
# Manual run:  scripts/sync-upstream.sh
# Scheduled:   launchd com.tradingagents.sync-upstream (daily) — see the .plist.

set -uo pipefail

REPO_DIR="/Users/yuyings/trade/TradingAgents"
UPSTREAM_REMOTE="upstream"
UPSTREAM_BRANCH="main"
BRANCH="insight-console"                 # local working branch to advance
PYTEST="${REPO_DIR}/.venv/bin/pytest"
LOG="/Users/yuyings/.tradingagents/sync-upstream.log"

# git / python must be found under launchd's minimal PATH.
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"

mkdir -p "$(dirname "$LOG")"
log()    { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" >>"$LOG"; }
# Notify the owner via the NVCortex Slack bot; fall back to a macOS banner.
notify() {
  "${REPO_DIR}/.venv/bin/python" "${REPO_DIR}/scripts/notify_owner.py" "$1" >>"$LOG" 2>&1 \
    || /usr/bin/osascript -e "display notification \"$1\" with title \"Insight Console · 上游同步\"" >/dev/null 2>&1 \
    || true
}

cd "$REPO_DIR" || { echo "cannot cd to $REPO_DIR"; exit 1; }
log "=== sync-upstream start ==="

# 1. Clean tree only (ignore untracked node_modules noise).
if [ -n "$(git status --porcelain | grep -v 'node_modules')" ]; then
  log "SKIP: working tree not clean — commit or stash first."
  exit 0
fi

# 2. Must be on the target branch (avoid surprising checkouts).
current="$(git rev-parse --abbrev-ref HEAD)"
if [ "$current" != "$BRANCH" ]; then
  log "SKIP: on branch '$current', not '$BRANCH'."
  exit 0
fi

# 3. Fetch upstream.
if ! git fetch "$UPSTREAM_REMOTE" --prune >>"$LOG" 2>&1; then
  log "ERROR: git fetch $UPSTREAM_REMOTE failed."
  notify "上游 fetch 失败,见日志"
  exit 1
fi

# 4. Any new upstream commits?
behind="$(git rev-list --count "${BRANCH}..${UPSTREAM_REMOTE}/${UPSTREAM_BRANCH}")"
if [ "$behind" -eq 0 ]; then
  log "Up to date — no new upstream commits."
  exit 0
fi
log "Upstream has $behind new commit(s); attempting a clean merge."

# 5. Try the merge without committing so we can gate on tests.
if ! git merge --no-ff --no-commit "${UPSTREAM_REMOTE}/${UPSTREAM_BRANCH}" >>"$LOG" 2>&1; then
  conflicts="$(git diff --name-only --diff-filter=U | tr '\n' ' ')"
  git merge --abort >>"$LOG" 2>&1
  log "CONFLICT: merge aborted, '$BRANCH' untouched. Files: ${conflicts:-<none>}"
  log "  resolve by hand:  git merge ${UPSTREAM_REMOTE}/${UPSTREAM_BRANCH}"
  notify "上游 $behind 新提交但冲突:${conflicts}— 需手动解"
  exit 2
fi

# 6. Clean merge staged (uncommitted). Gate on the test suite.
log "Clean merge staged; running test suite as the safety gate…"
if "$PYTEST" -q -p no:cacheprovider "${REPO_DIR}/tests" >>"$LOG" 2>&1; then
  git commit --no-edit >>"$LOG" 2>&1
  head="$(git rev-parse --short HEAD)"
  log "MERGED $behind upstream commit(s); tests GREEN. HEAD=$head (LOCAL only)."
  log "  next step is manual: rsync to DGX1 to deploy when you're ready."
  notify "已合入 $behind 个上游新提交,测试全绿(本地)。记得 rsync 部署 DGX1。"
else
  git merge --abort >>"$LOG" 2>&1
  log "TESTS FAILED after a clean merge — merge reverted, '$BRANCH' untouched."
  notify "上游可干净合并但测试挂了,已回滚。需手动排查。"
  exit 3
fi

log "=== sync-upstream done ==="
