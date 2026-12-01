"""progress/v1 — Planner-side state updated on each Report."""
from __future__ import annotations

from .report import validate_report
from .subgoal import ContractError, PARENT_TYPES


def empty_progress(*, focus_type='advancement', focus_id='story/root'):
    if focus_type not in PARENT_TYPES:
        raise ContractError('focus.type invalid')
    return {
        'schema': 'progress/v1',
        'rev': 0,
        'focus': {'type': focus_type, 'id': focus_id},
        'completed_advancements': [],
        'inventory_key': {},
        'deps': {},
        'last_report': None,
        'failures': [],
        'resource_hints': [],
        'budget': {'elapsed_s': 0},
    }


def validate_progress(doc):
    if not isinstance(doc, dict):
        raise ContractError('progress must be object')
    if doc.get('schema') != 'progress/v1':
        raise ContractError('schema must be progress/v1')
    rev = doc.get('rev')
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise ContractError('rev must be int >= 0')
    focus = doc.get('focus')
    if not isinstance(focus, dict) or focus.get('type') not in PARENT_TYPES:
        raise ContractError('focus invalid')
    if not isinstance(focus.get('id'), str) or not focus['id']:
        raise ContractError('focus.id required')
    if not isinstance(doc.get('completed_advancements'), list):
        raise ContractError('completed_advancements must be list')
    inv = doc.get('inventory_key')
    if not isinstance(inv, dict):
        raise ContractError('inventory_key must be object')
    for k, v in inv.items():
        if not isinstance(k, str) or not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ContractError('inventory_key values must be int >= 0')
    deps = doc.get('deps')
    if not isinstance(deps, dict) or not all(isinstance(v, bool) for v in deps.values()):
        raise ContractError('deps must be string->bool map')
    lr = doc.get('last_report')
    if lr is not None:
        if not isinstance(lr, dict):
            raise ContractError('last_report must be object or null')
        for k in ('subgoal_id', 'status'):
            if k not in lr:
                raise ContractError(f'last_report.{k} required')
    fails = doc.get('failures')
    if not isinstance(fails, list):
        raise ContractError('failures must be list')
    for f in fails:
        if not isinstance(f, dict):
            raise ContractError('failure entry must be object')
        if not isinstance(f.get('node'), str) or not isinstance(f.get('code'), str):
            raise ContractError('failure node/code required')
        c = f.get('count')
        if not isinstance(c, int) or isinstance(c, bool) or c < 1:
            raise ContractError('failure count must be int >= 1')
    hints = doc.get('resource_hints')
    if not isinstance(hints, list) or not all(isinstance(x, str) for x in hints):
        raise ContractError('resource_hints must be string list')
    if not isinstance(doc.get('budget'), dict):
        raise ContractError('budget must be object')
    return doc


def apply_report_to_progress(
    progress,
    report,
    *,
    inventory_key=None,
    completed_advancements=None,
    deps=None,
    resource_hints=None,
    failure_node=None,
    elapsed_s=None,
):
    """Update Progress after a SubgoalReport. Does not consume Scene."""
    validate_progress(progress)
    validate_report(report)
    out = {
        **progress,
        'completed_advancements': list(progress['completed_advancements']),
        'inventory_key': dict(progress['inventory_key']),
        'deps': dict(progress['deps']),
        'failures': [dict(f) for f in progress['failures']],
        'resource_hints': list(progress['resource_hints']),
        'budget': dict(progress['budget']),
    }
    out['rev'] = int(progress['rev']) + 1
    out['last_report'] = {
        'subgoal_id': report['subgoal_id'],
        'status': report['status'],
        'code': report.get('code'),
    }
    if inventory_key is not None:
        out['inventory_key'] = {k: int(v) for k, v in inventory_key.items()}
    if completed_advancements is not None:
        out['completed_advancements'] = list(completed_advancements)
    if deps is not None:
        out['deps'] = {k: bool(v) for k, v in deps.items()}
    if resource_hints is not None:
        # names only — strip any accidental coords
        out['resource_hints'] = [h for h in resource_hints if isinstance(h, str)]
    if elapsed_s is not None:
        out['budget']['elapsed_s'] = float(elapsed_s)

    if report['status'] in {'failed', 'blocked'} and report.get('code'):
        node = failure_node or report['subgoal_id']
        code = report['code']
        found = False
        for f in out['failures']:
            if f['node'] == node and f['code'] == code:
                f['count'] = int(f['count']) + 1
                found = True
                break
        if not found:
            out['failures'].append({'node': node, 'code': code, 'count': 1})

    validate_progress(out)
    return out
