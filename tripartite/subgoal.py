"""subgoal/v1 validation and done_when evaluation."""
from __future__ import annotations

INTENTS = frozenset({
    'obtain', 'reach', 'mine', 'defeat', 'survive', 'interact', 'explore', 'wait',
})
PARENT_TYPES = frozenset({'advancement', 'item', 'custom'})
TARGET_KINDS = frozenset({
    'item', 'block', 'pos', 'entity', 'advancement', 'structure', 'recipe', 'procedure',
})
PROCEDURES = frozenset({'smelt_in_furnace', 'sleep_in_bed', 'open_craft_and_take'})
FAIL_WHEN = frozenset({
    'dead', 'timeout', 'no_progress', 'max_actions',
    'unreachable', 'missing_precondition', 'interrupted_severe',
})
DONE_WHEN_KEYS = frozenset({
    'inventory_gte', 'inventory_delta_gte', 'advancement_done', 'at_pos',
    'block_absent', 'entity_absent', 'health_gte', 'food_gte', 'dimension', 'custom_flag',
})
DIMENSIONS = frozenset({'overworld', 'nether', 'the_end'})


class ContractError(ValueError):
    pass


def _finite_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x == x and abs(x) != float('inf')


def _pos3(p):
    return (
        isinstance(p, (list, tuple)) and len(p) == 3
        and all(_finite_num(n) for n in p)
    )


def validate_target(target):
    if not isinstance(target, dict):
        raise ContractError('target must be object')
    kind = target.get('kind')
    if kind not in TARGET_KINDS:
        raise ContractError(f'invalid target.kind: {kind!r}')
    if kind == 'item':
        if not isinstance(target.get('name'), str) or not target['name']:
            raise ContractError('item target needs name')
        c = target.get('count', 1)
        if not isinstance(c, int) or isinstance(c, bool) or c < 1:
            raise ContractError('item count must be int >= 1')
    elif kind == 'block':
        if 'name' not in target and 'names' not in target:
            raise ContractError('block target needs name or names')
        if 'name' in target and (not isinstance(target['name'], str) or not target['name']):
            raise ContractError('block name invalid')
        if 'names' in target:
            names = target['names']
            if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names):
                raise ContractError('block names must be non-empty string list')
    elif kind == 'pos':
        if not _pos3(target.get('pos')):
            raise ContractError('pos target needs pos:[x,y,z]')
        if 'range' in target and (not _finite_num(target['range']) or target['range'] < 0):
            raise ContractError('pos.range must be >= 0')
    elif kind == 'entity':
        if 'name' not in target and 'entity_id' not in target:
            raise ContractError('entity target needs name or entity_id')
        if 'entity_id' in target and not isinstance(target['entity_id'], int):
            raise ContractError('entity_id must be int')
    elif kind == 'advancement':
        if not isinstance(target.get('id'), str) or not target['id']:
            raise ContractError('advancement target needs id')
    elif kind == 'structure':
        if not isinstance(target.get('label'), str) or not target['label']:
            raise ContractError('structure target needs label')
    elif kind == 'recipe':
        if not isinstance(target.get('name'), str) or not target['name']:
            raise ContractError('recipe target needs name')
    elif kind == 'procedure':
        name = target.get('name')
        if name not in PROCEDURES:
            raise ContractError(f'procedure not in whitelist: {name!r}')


