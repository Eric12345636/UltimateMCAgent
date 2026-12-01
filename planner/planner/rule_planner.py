"""Rule-based Planner v0: progress + report → one subgoal/v1.

Does **not** read full Scene. May put type-name-only ``resource_hints`` into
progress updates, and may emit ``target.kind=structure`` labels from the shared
Perceiver vocabulary so Harness/Actor can resolve anchors after perceive.
"""
from __future__ import annotations

import json
import uuid
from copy import deepcopy
from pathlib import Path

from tripartite.progress import apply_report_to_progress, empty_progress, validate_progress
from tripartite.report import validate_report
from tripartite.subgoal import ContractError, validate_subgoal

from .labels import is_valid_structure_label

DEPS_DIR = Path(__file__).resolve().parent / 'deps'
DEFAULT_GRAPH = DEPS_DIR / 'iron_tools.json'

# Report codes that suggest "try explore / alternate branch" instead of retrying.
RETRY_CODES = frozenset({
    'timeout', 'no_progress', 'max_actions', 'path_not_found',
})
BRANCH_CODES = frozenset({
    'unreachable', 'missing_precondition', 'missing_tool', 'missing_ingredients',
    'protected_region',
})


def load_dep_graph(path=None):
    path = Path(path) if path else DEFAULT_GRAPH
    with path.open(encoding='utf-8') as f:
        graph = json.load(f)
    if 'milestones' not in graph or not graph['milestones']:
        raise ContractError('dep graph needs milestones')
    return graph


def _inv_count(inv, name):
    if not isinstance(inv, dict):
        return 0
    v = inv.get(name, 0)
    return int(v) if isinstance(v, int) and not isinstance(v, bool) else 0


def _need_satisfied(need, inventory):
    if not need:
        return True
    return all(_inv_count(inventory, k) >= int(v) for k, v in need.items())


def _deps_satisfied(requires, deps_flags):
    return all(bool(deps_flags.get(r)) for r in requires)


# If a later item is present, treat its craft/mine prerequisites as satisfied
# (progress fixtures often zero out consumed mats like oak_log after crafting).
_IMPLIES_UPSTREAM = {
    'crafting_table': ('have_logs', 'have_planks', 'have_crafting_table'),
    'wooden_pickaxe': ('have_logs', 'have_planks', 'have_sticks', 'have_crafting_table', 'have_wooden_pickaxe'),
    'stone_pickaxe': ('have_logs', 'have_planks', 'have_sticks', 'have_crafting_table',
                      'have_wooden_pickaxe', 'have_cobblestone', 'have_stone_pickaxe'),
    'furnace': ('have_cobblestone', 'have_crafting_table', 'have_furnace'),
    'iron_ingot': ('have_furnace', 'have_iron_ore', 'have_fuel', 'have_iron_ingot'),
    'iron_pickaxe': (
        'have_logs', 'have_planks', 'have_sticks', 'have_crafting_table',
        'have_wooden_pickaxe', 'have_cobblestone', 'have_stone_pickaxe',
        'have_furnace', 'have_iron_ore', 'have_fuel', 'have_iron_ingot', 'have_iron_pickaxe',
    ),
}


def compute_deps_flags(graph, inventory, completed_advancements=None, prior_deps=None):
    """Mark milestone ids complete from inventory / advancements / prior flags."""
    completed = set(completed_advancements or [])
    flags = {k: bool(v) for k, v in (prior_deps or {}).items()}
    for ms in graph['milestones']:
        mid = ms['id']
        if mid.startswith('advancement_'):
            adv = (ms.get('subgoal') or {}).get('target', {}).get('id')
            if adv and adv in completed:
                flags[mid] = True
        elif _need_satisfied(ms.get('inventory_need') or {}, inventory):
            flags[mid] = True
    for item, upstream in _IMPLIES_UPSTREAM.items():
        if _inv_count(inventory, item) >= 1:
            for mid in upstream:
                flags[mid] = True
    # charcoal counts as fuel
    if _inv_count(inventory, 'coal') >= 1 or _inv_count(inventory, 'charcoal') >= 1:
        flags['have_fuel'] = True
    return flags


def next_milestone(graph, progress):
    """Return the first incomplete milestone whose requires are satisfied."""
    validate_progress(progress)
    inv = progress.get('inventory_key') or {}
    flags = compute_deps_flags(
        graph, inv, progress.get('completed_advancements'),
        prior_deps=progress.get('deps'),
    )

    for ms in graph['milestones']:
        mid = ms['id']
        if flags.get(mid):
            continue
        if not _deps_satisfied(ms.get('requires') or [], flags):
            continue
        return ms, flags
    return None, flags


def _new_subgoal_id():
    return f'sg_{uuid.uuid4().hex[:10]}'


def _materialize(template, *, parent, rev, subgoal_id=None, reason=None):
    doc = deepcopy(template)
    doc['schema'] = 'subgoal/v1'
    doc['subgoal_id'] = subgoal_id or _new_subgoal_id()
    doc['rev'] = int(rev)
    doc['parent'] = deepcopy(parent)
    if reason:
        ctx = dict(doc.get('context') or {})
        ctx['reason'] = reason
        doc['context'] = ctx
    target = doc.get('target') or {}
    if target.get('kind') == 'structure':
        label = target.get('label')
        if not is_valid_structure_label(label):
            raise ContractError(f'structure.label not in Perceiver vocabulary: {label!r}')
    validate_subgoal(doc)
    return doc


