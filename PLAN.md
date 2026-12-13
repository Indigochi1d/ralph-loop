# PLAN (the loop's own; the agent updates it)

Goal: the highest success rate on the fixed command set (config/commands.toml), judged by people's cards.

Ideas to try, roughly in order:
1. Translate to English and name objects as a person would (Dream-1 reads English).
2. Split a request into one-action steps (pick, then place), in a sensible order.
3. Give each step a `done_when` the overhead camera can confirm, and a completion check that uses it.
4. Tune timeouts/retries per step kind (picks are fast, placements slower).
5. Make it work without an LLM too (rules for common phrases), as a fallback.

Tried / learned:
- (none yet)
