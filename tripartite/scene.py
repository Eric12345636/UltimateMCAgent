"""scene/v1 validation, empty scene, patch, dirty-refresh triggers."""
from __future__ import annotations

from datetime import datetime, timezone

from .subgoal import ContractError, _finite_num, _pos3

THREAT_LEVELS = frozenset({'safe', 'warn', 'danger'})

# trigger -> {cost, full_perceive?}
DIRTY_TRIGGERS = {
    'action_result': {
        'cost': 'low',
        'full_perceive': False,
        'desc': 'patch self/inventory; light threat; drop dead candidates',
    },
    'new_subgoal': {
        'cost': 'high',
        'full_perceive': True,
        'desc': 'if stale or never full: Perceiver pois + rebuild candidates',
    },
    'find_blocks': {
        'cost': 'medium',
        'full_perceive': False,
        'optional_full': True,
        'desc': 'merge blocks; optional local/full perceive',
    },
    'dimension_change': {
        'cost': 'high',
        'full_perceive': True,
        'desc': 'clear fragile candidates; force full perceive',
    },
    'respawn': {
        'cost': 'high',
        'full_perceive': True,
        'desc': 'clear fragile candidates; force full perceive',
    },
    'teleport': {
        'cost': 'high',
        'full_perceive': True,
        'desc': 'clear fragile candidates; force full perceive',
    },
    'path_not_found': {
        'cost': 'medium',
        'full_perceive': False,
        'optional_full': True,
        'desc': 'mark candidate dead; may re-perceive',
    },
    'blocked': {
        'cost': 'medium',
        'full_perceive': False,
        'optional_full': True,
        'desc': 'mark candidate dead; may re-perceive',
    },
    'no_progress': {
        'cost': 'medium',
        'full_perceive': False,
        'optional_full': True,
        'desc': 'mark candidate dead; may re-perceive',
    },
    'timer_n_actions': {
        'cost': 'medium',
        'full_perceive': True,
        'desc': 'every N state-changing actions: full if needed',
    },
    'timer_seconds': {
        'cost': 'medium',
        'full_perceive': True,
        'desc': 'every T seconds: full if needed',
    },
    'planner_turn': {
        'cost': 'none',
        'full_perceive': False,
        'desc': 'do not run Perceiver; Progress only',
    },
}


def _now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def empty_scene(*, pos=(0.0, 64.0, 0.0), dim='overworld'):
    now = _now_iso()
    return {
        'schema': 'scene/v1',
        'rev': 0,
        'updated_at': now,
        'freshness': {
            'full_perceive_at': None,
            'patch_at': now,
            'stale': True,
        },
        'self': {
            'pos': list(pos),
            'dim': dim,
            'health': 20,
            'food': 20,
            'oxygen': 20,
            'ready': False,
            'on_ground': True,
            'hand': None,
            'empty_slots': 36,
        },
        'inventory': {},
        'threat': {'level': 'safe', 'nearest': None},
        'pois': [],
        'candidates': {'blocks': [], 'entities': [], 'recipes': []},
        'memory': {'known_types': [], 'last_explore': None},
    }


def validate_scene(doc):
    if not isinstance(doc, dict):
        raise ContractError('scene must be object')
    if doc.get('schema') != 'scene/v1':
        raise ContractError('schema must be scene/v1')
    rev = doc.get('rev')
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise ContractError('rev must be int >= 0')
    if not isinstance(doc.get('updated_at'), str) or not doc['updated_at']:
        raise ContractError('updated_at required')
    fr = doc.get('freshness')
    if not isinstance(fr, dict) or not isinstance(fr.get('stale'), bool):
        raise ContractError('freshness.stale required bool')
    self_ = doc.get('self')
    if not isinstance(self_, dict):
        raise ContractError('self required')
    if 'pos' in self_ and not _pos3(self_['pos']):
        raise ContractError('self.pos invalid')
    inv = doc.get('inventory')
    if not isinstance(inv, dict):
        raise ContractError('inventory must be object')
    for k, v in inv.items():
        if not isinstance(k, str) or not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ContractError('inventory values must be int >= 0')
    threat = doc.get('threat')
    if not isinstance(threat, dict) or threat.get('level') not in THREAT_LEVELS:
        raise ContractError('threat.level invalid')
    if not isinstance(doc.get('pois'), list):
        raise ContractError('pois must be list')
    for poi in doc['pois']:
        if not isinstance(poi, dict):
            raise ContractError('poi must be object')
        if 'anchor' in poi and poi['anchor'] is not None and not _pos3(poi['anchor']):
            raise ContractError('poi.anchor invalid')
    cand = doc.get('candidates')
    if not isinstance(cand, dict):
        raise ContractError('candidates required')
    for key in ('blocks', 'entities', 'recipes'):
        if not isinstance(cand.get(key), list):
            raise ContractError(f'candidates.{key} must be list')
    for b in cand['blocks']:
        if not isinstance(b, dict):
            raise ContractError('block candidate must be object')
        if 'pos' in b and not _pos3(b['pos']):
            raise ContractError('block candidate pos invalid')
    for e in cand['entities']:
        if not isinstance(e, dict):
            raise ContractError('entity candidate must be object')
        if 'entity_id' in e and not isinstance(e['entity_id'], int):
            raise ContractError('entity_id must be int')
    if not isinstance(doc.get('memory'), dict):
        raise ContractError('memory must be object')
    return doc


def should_full_perceive(trigger, scene, *, force=False):
    """Whether Harness should run full Perceiver for this trigger."""
    if force:
        return True
    meta = DIRTY_TRIGGERS.get(trigger)
    if meta is None:
        raise ContractError(f'unknown dirty trigger: {trigger!r}')
    if trigger == 'planner_turn':
        return False
    if meta.get('full_perceive'):
        if trigger == 'new_subgoal':
            fr = (scene or {}).get('freshness') or {}
            return bool(fr.get('stale', True) or fr.get('full_perceive_at') is None)
        return True
    return False