def _validate_leaf_pred(pred):
    if not isinstance(pred, dict) or not pred:
        raise ContractError('done_when leaf must be non-empty object')
    keys = set(pred)
    if keys & {'all', 'any'}:
        raise ContractError('nested all/any not allowed inside leaf')
    unknown = keys - DONE_WHEN_KEYS
    if unknown:
        raise ContractError(f'unknown done_when keys: {sorted(unknown)}')
    if 'inventory_gte' in pred:
        inv = pred['inventory_gte']
        if not isinstance(inv, dict) or not inv:
            raise ContractError('inventory_gte must be non-empty object')
        for k, v in inv.items():
            if not isinstance(k, str) or not isinstance(v, int) or isinstance(v, bool) or v < 1:
                raise ContractError('inventory_gte values must be int >= 1')
    if 'inventory_delta_gte' in pred:
        inv = pred['inventory_delta_gte']
        if not isinstance(inv, dict) or not inv:
            raise ContractError('inventory_delta_gte must be non-empty object')
        for k, v in inv.items():
            if not isinstance(k, str) or not isinstance(v, int) or isinstance(v, bool) or v < 1:
                raise ContractError('inventory_delta_gte values must be int >= 1')
    if 'advancement_done' in pred:
        a = pred['advancement_done']
        if isinstance(a, str):
            if not a:
                raise ContractError('advancement_done empty')
        elif isinstance(a, list):
            if not a or not all(isinstance(x, str) and x for x in a):
                raise ContractError('advancement_done list invalid')
        else:
            raise ContractError('advancement_done must be string or list')
    if 'at_pos' in pred:
        ap = pred['at_pos']
        if not isinstance(ap, dict) or not _pos3(ap.get('pos')):
            raise ContractError('at_pos needs pos')
        if 'range' in ap and (not _finite_num(ap['range']) or ap['range'] < 0):
            raise ContractError('at_pos.range invalid')
    if 'block_absent' in pred:
        ba = pred['block_absent']
        if not isinstance(ba, dict) or not _pos3(ba.get('pos')):
            raise ContractError('block_absent needs pos')
    if 'entity_absent' in pred:
        ea = pred['entity_absent']
        if not isinstance(ea, dict) or ('entity_id' not in ea and 'name' not in ea):
            raise ContractError('entity_absent needs entity_id or name')
    if 'health_gte' in pred and not _finite_num(pred['health_gte']):
        raise ContractError('health_gte must be number')
    if 'food_gte' in pred and not _finite_num(pred['food_gte']):
        raise ContractError('food_gte must be number')
    if 'dimension' in pred and pred['dimension'] not in DIMENSIONS:
        raise ContractError(f'invalid dimension: {pred["dimension"]!r}')
    if 'custom_flag' in pred and (not isinstance(pred['custom_flag'], str) or not pred['custom_flag']):
        raise ContractError('custom_flag must be non-empty string')


def validate_done_when(done_when):
    if not isinstance(done_when, dict) or not done_when:
        raise ContractError('done_when required')
    keys = set(done_when)
    if keys == {'all'} or keys == {'any'}:
        branch = 'all' if 'all' in keys else 'any'
        items = done_when[branch]
        if not isinstance(items, list) or not items:
            raise ContractError(f'done_when.{branch} must be non-empty list')
        for item in items:
            validate_done_when(item)
        return
    if 'all' in keys or 'any' in keys:
        raise ContractError('all/any cannot mix with leaf predicates')
    _validate_leaf_pred(done_when)


def validate_subgoal(doc):
    if not isinstance(doc, dict):
        raise ContractError('subgoal must be object')
    if doc.get('schema') != 'subgoal/v1':
        raise ContractError('schema must be subgoal/v1')
    if not isinstance(doc.get('subgoal_id'), str) or not doc['subgoal_id']:
        raise ContractError('subgoal_id required')
    rev = doc.get('rev')
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise ContractError('rev must be int >= 0')
    parent = doc.get('parent')
    if not isinstance(parent, dict) or parent.get('type') not in PARENT_TYPES:
        raise ContractError('parent.type invalid')
    if not isinstance(parent.get('id'), str) or not parent['id']:
        raise ContractError('parent.id required')
    if doc.get('intent') not in INTENTS:
        raise ContractError(f'invalid intent: {doc.get("intent")!r}')
    validate_target(doc.get('target'))
    validate_done_when(doc.get('done_when'))
    fw = doc.get('fail_when')
    if not isinstance(fw, list) or not fw:
        raise ContractError('fail_when must be non-empty list')
    for x in fw:
        if x not in FAIL_WHEN:
            raise ContractError(f'invalid fail_when: {x!r}')
    budget = doc.get('budget')
    if not isinstance(budget, dict):
        raise ContractError('budget required')
    for k in ('timeout_s', 'no_progress_s'):
        if not _finite_num(budget.get(k)) or budget[k] <= 0:
            raise ContractError(f'budget.{k} must be > 0')
    if 'max_actions' in budget:
        ma = budget['max_actions']
        if not isinstance(ma, int) or isinstance(ma, bool) or ma < 1:
            raise ContractError('budget.max_actions must be int >= 1')
    if 'hints' in doc:
        hints = doc['hints']
        if not isinstance(hints, dict):
            raise ContractError('hints must be object')
        for key in ('allowed_actions', 'prefer', 'avoid'):
            if key in hints:
                v = hints[key]
                if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                    raise ContractError(f'hints.{key} must be string list')
        if 'notes' in hints and not isinstance(hints['notes'], str):
            raise ContractError('hints.notes must be string')
    return doc


