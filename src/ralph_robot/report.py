"""Round records the agent and the poster read: evidence/rounds.csv, evidence/summary.md, evidence/chart.svg. LOCKED."""

from __future__ import annotations

import csv
import json
import time
from pathlib import Path

from .runner import RoundResult

FIELDS = ["round", "time", "commit", "status", "ran", "success", "rate", "human", "auto", "unjudged", "mismatch"]


def append_round(ev: Path, rr: RoundResult, commit: str) -> dict:
    ran = [r for r in rr.results if r.status != "not_set_up"]
    row = {
        "round": rr.round_no,
        "time": time.strftime("%H:%M:%S"),
        "commit": commit,
        "status": rr.status,
        "ran": len(ran),
        "success": sum(1 for r in ran if r.success),
        "rate": "" if rr.rate is None else f"{rr.rate:.3f}",
        "human": sum(1 for r in ran if r.verdict_source == "human"),
        "auto": sum(1 for r in ran if r.verdict_source == "auto"),
        "unjudged": sum(1 for r in ran if r.verdict_source == "none"),
        "mismatch": sum(1 for r in ran if r.verdict_source == "human" and r.auto_success is not None and r.auto_success != r.success),
    }
    path = ev / "rounds.csv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def read_rounds(ev: Path) -> list[dict]:
    path = ev / "rounds.csv"
    if not path.exists():
        return []
    with open(path) as f:
        return list(csv.DictReader(f))


def best_round(ev: Path) -> dict | None:
    """The round with the highest rate among complete rounds (latest wins a tie)."""
    rows = [r for r in read_rounds(ev) if r["status"] == "done" and r["rate"] != "" and int(r["ran"]) > 0]
    return max(rows, key=lambda r: (float(r["rate"]), int(r["ran"]), int(r["round"]))) if rows else None


def write_summary(ev: Path, round_dir: Path | None) -> None:
    rows = read_rounds(ev)
    lines = ["# Evidence summary (generated; do not edit)", ""]
    best = best_round(ev)
    lines.append(f"Best round so far: {best['round']} at {best['rate']} (commit {best['commit']})" if best else "No complete round yet.")
    lines += ["", "| round | time | status | success/ran | rate | human | auto | mismatch |", "|---|---|---|---|---|---|---|---|"]
    for r in rows[-15:]:
        lines.append(f"| {r['round']} | {r['time']} | {r['status']} | {r['success']}/{r['ran']} | {r['rate']} | {r['human']} | {r['auto']} | {r['mismatch']} |")
    if round_dir and (round_dir / "round.json").exists():
        data = json.loads((round_dir / "round.json").read_text())
        lines += ["", f"## Latest round {data['round']} ({data['status']}) — per command", ""]
        if data.get("error"):
            lines += ["Round error (tail):", "```", data["error"][-800:], "```"]
        for res in data["results"]:
            cid = res["command_id"]
            lines.append(f"### {cid}: {res['status']}, success={res['success']} (by {res['verdict_source']}, auto said {res['auto_success']})")
            plan_path = round_dir / cid / "plan.json"
            if plan_path.exists():
                lines.append(f"plan: {plan_path.read_text().strip()[:600]}")
            for st in res["steps"]:
                lines.append(
                    f"- step {st['step']} try {st['try']}: {st['prompt']!r} -> stopped={st['stopped']} done={st['done']} "
                    f"({st['duration_s']}s, {st['chunks']} chunks) {st['reason']} {st['error'][:120]}"
                )
            err = round_dir / cid / "error.txt"
            if err.exists():
                lines.append("plan error: " + err.read_text().strip().splitlines()[-1][:300])
            lines.append(f"pictures: {round_dir / cid}/before.jpg, after.jpg, step*-try*.jpg")
    (ev / "summary.md").write_text("\n".join(lines) + "\n")
    write_chart(ev, rows)


def write_chart(ev: Path, rows: list[dict]) -> None:
    pts = [(int(r["round"]), float(r["rate"])) for r in rows if r["rate"] != "" and r["status"] == "done"]
    w, h, pad = 640, 320, 48
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif" font-size="13">',
           f'<rect width="{w}" height="{h}" fill="white"/>',
           f'<text x="{pad}" y="24" font-size="16">Success rate per round (fixed command set, human-judged)</text>']
    for frac in (0, 0.5, 1.0):
        y = h - pad - frac * (h - 2 * pad)
        svg.append(f'<line x1="{pad}" y1="{y}" x2="{w - pad}" y2="{y}" stroke="#ddd"/><text x="8" y="{y + 4}">{int(frac * 100)}%</text>')
    if pts:
        n = max(p[0] for p in pts)
        xs = lambda r: pad + (r - 1) / max(1, n - 1) * (w - 2 * pad)  # noqa: E731
        ys = lambda v: h - pad - v * (h - 2 * pad)  # noqa: E731
        svg.append('<polyline fill="none" stroke="#2563eb" stroke-width="3" points="' + " ".join(f"{xs(r):.1f},{ys(v):.1f}" for r, v in pts) + '"/>')
        for r, v in pts:
            svg.append(f'<circle cx="{xs(r):.1f}" cy="{ys(v):.1f}" r="4" fill="#2563eb"/>')
        svg.append(f'<text x="{w - pad}" y="{h - 12}" text-anchor="end">round</text>')
    svg.append("</svg>")
    (ev / "chart.svg").write_text("\n".join(svg))
