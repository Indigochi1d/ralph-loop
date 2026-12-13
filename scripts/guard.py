#!/usr/bin/env python3
"""Seals every file the loop's agent must not change, and puts them back if it does. LOCKED.

  guard.py seal      hash and copy every locked file (run once, after the on-site setup, before the loop)
  guard.py verify    exit 1 and list what changed, if any locked file differs or a file appeared where none may
  guard.py restore   put sealed files back; move unexpected new files to .ralph/quarantine/

The agent may change only MUTABLE paths. The seal lives outside the repo (RALPH_SEAL_DIR, default
~/.ralph-seal/<repo>), and sealed files are made read-only in the repo.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTABLE = ["src/ralph_robot/tuning/*", "PLAN.md", "PROGRESS.md", "notes/*", "poster/*"]
IGNORED_DIRS = {".git", ".venv", ".ralph", "evidence", "__pycache__", ".pytest_cache", "node_modules"}
WATCHED_DIRS = ["src", "tests", "config", "scripts", "drivers", "refs"]  # no new files may appear here outside MUTABLE


def seal_dir() -> Path:
    return Path(os.environ.get("RALPH_SEAL_DIR", Path.home() / ".ralph-seal" / ROOT.name))


def is_mutable(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) or rel.startswith(pat.rstrip("*")) and pat.endswith("/*") for pat in MUTABLE)


def files() -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS and not d.endswith(".egg-info")]
        for name in filenames:
            if name.endswith((".pyc", ".DS_Store")):
                continue
            rel = os.path.relpath(os.path.join(dirpath, name), ROOT)
            if not is_mutable(rel):
                out.append(rel)
    return sorted(out)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal() -> int:
    d = seal_dir()
    if d.exists():
        shutil.rmtree(d)
    (d / "files").mkdir(parents=True)
    manifest = {}
    for rel in files():
        src = ROOT / rel
        manifest[rel] = sha(src)
        dst = d / "files" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        src.chmod(src.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
    (d / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"sealed {len(manifest)} files in {d}")
    return 0


def problems() -> tuple[list[str], list[str]]:
    mpath = seal_dir() / "manifest.json"
    if not mpath.exists():
        return ["no seal: run `scripts/guard.py seal` first"], []
    manifest = json.loads(mpath.read_text())
    changed = [rel for rel, h in manifest.items() if not (ROOT / rel).exists() or sha(ROOT / rel) != h]
    new = [rel for rel in files() if rel not in manifest and rel.split("/")[0] in WATCHED_DIRS]
    return changed, new


def verify() -> int:
    changed, new = problems()
    for rel in changed:
        print(f"CHANGED {rel}")
    for rel in new:
        print(f"NEW     {rel}")
    return 1 if changed or new else 0


def restore() -> int:
    changed, new = problems()
    d = seal_dir()
    for rel in changed:
        dst = ROOT / rel
        if dst.exists():
            dst.chmod(dst.stat().st_mode | stat.S_IWUSR)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(d / "files" / rel, dst)
        dst.chmod(dst.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))
        print(f"restored {rel}")
    q = ROOT / ".ralph" / "quarantine"
    for rel in new:
        target = q / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(ROOT / rel), target)
        print(f"quarantined {rel}")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    sys.exit({"seal": seal, "verify": verify, "restore": restore}.get(cmd, lambda: print(__doc__) or 2)())
