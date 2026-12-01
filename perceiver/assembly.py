"""Assemble a complete ``scene/v1`` document.

The shared ``tripartite`` package is used **read-only** (no contract edits): ``empty_scene``,
``patch_scene`` and ``apply_full_perceive`` do the shape bookkeeping, and the threat value is
overwritten afterwards because the shared helper grades any entity (a cow at 2 blocks would
be ``danger``) while :mod:`perceiver.threat` grades only hostiles.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone

from .config import REPO_ROOT
from .geom import pos3, pos_out

try:  # normal case: run from the repo root, ``tripartite`` is importable
    from tripartite.scene import apply_full_perceive, empty_scene, patch_scene, validate_scene
except ModuleNotFoundError:  # pragma: no cover - only when cwd is not the repo root
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from tripartite.scene import apply_full_perceive, empty_scene, patch_scene, validate_scene


def _now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _self_patch(status, inventory_raw, self_pos, dim):
    held = status.get('held') if isinstance(status.get('held'), dict) else None
    empty_slots = (inventory_raw or {}).get('empty_slots')
    return {
        'pos': pos_out(self_pos),
        'dim': dim,
        'health': status.get('health', 20),
        'food': status.get('food', 20),
        'oxygen': status.get('oxygen', 20),
        'ready': bool(status.get('ready', False)),
        'on_ground': bool(status.get('on_ground', True)),
        'hand': held.get('name') if held else None,
        'empty_slots': int(empty_slots) if isinstance(empty_slots, int) else 36,
    }


def assemble_scene(result, obs, *, prev_scene=None, trigger='new_subgoal'):
    """Merge a :class:`perceiver.builder.PerceiveResult` into a valid ``scene/v1``."""
    status = getattr(obs, 'status', None) or {}
    inventory_raw = getattr(obs, 'inventory_raw', None) or {}
    dim = getattr(obs, 'dim', None) or status.get('dimension') or 'overworld'
    self_pos = getattr(obs, 'self_pos', None) or pos3(status.get('pos')) or (0.0, 64.0, 0.0)

    scene = empty_scene(pos=self_pos, dim=dim)
    scene = patch_scene(scene, status=_self_patch(status, inventory_raw, self_pos, dim),
                        inventory=getattr(obs, 'inventory', {}) or {})
    scene = apply_full_perceive(scene, pois=result.pois, blocks=result.blocks,
                                entities=result.entities, recipes=result.recipes)
    # Our own threat rules (hostile-only + /status fallback); the shared helper is not touched.
    scene['threat'] = result.threat

    known = set((prev_scene or {}).get('memory', {}).get('known_types') or [])
    known.update(getattr(obs, 'discovered', None) or [])
    known.update(b['name'] for b in getattr(obs, 'blocks', []) or [])
    scene['memory'] = {
        'known_types': sorted(known),
        'last_scan': {
            'at': _now_iso(),
            'trigger': trigger,
            'radius': getattr(obs, 'diag', {}).get('radius'),
            'types': len(getattr(obs, 'types_requested', []) or []),
            'blocks': getattr(obs, 'diag', {}).get('blocks_observed'),
            'calls': (getattr(obs, 'diag', {}).get('calls') or {}).get('calls'),
        },
    }
    validate_scene(scene)
    return scene


def scene_digest(scene):
    """Compact, human-readable view used by the CLI (never fed back into the contract)."""
    pois = [
        {
            'id': poi.get('id'),
            'label': poi.get('label'),
            'kind': poi.get('kind'),
            'count': poi.get('count'),
            'dist': poi.get('dist'),
            'anchor': poi.get('anchor'),
            'candidates': len(poi.get('member_ids') or []),
        }
        for poi in scene.get('pois') or []
    ]
    candidates = scene.get('candidates') or {}
    return {
        'rev': scene.get('rev'),
        'updated_at': scene.get('updated_at'),
        'stale': (scene.get('freshness') or {}).get('stale'),
        'self': scene.get('self'),
        'inventory': scene.get('inventory'),
        'threat': scene.get('threat'),
        'pois': pois,
        'candidates': {
            'blocks': len(candidates.get('blocks') or []),
            'entities': len(candidates.get('entities') or []),
            'recipes': len(candidates.get('recipes') or []),
        },
        'memory': {'known_types': len((scene.get('memory') or {}).get('known_types') or [])},
    }
