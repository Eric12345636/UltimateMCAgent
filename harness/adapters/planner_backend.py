"""Planner adapter: progress+report → one subgoal/v1."""
from __future__ import annotations

from pathlib import Path

from harness._paths import ensure_path

ensure_path()

from planner.rule_planner import RulePlanner, load_dep_graph  # noqa: E402


def make_planner(cfg):
    graph = cfg.get('graph')
    if graph:
        p = Path(graph)
        if not p.is_absolute():
            p = Path(cfg['base_dir']) / p
        return RulePlanner(str(p))
    return RulePlanner()
