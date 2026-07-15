#!/usr/bin/env bash
# Deploy the local Insight Console tree to the DGX1 production host and restart
# its backend. Triggered by the owner (via NVCortex "redeploy") or run by hand.
#
# Safe & idempotent:
#   - rsync (NO --delete) with secrets/venv/node_modules/.git excluded, so the
#     remote .env and virtualenv are never touched.
#   - bounce uvicorn by killing it; the run_backend.sh supervisor respawns it
#     with the freshly-synced code.
#   - health-check :8000/api/health and DM the owner the result.
#
# Usage:  scripts/deploy.sh            # rsync + restart + verify
#         scripts/deploy.sh --check    # health-check only (no rsync/restart)

set -uo pipefail

REPO_DIR="/Users/yuyings/trade/TradingAgents"
REMOTE="DGX1_cqa-r9-1"
REMOTE_DIR="trade/TradingAgents"                  # relative to remote $HOME
HEALTH="http://127.0.0.1:8000/api/health"
LOG="/Users/yuyings/.tradingagents/deploy.log"

export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH}"
mkdir -p "$(dirname "$LOG")"
log()    { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "$LOG"; }
notify() { "$REPO_DIR/.venv/bin/python" "$REPO_DIR/scripts/notify_owner.py" "$1" >/dev/null 2>&1 || true; }

remote_health() { ssh "$REMOTE" "curl -s --noproxy '*' -o /dev/null -w '%{http_code}' $HEALTH" 2>/dev/null; }

cd "$REPO_DIR" || { echo "cannot cd to $REPO_DIR"; exit 1; }

# --check: just report current remote health and exit.
if [ "${1:-}" = "--check" ]; then
  log "health check only: $(remote_health)"
  exit 0
fi

log "=== deploy start → $REMOTE ==="
HEAD_DESC="$(git log --oneline -1 2>/dev/null || echo 'unknown')"

# 1. rsync code (exclude secrets/venv/node_modules/git; never --delete).
if ! rsync -az --no-perms --omit-dir-times \
      --exclude='.git/' --exclude='.venv/' --exclude='node_modules/' \
      --exclude='__pycache__/' --exclude='*.pyc' --exclude='.env' \
      --exclude='backups/' --exclude='*.log' --exclude='.pytest_cache/' \
      "$REPO_DIR/" "$REMOTE:$REMOTE_DIR/" >>"$LOG" 2>&1; then
  log "ERROR: rsync failed."
  notify "🔴 部署失败:rsync 出错,见 ~/.tradingagents/deploy.log"
  exit 1
fi
log "rsync done."

# 2. Restart backend: kill uvicorn, supervisor run_backend.sh respawns it.
ssh "$REMOTE" '
  OLD=$(pgrep -f "uvicorn web.backend.main" | head -1)
  pkill -f "uvicorn web.backend.main" 2>/dev/null
  for i in $(seq 1 20); do
    NEW=$(pgrep -f "uvicorn web.backend.main" | head -1)
    [ -n "$NEW" ] && [ "$NEW" != "$OLD" ] && break
    sleep 1
  done
' >>"$LOG" 2>&1
log "backend bounced."

# 3. Health check with a few retries.
CODE=000
for i in $(seq 1 10); do
  CODE="$(remote_health)"
  [ "$CODE" = "200" ] && break
  sleep 2
done

if [ "$CODE" = "200" ]; then
  log "health OK (200). Deployed: $HEAD_DESC"
  notify "🟢 已部署到 DGX1 并重启,健康 200。
版本:$HEAD_DESC"
  log "=== deploy done ==="
  exit 0
else
  log "health NOT ok (got '$CODE')."
  notify "🟠 已 rsync+重启,但健康检查=$CODE(非200)。请查 DGX1 后端。"
  exit 2
fi
