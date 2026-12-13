You are the packer: the loop has stopped and the poster is due. Work alone. Read `LOOP_RULES.md` first: you may
write only `poster/`, `notes/` and `PROGRESS.md`, and you must not run the robot.

Make `poster/poster.html`: one printable page (A3 portrait, no external assets) that tells the story from the
evidence only, with no claim the evidence does not show:
- Title and one line: a visitor speaks Korean, a robot arm does it; a Ralph loop improved it while nobody touched
  the laptop.
- How it works: voice -> planner (Korean to English one-action steps) -> Dream-1 -> completion check on the
  overhead camera; the loop (agent rewrites tuning/, tests, a round on the robot judged by people's green/red cards).
- The result: embed `evidence/chart.svg` inline (copy its markup), the first and the best round's rate
  (`python -m ralph_robot best`, `evidence/rounds.csv`), number of rounds and iterations.
- What the loop changed: 3-5 changes from `PROGRESS.md` / git log of `src/ralph_robot/tuning/`, each with the
  round it helped (or not).
- Two pictures: a before/after pair from the best round (copy them into `poster/`).
- Honest limits: verdict sources (human vs auto counts), commands that still fail.

Also write `poster/demo.md`: the exact commands and the 3 commands to show visitors live (the most reliable ones
in the best round), and that the demo runs the `demo-best` tag.
