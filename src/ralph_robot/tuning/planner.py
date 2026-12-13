"""MUTABLE. Turns a visitor's Korean command into English steps for Dream-1. v0: one translated sentence."""

from __future__ import annotations

from ..types import Command, PlanContext, Step

SYSTEM = (
    "You translate a visitor's Korean request for a robot arm into one short English instruction for the robot. "
    'Reply as JSON: {"prompt": "<instruction>"}.'
)


def plan(command: Command, ctx: PlanContext) -> list[Step]:
    if ctx.llm is None:
        return [Step(prompt=command.text_ko)]
    data = ctx.llm.complete_json(f"Request: {command.text_ko}\nTable: {ctx.scene_hint}", SYSTEM)
    return [Step(prompt=str(data.get("prompt", command.text_ko)))]
