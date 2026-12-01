"""Crafting-feasibility candidates for the Actor.

One-step check against the current inventory only (no transitive closure), which is exactly
the semantics of the golden fixture: with ``{"oak_log": 1}`` in the bag, ``oak_planks`` is
feasible while ``crafting_table`` is not and reports ``missing: ["oak_planks"]``.
"""
from __future__ import annotations

from . import rules


def _count(inventory, name):
    value = (inventory or {}).get(name, 0)
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else 0


def feasibility(inventory, *, recipes=rules.RECIPES, cap=12):
    feasible, blocked = [], []
    for item, needs in recipes:
        missing = sorted(name for name, need in needs.items() if _count(inventory, name) < need)
        row = {'item': item, 'needs': dict(sorted(needs.items())), 'feasible': not missing}
        if missing:
            row['missing'] = missing
            blocked.append(row)
        else:
            feasible.append(row)
    rows = feasible + blocked
    return [{'id': f'r{i}', **row} for i, row in enumerate(rows[:cap])]
