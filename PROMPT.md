You are one iteration of a Ralph loop that improves a robot arm demo. Work alone: nobody will answer questions.

1. Read `LOOP_RULES.md` (what you may change and must never do), then `PLAN.md` and the last 40 lines of `PROGRESS.md`.
2. Read `evidence/summary.md`: the success rate per round and, for the latest round, every command's plan, steps,
   completion results and verdict. If `evidence/l0-last-failure.log` exists, your last change broke the tests and
   was reverted: fix that first. If `evidence/violations.log` grew, you touched a sealed file: don't.
3. Look at the pictures of the failures that matter most (paths are in the summary: before.jpg, step*-try*.jpg,
   after.jpg). Where people's cards and the auto verdict disagree, trust the cards.
4. Diagnose ONE cause of failure from that evidence (act -> observe -> rewrite). Examples: a prompt Dream-1 cannot
   follow (Korean, two actions in one, vague object names), a plan with a wrong step order, a completion check that
   says done too early or never, a timeout too short for a placement.
5. Make one focused change in `src/ralph_robot/tuning/` that fixes that cause without breaking the commands that
   already succeed. Keep the function signatures. The code must also work when `ctx.llm` is None.
6. Run `.venv/bin/python -m pytest -q`. It must pass.
7. Append to `PROGRESS.md`: the round you read, the cause you found (with the evidence path), the change, and what
   you expect the next round to show. Update `PLAN.md` (what to try next, what did not work). Then exit.

If the latest round was paused or the budget is used up, do not change the robot behaviour: improve `poster/`
material from the evidence instead (see PACK_PROMPT.md for what the poster needs).