def _failure_count(progress, node):
    for f in progress.get('failures') or []:
        if f.get('node') == node:
            return int(f.get('count') or 0)
    return 0


def plan_next_subgoal(progress, report=None, *, graph=None, rev=None):
    """Core API: (progress, optional report) → one subgoal/v1.

    If ``report`` is provided, caller should already have applied it via
    :func:`update_progress` (or pass the post-update progress).
    """
    graph = graph or load_dep_graph()
    validate_progress(progress)
    if report is not None:
        validate_report(report)

    parent = graph.get('focus') or progress.get('focus') or {
        'type': 'advancement', 'id': 'story/iron_tools',
    }
    if rev is None:
        rev = int(progress.get('rev') or 0)

    ms, flags = next_milestone(graph, progress)
    if ms is None:
        # All milestones done — emit a wait/noop-style check on the advancement.
        last = graph['milestones'][-1]
        return _materialize(last['subgoal'], parent=parent, rev=rev,
                            reason='all milestones satisfied; re-check focus')

    # Failure-aware branching
    code = None
    if report is not None:
        code = report.get('code')
    elif progress.get('last_report'):
        code = progress['last_report'].get('code')

    fails = _failure_count(progress, ms['id'])
    template = ms['subgoal']
    reason = (template.get('context') or {}).get('reason')

    if code in BRANCH_CODES or fails >= 2:
        if 'explore_fallback' in ms and fails >= 1:
            template = ms['explore_fallback']
            reason = f"branch after {code or 'repeated_fail'} → explore"
        elif 'alt_structure' in ms and code in {'missing_ingredients', 'missing_precondition'}:
            template = ms['alt_structure']
            reason = f"branch after {code} → world structure"
    elif code in RETRY_CODES and fails >= 2 and 'explore_fallback' in ms:
        template = ms['explore_fallback']
        reason = f"retry exhausted ({code}) → explore"

    # Resource hints from progress may bias explore vs obtain (type names only).
    hints = list(progress.get('resource_hints') or [])
    if template.get('target', {}).get('kind') == 'structure':
        label = template['target']['label']
        if hints and label.split('_')[0] not in ' '.join(hints) and fails == 0:
            # Prefer obtain path if we already have type hints and no failures yet.
            template = ms['subgoal']

    return _materialize(template, parent=parent, rev=rev, reason=reason)


def update_progress(progress, report, *, graph=None, inventory_key=None,
                    completed_advancements=None, resource_hints=None, elapsed_s=None):
    """Apply report and refresh deps / resource_hints from the graph."""
    graph = graph or load_dep_graph()
    inv = inventory_key if inventory_key is not None else dict(progress.get('inventory_key') or {})
    # Merge inventory deltas from report detail when present.
    detail = (report or {}).get('detail') or {}
    delta = detail.get('final_inventory_delta') or {}
    if isinstance(delta, dict):
        for k, v in delta.items():
            if isinstance(v, int) and not isinstance(v, bool):
                inv[k] = max(0, _inv_count(inv, k) + v)

    adv = completed_advancements
    if adv is None:
        adv = list(progress.get('completed_advancements') or [])

    deps = compute_deps_flags(graph, inv, adv, prior_deps=progress.get('deps'))
    # Keep failure node tied to current incomplete milestone when possible.
    ms, _ = next_milestone(graph, {
        **progress,
        'inventory_key': inv,
        'deps': deps,
        'completed_advancements': adv,
    })
    failure_node = ms['id'] if ms else (report or {}).get('subgoal_id')

    hints = resource_hints
    if hints is None and ms is not None:
        hints = list(ms.get('resource_hints') or [])

    return apply_report_to_progress(
        progress,
        report,
        inventory_key=inv,
        completed_advancements=adv,
        deps=deps,
        resource_hints=hints,
        failure_node=failure_node,
        elapsed_s=elapsed_s,
    )


def bootstrap_progress(graph=None, *, inventory=None, completed_advancements=None):
    graph = graph or load_dep_graph()
    focus = graph.get('focus') or {'type': 'advancement', 'id': 'story/iron_tools'}
    prog = empty_progress(focus_type=focus['type'], focus_id=focus['id'])
    inv = dict(inventory or {})
    adv = list(completed_advancements or [])
    prog['inventory_key'] = inv
    prog['completed_advancements'] = adv
    prog['deps'] = compute_deps_flags(graph, inv, adv)
    ms, _ = next_milestone(graph, prog)
    if ms is not None:
        prog['resource_hints'] = list(ms.get('resource_hints') or [])
    validate_progress(prog)
    return prog


class RulePlanner:
    """Stateful wrapper: keep progress, emit one subgoal per report (or kickoff)."""

    def __init__(self, graph_path=None):
        self.graph = load_dep_graph(graph_path)
        self.progress = bootstrap_progress(self.graph)
        self._rev = 0

    def kickoff(self):
        sg = plan_next_subgoal(self.progress, None, graph=self.graph, rev=self._rev)
        self._rev += 1
        return sg

    def on_report(self, report, *, inventory_key=None, completed_advancements=None,
                  resource_hints=None, elapsed_s=None):
        self.progress = update_progress(
            self.progress, report, graph=self.graph,
            inventory_key=inventory_key,
            completed_advancements=completed_advancements,
            resource_hints=resource_hints,
            elapsed_s=elapsed_s,
        )
        sg = plan_next_subgoal(self.progress, report, graph=self.graph, rev=self._rev)
        self._rev += 1
        return sg