def _inv_count(inventory, name):
    if not isinstance(inventory, dict):
        return 0
    v = inventory.get(name, 0)
    return int(v) if isinstance(v, int) and not isinstance(v, bool) else 0


def _eval_leaf(pred, state):
    """state keys: inventory, inventory_baseline, advancements, pos, health, food, dim, blocks, entities, flags."""
    if 'inventory_gte' in pred:
        for name, need in pred['inventory_gte'].items():
            if _inv_count(state.get('inventory'), name) < need:
                return False
    if 'inventory_delta_gte' in pred:
        base = state.get('inventory_baseline') or {}
        cur = state.get('inventory') or {}
        for name, need in pred['inventory_delta_gte'].items():
            if _inv_count(cur, name) - _inv_count(base, name) < need:
                return False
    if 'advancement_done' in pred:
        done = set(state.get('advancements') or [])
        a = pred['advancement_done']
        need = [a] if isinstance(a, str) else a
        if not all(x in done for x in need):
            return False
    if 'at_pos' in pred:
        ap = pred['at_pos']
        pos = state.get('pos')
        if not _pos3(pos):
            return False
        rng = ap.get('range', 2)
        t = ap['pos']
        dist2 = (pos[0] - t[0]) ** 2 + (pos[1] - t[1]) ** 2 + (pos[2] - t[2]) ** 2
        if dist2 > float(rng) ** 2:
            return False
    if 'block_absent' in pred:
        ba = pred['block_absent']
        key = tuple(ba['pos'])
        blocks = state.get('blocks') or {}
        cur = blocks.get(key)
        want = ba.get('name')
        if want is None:
            if cur is not None and cur != 'air':
                return False
        else:
            if cur == want:
                return False
    if 'entity_absent' in pred:
        ea = pred['entity_absent']
        ents = state.get('entities') or []
        for e in ents:
            if 'entity_id' in ea and e.get('id') == ea['entity_id']:
                return False
            if 'name' in ea and e.get('name') == ea['name']:
                return False
    if 'health_gte' in pred:
        if not _finite_num(state.get('health')) or state['health'] < pred['health_gte']:
            return False
    if 'food_gte' in pred:
        if not _finite_num(state.get('food')) or state['food'] < pred['food_gte']:
            return False
    if 'dimension' in pred:
        if state.get('dim') != pred['dimension']:
            return False
    if 'custom_flag' in pred:
        flags = state.get('flags') or set()
        if pred['custom_flag'] not in flags:
            return False
    return True


def evaluate_done_when(done_when, state):
    """Return True if done_when is satisfied against harness state dict."""
    validate_done_when(done_when)
    keys = set(done_when)
    if keys == {'all'}:
        return all(evaluate_done_when(x, state) for x in done_when['all'])
    if keys == {'any'}:
        return any(evaluate_done_when(x, state) for x in done_when['any'])
    return _eval_leaf(done_when, state)
