"""MUTABLE: the only code the loop's agent changes. Keep the function signatures; the runner and tests rely on them.

planner.plan(command, ctx) -> list[Step]          Korean command -> English one-action steps for Dream-1
completion.check(step, obs, ctx) -> CheckResult   is this step done, from the cameras
policy.POLICY                                     numbers the runner reads (bounds enforced by the runner)
"""
