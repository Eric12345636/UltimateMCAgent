"""Ensure repo packages resolve when running ``python -m harness``."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANNER_ROOT = ROOT / 'planner'


def ensure_path():
    for p in (ROOT, PLANNER_ROOT):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)
    return ROOT
