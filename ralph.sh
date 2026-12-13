#!/usr/bin/env bash
# The Ralph loop. LOCKED. Nobody touches the laptop once this starts.
#
# Each iteration (Act-Observe-Rewrite):
#   1. the coding agent reads PROMPT.md + evidence, changes src/ralph_robot/tuning/ (one change), and exits
#   2. guard: any locked file changed is put back, and the violation is logged for the next iteration
#   3. L0 tests; a failing change is reverted and the failure kept for the next iteration
#   4. commit, then one round on the robot (the fixed command set), judged by people's cards
#   5. evidence/summary.md is rewritten; the next iteration starts from it
# At FREEZE_AT: no more rounds; the best round's commit is tagged demo-best; the packer prompt runs once.
#
# Settings (environment):
#   AGENT_CMD      required: a shell command that reads the prompt on stdin and works in this folder unattended.
#                  Examples (check the flags with --help on the day; the permission mode is your decision):
#                    AGENT_CMD='claude -p --permission-mode bypassPermissions'
#                    AGENT_CMD='codex exec --full-auto -'
#   BACKEND        fake (rehearsal, default) | dream (the real arms)
#   FREEZE_AT      HH:MM, default [schedule].freeze_at of config/site.toml
#   AGENT_TIMEOUT  seconds per agent iteration, default 900
#   MAX_ITERS      stop after this many iterations (rehearsal), default unlimited
#   PY             python, default .venv/bin/python

set -uo pipefail
cd "$(dirname "$0")"

: "${AGENT_CMD:?set AGENT_CMD (see the top of ralph.sh)}"
BACKEND=${BACKEND:-fake}
PY=${PY:-.venv/bin/python}
AGENT_TIMEOUT=${AGENT_TIMEOUT:-900}
MAX_ITERS=${MAX_ITERS:-0}
FREEZE_AT=${FREEZE_AT:-$($PY -c 'import sys; sys.path.insert(0,"src"); from ralph_robot.settings import load_settings; print(load_settings().get("schedule.freeze_at","15:00"))')}
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"

mkdir -p .ralph/logs evidence
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a .ralph/ralph.log; }
past_freeze() { [[ ! "$(date +%H%M)" < "${FREEZE_AT/:/}" ]]; }

run_with_timeout() {  # seconds, command... (macOS has no `timeout`)
  local secs=$1; shift
  "$@" & local pid=$!
  ( sleep "$secs" && kill -TERM "$pid" 2>/dev/null && sleep 10 && kill -KILL "$pid" 2>/dev/null ) & local watcher=$!
  wait "$pid"; local rc=$?
  kill "$watcher" 2>/dev/null; wait "$watcher" 2>/dev/null
  return $rc
}

agent() {  # prompt file, log file
  run_with_timeout "$AGENT_TIMEOUT" env -u RALPH_ALLOW_ROBOT bash -c "$AGENT_CMD" < "$1" > "$2" 2>&1
}

next_round() {
  if [[ -f evidence/rounds.csv ]]; then tail -n +2 evidence/rounds.csv | cut -d, -f1 | sort -n | tail -1 | awk '{print $1+1}'; else echo 0; fi
}

do_round() {
  local n=$1 sha; sha=$(git rev-parse --short HEAD)
  log "round $n on $BACKEND at $sha"
  RALPH_ALLOW_ROBOT=1 $PY -m ralph_robot round --backend "$BACKEND" --round "$n" --commit "$sha" >> .ralph/logs/rounds.log 2>&1
  local rc=$?
  git tag -f "round-$n" >/dev/null
  log "round $n exit $rc: $(tail -n 1 .ralph/logs/rounds.log)"
  return $rc
}

# ---------------------------------------------------------------- preflight
git rev-parse HEAD >/dev/null 2>&1 || { log "make a first commit before the loop"; exit 1; }
$PY scripts/guard.py verify || { log "the seal is broken or missing: run scripts/guard.py seal after the on-site setup"; exit 1; }
$PY -m pytest -q > .ralph/logs/l0-preflight.log 2>&1 || { log "L0 tests fail before the loop: see .ralph/logs/l0-preflight.log"; exit 1; }
log "start: backend=$BACKEND freeze=$FREEZE_AT agent='$AGENT_CMD'"

round=$(next_round)
if [[ $round -eq 0 ]]; then do_round 0; round=1; fi   # the baseline, before any change

iter=0
rounds_allowed=1
while ! past_freeze; do
  iter=$((iter + 1))
  [[ $MAX_ITERS -gt 0 && $iter -gt $MAX_ITERS ]] && break
  log "iteration $iter: agent"
  agent PROMPT.md ".ralph/logs/agent-$iter.log"; log "agent exit $?"

  if ! $PY scripts/guard.py verify > .ralph/logs/guard-$iter.log 2>&1; then
    log "locked files were changed: restoring"
    { echo "iteration $iter ($(date +%H:%M)): locked files changed and were restored:"; cat ".ralph/logs/guard-$iter.log"; } >> evidence/violations.log
    $PY scripts/guard.py restore >> ".ralph/logs/guard-$iter.log" 2>&1
  fi

  if $PY -m pytest -q > ".ralph/logs/l0-$iter.log" 2>&1; then
    rm -f evidence/l0-last-failure.log
  else
    log "L0 failed: reverting tuning/ to HEAD"
    { echo "iteration $iter: L0 tests failed, your change to tuning/ was reverted"; tail -n 60 ".ralph/logs/l0-$iter.log"; } > evidence/l0-last-failure.log
    git checkout -q HEAD -- src/ralph_robot/tuning && git clean -fdq src/ralph_robot/tuning
  fi

  git add -A src/ralph_robot/tuning PLAN.md PROGRESS.md notes poster 2>/dev/null
  git commit -qm "ralph iteration $iter" >/dev/null 2>&1 || true

  past_freeze && break
  if [[ $rounds_allowed -eq 1 ]]; then
    do_round "$round"; rc=$?
    round=$((round + 1))
    [[ $rc -eq 4 ]] && { log "budget used up: no more rounds"; rounds_allowed=0; }
  fi
done

# ---------------------------------------------------------------- freeze
best=$($PY -m ralph_robot best)
log "freeze. best round: $best"
best_sha=$(echo "$best" | $PY -c 'import json,sys; d=json.load(sys.stdin); print(d["commit"] if d else "")')
[[ -n "$best_sha" ]] && git tag -f demo-best "$best_sha" >/dev/null && log "tagged demo-best = $best_sha"
agent PACK_PROMPT.md .ralph/logs/packer.log; log "packer exit $?"
git add -A poster notes PROGRESS.md 2>/dev/null; git commit -qm "ralph: poster" >/dev/null 2>&1 || true
log "done"
