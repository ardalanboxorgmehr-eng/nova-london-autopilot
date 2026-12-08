#!/usr/bin/env bash
# One sweep, or a sweep every SWEEP_EVERY_MIN for SWEEP_BUDGET_MIN (copied from dana-autopilot).
set -uo pipefail
EVERY=${SWEEP_EVERY_MIN:-0}
BUDGET=${SWEEP_BUDGET_MIN:-330}
started=$SECONDS

record() {
  [ -z "$(git status --porcelain state/dm_sent.json)" ] && { echo "no new DMs"; return 0; }
  git config user.name "nova-london-autopilot"
  git config user.email "actions@github.com"
  cp state/dm_sent.json /tmp/ours.json
  for try in 1 2 3 4 5; do
    git fetch origin "${GITHUB_REF_NAME}" || true
    git reset --hard FETCH_HEAD
    python scripts/merge_state.py /tmp/ours.json
    [ -z "$(git status --porcelain state/)" ] && return 0
    git add state/dm_sent.json
    git commit -m "dm: record sent messages"
    git push && return 0
    sleep $((try * 5))
  done
  return 1
}

n=0
while :; do
  n=$((n + 1))
  echo "=== sweep $n, $(date -u +%H:%M:%S) UTC ==="
  python scripts/dm_reply.py
  rc=$?
  record || true
  [ $rc -ge 2 ] && { echo "Instagram connection failed"; exit $rc; }
  [ "$EVERY" -eq 0 ] && exit $rc
  elapsed=$((($SECONDS - started) / 60))
  [ $((elapsed + EVERY)) -ge "$BUDGET" ] && exit 0
  nap=$((n * EVERY * 60 - ($SECONDS - started)))
  [ $nap -lt 30 ] && nap=30
  sleep $nap
done
