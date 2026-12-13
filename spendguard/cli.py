from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from typing import List, Optional

from . import __version__
from .core import Config, load, plan, read_csv, render, summary, to_dicts


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="spend-guard")
    p.add_argument("--version", action="version", version=f"spend-guard {__version__}")
    p.add_argument("--daily", required=True,
                   help="CSV: date,channel,ad_set,spend,conversions,budget")
    p.add_argument("--edits", help="CSV: ad_set,date,kind (significant edits and launches)")
    p.add_argument("--today", default=dt.date.today().isoformat())
    p.add_argument("--total", type=float,
                   help="new daily total; leave out to keep today's total")
    p.add_argument("--max-step", type=float, default=0.2)
    p.add_argument("--target-cpa", type=float)
    p.add_argument("--confidence", type=float, default=0.8)
    p.add_argument("--format", choices=("md", "json"), default="md")
    p.add_argument("--out")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    a = build_parser().parse_args(argv)
    today = dt.date.fromisoformat(a.today)
    cfg = Config(total_budget=a.total, max_step=a.max_step, target_cpa=a.target_cpa,
                 confidence=a.confidence)
    sets = load(read_csv(a.daily), read_csv(a.edits) if a.edits else [], today, cfg)
    moves = plan(sets, today, cfg)
    if a.format == "json":
        text = json.dumps({"summary": summary(moves, a.total), "moves": to_dicts(moves)},
                          indent=2, default=str) + "\n"
    else:
        text = render(moves, a.total)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    return 0
