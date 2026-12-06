#!/usr/bin/env bash
# Warns the operator when the server's disk is getting full, so it never fills up silently. Run it from cron, once a day:
#   30 3 * * *  cd /opt/tokenheron && ./deploy/disk_check.sh >> backups/disk.log 2>&1
# Settings come from the environment or from .env:
#   OPERATOR_WEBHOOK_URL   a Slack or Discord incoming webhook (the same one failing scheduled jobs use). Without it, the warning is only printed.
#   DISK_WARN_PERCENT      warn at or above this share of the disk used (default 70)
# What usually fills a disk: stored prompt and answer text (lower each project's retention, 90 days is the most), old backups, and Docker images.
set -euo pipefail

setting() {  # the environment wins; otherwise the value in .env, without its trailing comment
  local value="${!1:-}"
  if [ -z "$value" ] && [ -f .env ]; then
    value="$(grep -E "^$1=" .env | tail -n 1 | cut -d= -f2- | sed -E 's/[[:space:]]+#.*$//; s/^[[:space:]]+|[[:space:]]+$//g')"
  fi
  printf '%s' "$value"
}

WARN_AT="$(setting DISK_WARN_PERCENT)"; WARN_AT="${WARN_AT:-70}"
HOOK="$(setting OPERATOR_WEBHOOK_URL)"

used="$(df -P . | awk 'NR==2 {gsub("%", "", $5); print $5}')"
echo "$(date -u +%FT%TZ) disk ${used}% used (warning at ${WARN_AT}%)"

if [ "$used" -ge "$WARN_AT" ]; then
  message="TokenHeron: the server disk is ${used}% full (warning at ${WARN_AT}%). Lower the text retention, delete old backups, or upgrade the plan."
  echo "$message"
  if [ -n "$HOOK" ]; then
    curl -fsS -m 10 --retry 3 -o /dev/null -H 'content-type: application/json' -d "{\"text\":\"$message\",\"content\":\"$message\"}" "$HOOK" || true
  fi
fi
