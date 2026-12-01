"""Lightweight threat grading.

Two rules matter here:

* only ``hostile`` entities count — a cow standing next to the bot is not a threat;
* ``/status.nearest_hostile`` is a free signal (24-block radius, no extra call) and is used
  when entities were not scanned.

The shared ``tripartite`` helper averages *all* entities and therefore misses both points;
we compute the value here and let the scene assembly overwrite ``scene['threat']`` with it
rather than editing the shared layer.
"""
from __future__ import annotations

from . import rules
from .geom import round1


def _nearest_from_status(status):
    raw = (status or {}).get('nearest_hostile')
    if not isinstance(raw, dict):
        return None
    dist = raw.get('dist')
    if not isinstance(dist, (int, float)) or isinstance(dist, bool):
        return None
    return {
        'name': raw.get('name'),
        'entity_id': raw.get('id', raw.get('entity_id')),
        'dist': round1(dist),
    }


def _nearest_from_entities(entities):
    hostiles = [e for e in entities or [] if e.get('type') == 'hostile']
    if not hostiles:
        return None
    best = min(hostiles, key=lambda e: e.get('dist', float('inf')))
    return {
        'name': best.get('name'),
        'entity_id': best.get('entity_id'),
        'dist': round1(best.get('dist', 0.0)),
    }


def compute_threat(status, entities, *, params=rules):
    nearest = _nearest_from_entities(entities) or _nearest_from_status(status)
    if nearest is None:
        return {'level': 'safe', 'nearest': None}

    dist = nearest['dist']
    name = nearest.get('name') or ''
    level = 'safe'
    if dist <= params.RADIUS_DANGER:
        level = 'danger'
    elif name in params.EXPLOSIVE and dist <= params.EXPLOSIVE_WARN:
        level = 'danger' if dist <= params.RADIUS_WARN else 'warn'
    elif name in params.DANGEROUS and dist <= params.RADIUS_WARN:
        level = 'danger'
    elif dist <= params.RADIUS_WARN:
        level = 'warn'
    return {'level': level, 'nearest': nearest}
