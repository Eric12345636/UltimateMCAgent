"""Harness custom_flag state for Planner done_when.custom_flag predicates."""
from __future__ import annotations


def _poi_labels(scene):
    labels = set()
    for poi in (scene or {}).get('pois') or []:
        if not isinstance(poi, dict):
            continue
        for key in ('label', 'name', 'poi_key', 'type'):
            v = poi.get(key)
            if isinstance(v, str) and v:
                labels.add(v)
    return labels


def _block_names(scene):
    names = set()
    for b in ((scene or {}).get('candidates') or {}).get('blocks') or []:
        if isinstance(b, dict) and isinstance(b.get('name'), str):
            names.add(b['name'])
    return names


def update_flags(flags, *, scene=None, recent=None, inventory=None):
    """Return a new set of string flags for evaluate_done_when."""
    flags = set(flags or [])
    labels = _poi_labels(scene)
    blocks = _block_names(scene)
    inv = inventory or {}

    if 'oak_log_cluster' in labels or any(n.endswith('_log') for n in blocks):
        flags.add('found_oak_log_cluster')
    if 'stone_cluster' in labels or 'cobblestone' in blocks or 'stone' in blocks:
        flags.add('found_stone_cluster')
    if 'ore_vein' in labels or any('ore' in n for n in blocks):
        flags.add('found_ore_vein')

    for r in recent or []:
        if not r.get('ok'):
            continue
        action = r.get('action')
        item = r.get('item') or ''
        if action == 'place' and item == 'crafting_table':
            flags.add('used_world_crafting_table')
        if action == 'place' and item == 'furnace':
            flags.add('used_world_furnace')
        if action in {'interact', 'window/act', 'craft'}:
            reason = str(r.get('reason') or '')
            if 'crafting_table' in reason or item == 'crafting_table':
                flags.add('used_world_crafting_table')
            if 'furnace' in reason or item == 'furnace':
                flags.add('used_world_furnace')

    # Inventory presence keeps craft-chain flags sticky when useful for deps
    if int(inv.get('crafting_table', 0) or 0) >= 1:
        flags.add('used_world_crafting_table')
    if int(inv.get('furnace', 0) or 0) >= 1:
        flags.add('used_world_furnace')
    return flags
