"""Actor output scheme A: absolute API JSON + candidate grounding."""
from __future__ import annotations

import math

from .subgoal import ContractError, _finite_num, _pos3
from .scene import validate_scene

# Aligned with teaching-pack harness mcagent.api (+ observe helpers).
OBSERVE = frozenset({'status', 'inventory', 'events'})
QUERY_POST = frozenset({
    'find_blocks', 'get_block', 'get_entities', 'advancements', 'window/view',
})
ACTIONS = frozenset({
    'move_to', 'dig', 'place', 'interact', 'use_item', 'attack',
    'shoot', 'craft', 'window/act', 'equip', 'posture',
    'dismount', 'drop', 'chat', 'stop', 'connect', 'disconnect',
    'control', 'look',
})
HARNESS_LOCAL = frozenset({'wait'})
ALLOWED_ACTIONS = OBSERVE | QUERY_POST | ACTIONS | HARNESS_LOCAL
ADMIN_BLOCKED = frozenset({'connect', 'disconnect', 'chat', 'stop'})
_CONTROL_KEYS = frozenset({
    'forward', 'back', 'left', 'right', 'jump', 'sneak', 'sprint', 'hit',
})

POS_EPS = 1e-6


def _pos_in_candidates(pos, blocks, *, eps=POS_EPS):
    for b in blocks or []:
        bp = b.get('pos')
        if not _pos3(bp):
            continue
        if all(abs(float(pos[i]) - float(bp[i])) <= eps for i in range(3)):
            return True
    return False


def _entity_in_candidates(entity_id, entities):
    for e in entities or []:
        if e.get('entity_id') == entity_id or e.get('id') == entity_id:
            return True
    return False


def validate_action_shape(name, args):
    if name not in ALLOWED_ACTIONS:
        raise ContractError(f'unsupported action: {name}')
    if not isinstance(args, dict):
        raise ContractError('args must be object')
    if name == 'chat' and str(args.get('message', '')).lstrip().startswith('/'):
        raise ContractError('server commands are forbidden')
    if name == 'wait':
        n = args.get('seconds', 1)
        if not _finite_num(n) or not 0 <= n <= 10:
            raise ContractError('wait.seconds must be finite within [0,10]')
    if 'pos' in args and not _pos3(args['pos']):
        raise ContractError('pos must be three finite coordinates')
    for k in ('x', 'y', 'z'):
        if k in args and not _finite_num(args[k]):
            raise ContractError(f'{k} must be finite')
    if name in {'attack', 'shoot'} and 'entity_id' in args and not isinstance(args['entity_id'], int):
        raise ContractError('entity_id must be an integer')
    if name == 'window/act' and not isinstance(args.get('ops'), list):
        raise ContractError('window/act requires ops[]')
    if name == 'control':
        # wait:false 松开全部键时可不带方向；否则至少要有键或 hit
        if args.get('wait') is False and not any(k in args for k in _CONTROL_KEYS):
            return
        if not any(k in args for k in _CONTROL_KEYS):
            raise ContractError('control requires a movement key or hit')
        if 'ms' in args and (not _finite_num(args['ms']) or not 50 <= float(args['ms']) <= 3000):
            raise ContractError('control.ms must be within [50,3000]')
    if name == 'look':
        has_angles = 'yaw' in args or 'pitch' in args
        has_xyz = all(k in args for k in ('x', 'y', 'z'))
        has_ent = 'entity_id' in args
        if not (has_angles or has_xyz or has_ent or 'pos' in args):
            raise ContractError('look requires yaw/pitch, xyz/pos, or entity_id')


def validate_actor_action(
    decision,
    scene=None,
    *,
    observe_allowlist=None,
    allow_admin=False,
    require_scene_for_grounded=True,
):
    """
    Validate scheme-A decision.
    If args contain pos/entity_id, they must appear in scene.candidates
    or in observe_allowlist (list of {pos:[]} / {entity_id:int} from this step).
    """
    if not isinstance(decision, dict):
        raise ContractError('decision must be object')
    extra = set(decision) - {'reason', 'action', 'args'}
    if extra:
        raise ContractError(f'unexpected decision fields: {sorted(extra)}')
    if 'reason' not in decision or not isinstance(decision['reason'], str):
        raise ContractError('reason must be string')
    if len(decision['reason']) > 400:
        raise ContractError('reason too long')
    action = decision.get('action')
    if not isinstance(action, str) or not action:
        raise ContractError('action required')
    args = decision.get('args', {})
    if args is None:
        args = {}
    validate_action_shape(action, args)
    if not allow_admin and action in ADMIN_BLOCKED:
        raise ContractError(f'administrative action not delegated to Actor: {action}')

    needs_ground = 'pos' in args or 'entity_id' in args
    if needs_ground:
        allow = list(observe_allowlist or [])
        ok_pos = False
        ok_ent = False
        if 'pos' in args:
            if any(_pos3(a.get('pos')) and all(
                abs(float(args['pos'][i]) - float(a['pos'][i])) <= POS_EPS for i in range(3)
            ) for a in allow if isinstance(a, dict)):
                ok_pos = True
            elif scene is not None:
                validate_scene(scene)
                ok_pos = _pos_in_candidates(args['pos'], scene['candidates']['blocks'])
                # move_to may also target entity-adjacent; allow block candidates only for dig/place/etc.
                # Also allow move_to to any candidate block pos or explicit allowlist.
            if not ok_pos:
                raise ContractError('pos not in scene candidates or observe_allowlist')
        if 'entity_id' in args:
            eid = args['entity_id']
            if any(isinstance(a, dict) and a.get('entity_id') == eid for a in allow):
                ok_ent = True
            elif scene is not None:
                validate_scene(scene)
                ok_ent = _entity_in_candidates(eid, scene['candidates']['entities'])
            if not ok_ent:
                raise ContractError('entity_id not in scene candidates or observe_allowlist')
    elif require_scene_for_grounded and scene is not None:
        validate_scene(scene)

    return {'reason': decision['reason'][:400], 'action': action, 'args': args}


def candidate_distance(pos_a, pos_b):
    if not (_pos3(pos_a) and _pos3(pos_b)):
        return math.inf
    return math.sqrt(sum((float(pos_a[i]) - float(pos_b[i])) ** 2 for i in range(3)))
