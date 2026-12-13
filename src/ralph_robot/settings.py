"""Loads config/site.toml and config/commands.toml. LOCKED."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .types import Command

ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = ROOT / "config"
EVIDENCE_DIR = ROOT / "evidence"
REFS_DIR = ROOT / "refs"
STATE_DIR = ROOT / ".ralph"


@dataclass
class Settings:
    raw: dict[str, Any]

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node


def load_settings(path: Path | None = None) -> Settings:
    path = path or CONFIG_DIR / "site.toml"
    with open(path, "rb") as f:
        return Settings(tomllib.load(f))


def load_commands(path: Path | None = None) -> list[Command]:
    path = path or CONFIG_DIR / "commands.toml"
    with open(path, "rb") as f:
        data = tomllib.load(f)
    commands = []
    for i, c in enumerate(data.get("command", [])):
        commands.append(
            Command(
                id=str(c.get("id", f"c{i + 1:02d}")),
                text_ko=c["text_ko"],
                setup=c.get("setup", ""),
                fake_goal=dict(c.get("fake_goal", {})),
            )
        )
    if not commands:
        raise ValueError(f"{path}: no [[command]] entries")
    ids = [c.id for c in commands]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path}: duplicate command ids {ids}")
    return commands
