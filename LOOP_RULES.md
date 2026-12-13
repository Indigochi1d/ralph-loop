# Loop rules for the coding agent (read every iteration; they apply only inside ralph.sh)

This repo runs a Ralph loop for a robot arm demo: a visitor says a request in Korean, a planner turns it into
English one-action steps, Dream-1 (a robot model behind an API) moves a real arm for each step, and a completion
check watches the overhead camera. You improve the planner, the completion check and the policy numbers so more of
the fixed commands succeed. `ralph.sh` runs you, then tests, then a round on the robot, in a loop. No person
touches this laptop while it runs: never wait for or ask a person anything.

## What you may change
- `src/ralph_robot/tuning/` (planner.py, completion.py, policy.py, and new files there)
- `PLAN.md`, `PROGRESS.md`, `notes/`, `poster/`

Everything else is sealed: `scripts/guard.py` restores any change and logs it to `evidence/violations.log`, and the
iteration is wasted. In particular never edit tests, the runner, the judge, safety, config, or the evidence.

## What you must never do
- Run anything that moves the robot or calls Dream: no `ralph_robot round --backend dream`, no `ralph_robot demo`,
  no `dreamcli`, no `python -m dream.check`, no `python -m dream.input_check`. `ralph.sh` runs rounds, not you.
- Set `RALPH_ALLOW_ROBOT`. Change the camera setup or anything a person checked before the loop.
- Claim a success. Only the round's verdicts (people's cards) count; they are in `evidence/`.

## How to check your change before you exit
- `.venv/bin/python -m pytest -q` must pass (the L0 tests; ralph.sh reverts tuning/ when they fail).
- Optional rehearsal on the fake table: `.venv/bin/python -m ralph_robot --evidence /tmp/ralph-fake round --backend fake --round 1`
  (the fake arm understands only English, one action per prompt; it is not the real robot).

## Facts about Dream-1 (from its docs)
- Prompt: English, name the object as you would to a person ("the red block"), one action per prompt.
- Picking up works best; lifts and placements are hit and miss. A prompt needing two hands may not work.
- Each reply is ~2.4 s of motion; replies take about a second, so the arm moves in short bursts.
- `reset_episode()` happens at every step: each step is a fresh task for the model.
