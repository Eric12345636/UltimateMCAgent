"""Observation gathering and normalisation.

Live scan = one summary census (the only way to *enumerate* block names) plus one exact
typed query per block name.  Measured API behaviour that shapes this design:

* a single-type ``find_blocks`` is exact and limited only by ``limit`` (no upper bound),
  result rows arrive sorted by distance;
* two types in one call are still exact, **three or more are silently truncated** (the
  server stops scanning at ~2k rows), so we never batch more than one type;
* the summary census caps ``scanned`` at 4000 exposed blocks, i.e. it is only complete for
  a radius of about 24 — hence the separate ``discover_radius``;
* results are deterministic run to run.

``find_blocks`` returns ``result.blocks`` as a **list** for typed queries and as a **dict**
(name -> {count, nearest, dist}) for the census; both shapes are normalised here.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import rules
from .config import Settings
from .geom import dist3, pos3, pos_key, round1


@dataclass
class ObsBundle:
    status: dict = field(default_factory=dict)
    inventory: dict = field(default_factory=dict)
    inventory_raw: dict = field(default_factory=dict)
    summary: dict = field(default_factory=dict)
    blocks: list = field(default_factory=list)
    entities: list = field(default_factory=list)
    discovered: list = field(default_factory=list)
    dim: str = 'overworld'
    self_pos: tuple = None
    types_requested: list = field(default_factory=list)
    types_failed: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    diag: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- normalisation
def inventory_counts(inventory_result):
    """Flatten ``/inventory`` into ``{item: count}`` (items + armour + offhand)."""
    counts = Counter()
    result = inventory_result or {}
    for item in result.get('items') or []:
        name, count = item.get('name'), item.get('count')
        if isinstance(name, str) and isinstance(count, int) and not isinstance(count, bool):
            counts[name] += count
    for item in (result.get('armor') or {}).values():
        if isinstance(item, dict) and isinstance(item.get('name'), str):
            counts[item['name']] += int(item.get('count') or 1)
    offhand = result.get('offhand')
    if isinstance(offhand, dict) and isinstance(offhand.get('name'), str):
        counts[offhand['name']] += int(offhand.get('count') or 1)
    return dict(sorted(counts.items()))


def normalize_blocks(result, self_pos):
    """Typed ``find_blocks`` payload -> flat, de-duplicated, distance-recomputed rows."""
    rows = (result or {}).get('blocks')
    if not isinstance(rows, list):
        return []
    blocks, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get('name')
        pos = pos3(row.get('pos'))
        if not isinstance(name, str) or not name or pos is None:
            continue
        key = (name, pos_key(pos))
        if key in seen:
            continue
        seen.add(key)
        dist = dist3(self_pos, pos) if self_pos else row.get('dist')
        if not isinstance(dist, (int, float)):
            continue
        block = {'name': name, 'pos': pos, 'dist': round1(dist)}
        properties = row.get('properties')
        if isinstance(properties, dict) and properties:
            block['properties'] = properties
        blocks.append(block)
    return blocks


def normalize_entities(result, self_pos):
    rows = (result or {}).get('entities')
    if not isinstance(rows, list):
        return []
    entities, seen = [], set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        pos = pos3(row.get('pos'))
        name = row.get('name')
        if pos is None or not isinstance(name, str) or not name:
            continue
        entity_id = row.get('id', row.get('entity_id'))
        key = (entity_id, pos_key(pos))
        if key in seen:
            continue
        seen.add(key)
        dist = dist3(self_pos, pos) if self_pos else row.get('dist')
        if not isinstance(dist, (int, float)):
            continue
        entity = {
            'entity_id': entity_id if isinstance(entity_id, int) else None,
            'name': name,
            'type': row.get('type') or 'other',
            'pos': pos,
            'dist': round1(dist),
        }
        if isinstance(row.get('health'), (int, float)):
            entity['health'] = row['health']
        if row.get('item'):
            entity['item'] = row['item']
        entities.append(entity)
    return entities


def discovered_types(summary_result):
    blocks = (summary_result or {}).get('blocks')
    if not isinstance(blocks, dict):
        return []
    return sorted(name for name in blocks if isinstance(name, str))


# --------------------------------------------------------------------------- live scan
def full_scan(api, settings=None, *, summary=None):
    """Gather a complete observation bundle for the current position."""
    settings = settings or Settings()
    status = api.status() or {}
    inventory_raw = api.inventory() or {}
    self_pos = pos3(status.get('pos'))

    discover_radius = min(settings.radius, settings.discover_radius)
    if summary is None:
        summary = api.find_blocks(radius=discover_radius) or {}

    discovered = discovered_types(summary)
    # Only POI-capable names are worth an exact position query; foliage / grass / flowers are
    # discovered (they go to ``memory.known_types``) but never reach the scene, so querying
    # their thousands of positions would be pure waste.
    types = [name for name in discovered if rules.poi_enabled(rules.family_of(name), name)]
    dim = status.get('dimension') or 'overworld'
    if settings.include_allowlist:
        known = set(types) | set(discovered)
        types = types + [name for name in rules.allowlist_for(dim) if name not in known]

    blocks = []
    types_failed, errors = [], []
    for name in types:
        try:
            result = api.find_blocks([name], radius=settings.radius, limit=settings.block_limit)
        except Exception as exc:  # one bad type must not abort the scan
            code = getattr(exc, 'code', 'error')
            types_failed.append(name)
            errors.append({'type': name, 'code': code, 'message': str(exc)})
            continue
        blocks.extend(normalize_blocks(result, self_pos))

    try:
        entity_result = api.get_entities(radius=settings.entity_scan_radius(),
                                         types=list(rules.ENTITY_CATEGORIES))
    except Exception as exc:
        entity_result = {}
        errors.append({'type': '<entities>', 'code': getattr(exc, 'code', 'error'), 'message': str(exc)})
    entities = normalize_entities(entity_result, self_pos)

    blocks.sort(key=lambda b: (b['dist'], b['pos'][1], b['pos'][0], b['pos'][2]))
    entities.sort(key=lambda e: (e['dist'], e['name']))
    inventory = inventory_counts(inventory_raw)

    summary_scanned = (summary or {}).get('scanned')
    bundle = ObsBundle(
        status=status,
        inventory=inventory,
        inventory_raw=inventory_raw,
        summary=summary,
        blocks=blocks,
        entities=entities,
        discovered=discovered,
        dim=dim,
        self_pos=self_pos,
        types_requested=types,
        types_failed=types_failed,
        errors=errors,
    )
    hits = Counter(b['name'] for b in blocks)
    bundle.diag = {
        'radius': settings.radius,
        'discover_radius': discover_radius,
        'summary_scanned': summary_scanned,
        'summary_types': len(discovered),
        'types_requested': len(types),
        'types_skipped_non_poi': len(discovered) - len([n for n in discovered
                                                        if rules.poi_enabled(rules.family_of(n), n)]),
        'types_with_hits': len(hits),
        'types_failed': len(types_failed),
        'blocks_observed': len(blocks),
        'blocks_by_name_top': dict(hits.most_common(10)),
        'entities': len(entities),
        'calls': api.stats.as_dict() if hasattr(api, 'stats') else None,
        'errors': errors[:20],
    }
    return bundle


# --------------------------------------------------------------------------- offline replay
def bundle_from_snapshot(path, *, settings=None):
    """Load a captured snapshot (see ``perceiver.outputs.snapshot.json``) or a bundle JSON."""
    settings = settings or Settings()
    doc = json.loads(Path(path).read_text(encoding='utf-8'))
    if 'raw_obs' in doc:
        doc = doc['raw_obs']
    status = doc.get('status') or {}
    self_pos = pos3(status.get('pos'))
    blocks = normalize_blocks({'blocks': doc.get('blocks') or []}, self_pos)
    entities = normalize_entities({'entities': doc.get('entities') or []}, self_pos)
    inventory_raw = doc.get('inventory_raw') or {}
    inventory = doc.get('inventory')
    if not isinstance(inventory, dict) or not all(isinstance(v, int) for v in inventory.values()):
        inventory = inventory_counts({'items': [{'name': k, 'count': v} for k, v in (inventory or {}).items()]})
    summary = doc.get('summary') or {}
    if 'types_requested' in doc:
        types = list(doc['types_requested'])
    else:
        types = discovered_types(summary)
    bundle = ObsBundle(
        status=status, inventory=inventory, inventory_raw=inventory_raw, summary=summary,
        blocks=blocks, entities=entities, dim=status.get('dimension') or 'overworld',
        self_pos=self_pos, types_requested=types,
        discovered=sorted(set(discovered_types(summary)) | {b['name'] for b in blocks}),
    )
    hits = Counter(b['name'] for b in blocks)
    bundle.diag = {
        'source': str(path),
        'radius': doc.get('radius'),
        'types_requested': len(types),
        'types_with_hits': len(hits),
        'blocks_observed': len(blocks),
        'blocks_by_name_top': dict(hits.most_common(10)),
        'entities': len(entities),
        'captured_scan_ms': doc.get('scan_ms'),
    }
    return bundle