def _threat_from_entities(entities, radius_warn=8, radius_danger=3):
    nearest = None
    best = None
    for e in entities or []:
        dist = e.get('dist')
        if not _finite_num(dist):
            continue
        if best is None or dist < best:
            best = dist
            nearest = {
                'name': e.get('name'),
                'entity_id': e.get('entity_id'),
                'dist': dist,
            }
    if best is None:
        return {'level': 'safe', 'nearest': None}
    if best <= radius_danger:
        return {'level': 'danger', 'nearest': nearest}
    if best <= radius_warn:
        return {'level': 'warn', 'nearest': nearest}
    return {'level': 'safe', 'nearest': nearest}


def patch_scene(scene, *, status=None, inventory=None, entities=None,
                remove_block_positions=None, mark_entity_dead=None, now=None):
    """Lightweight per-step patch. Returns new scene dict (shallow-copied structure)."""
    validate_scene(scene)
    out = {
        **scene,
        'self': dict(scene['self']),
        'inventory': dict(scene['inventory']),
        'threat': dict(scene['threat']),
        'pois': list(scene['pois']),
        'candidates': {
            'blocks': [dict(b) for b in scene['candidates']['blocks']],
            'entities': [dict(e) for e in scene['candidates']['entities']],
            'recipes': [dict(r) for r in scene['candidates']['recipes']],
        },
        'memory': dict(scene['memory']),
        'freshness': dict(scene['freshness']),
    }
    ts = now or _now_iso()
    out['rev'] = int(scene['rev']) + 1
    out['updated_at'] = ts
    out['freshness']['patch_at'] = ts

    if status:
        for k in (
            'pos', 'dim', 'health', 'food', 'oxygen', 'ready', 'on_ground',
            'hand', 'empty_slots', 'in_water', 'submerged', 'jumping',
            'time_of_day', 'is_day', 'raining', 'thundering', 'nearest_hostile',
        ):
            if k in status and status[k] is not None:
                out['self'][k] = status[k]
    if inventory is not None:
        if not isinstance(inventory, dict):
            raise ContractError('inventory patch must be object')
        out['inventory'] = {k: int(v) for k, v in inventory.items()
                            if isinstance(k, str) and isinstance(v, int) and not isinstance(v, bool) and v >= 0}

    if remove_block_positions:
        dead = {tuple(p) for p in remove_block_positions if _pos3(p)}
        out['candidates']['blocks'] = [
            b for b in out['candidates']['blocks']
            if not (b.get('pos') and tuple(b['pos']) in dead)
        ]

    if mark_entity_dead is not None:
        eid = mark_entity_dead
        out['candidates']['entities'] = [
            e for e in out['candidates']['entities']
            if e.get('entity_id') != eid
        ]

    if entities is not None:
        out['threat'] = _threat_from_entities(entities)

    validate_scene(out)
    return out


def apply_full_perceive(scene, *, pois=None, blocks=None, entities=None, recipes=None, now=None):
    """Replace structure-level fields after Perceiver run."""
    validate_scene(scene)
    ts = now or _now_iso()
    out = patch_scene(scene, now=ts)
    # patch_scene already bumped rev; bump once more for full perceive semantics
    out['rev'] = int(out['rev'])  # already +1
    out['freshness']['full_perceive_at'] = ts
    out['freshness']['stale'] = False
    if pois is not None:
        out['pois'] = list(pois)
    if blocks is not None:
        out['candidates']['blocks'] = [dict(b) for b in blocks]
    if entities is not None:
        out['candidates']['entities'] = [dict(e) for e in entities]
        out['threat'] = _threat_from_entities(entities)
    if recipes is not None:
        out['candidates']['recipes'] = [dict(r) for r in recipes]
    # memory known_types from block names
    types = set(out['memory'].get('known_types') or [])
    for b in out['candidates']['blocks']:
        if isinstance(b.get('name'), str):
            types.add(b['name'])
    out['memory'] = dict(out['memory'])
    out['memory']['known_types'] = sorted(types)
    validate_scene(out)
    return out


def cluster_blocks_to_pois(blocks, *, dist=3.0, kind='resource_cluster'):
    """Rule-based Perceiver v0: cluster same-name blocks into POIs (connected by Chebyshev-ish radius)."""
    remaining = [dict(b) for b in blocks if isinstance(b, dict) and _pos3(b.get('pos')) and b.get('name')]
    pois = []
    idx = 0
    while remaining:
        seed = remaining.pop(0)
        name = seed['name']
        group = [seed]
        changed = True
        while changed:
            changed = False
            still = []
            for b in remaining:
                if b['name'] != name:
                    still.append(b)
                    continue
                if any(
                    max(abs(b['pos'][i] - g['pos'][i]) for i in range(3)) <= dist
                    for g in group
                ):
                    group.append(b)
                    changed = True
                else:
                    still.append(b)
            remaining = still
        ax = sum(g['pos'][0] for g in group) / len(group)
        ay = sum(g['pos'][1] for g in group) / len(group)
        az = sum(g['pos'][2] for g in group) / len(group)
        label = f'{name}_cluster' if len(group) > 1 else name
        pois.append({
            'id': f'poi_{idx}',
            'kind': kind,
            'label': label,
            'items': [name],
            'anchor': [ax, ay, az],
            'dist': group[0].get('dist'),
            'confidence': 1.0,
            'source': 'perceive_from_api',
            'member_ids': [g.get('id') for g in group if g.get('id')],
        })
        idx += 1
    return pois
