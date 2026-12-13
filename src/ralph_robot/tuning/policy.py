"""MUTABLE. Numbers the runner reads. The runner clamps each to its bounds (runner.POLICY_BOUNDS)."""

POLICY = {
    "step_timeout_s": 30.0,  # one step's time on the robot
    "step_retries": 1,  # extra tries of a step the completion check says is not done
    "check_every_s": 5.0,  # how often the completion check runs during a step
    "max_steps": 4,  # a plan longer than this is cut
}
