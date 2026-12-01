"""Pure scene-building core: observations in, ``scene/v1`` parts out.

No network, no clock besides diagnostics, no global state — same input always produces the
same output, which is what makes the whole thing testable without a server.

Pipeline: cluster blocks per name -> score/link components into POIs -> stable POI ids ->
candidates (anchor of every POI first, then nearest members) -> recipes -> threat.
"""
from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field

from . import rules
from .cluster import cluster_blocks
from .config import Settings
from .geom import pos_key, pos_out, pos3, round1
from .recipes import feasibility
from .threat import compute_threat


@dataclass
class PerceiveResult:
    pois: list
    blocks: list
    entities: list
    recipes: list
    threat: dict
    diag: dict = field(default_factory=dict)

    def as_update(self):
        """Keyword arguments for ``tripartite.scene.apply_full_perceive``."""
        return {'pois': self.pois, 'blocks': self.blocks,
                'entities': self.entities, 'recipes': self.recipes}


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _attach_member_ids(pairs, member_ids):
    for poi, _component in pairs:
        poi['member_ids'] = list(member_ids.get(poi['id'], []))


def _make_poi(component, dim):
    anchor = component.nearest
    x, y, z = pos_key(anchor['pos'])
    return {
        'id': None,
        'kind': rules.poi_kind(component.family),
        'label': rules.poi_label(component.family, component.name),
        'items': [component.name],
        'anchor': pos_out(anchor['pos']),
        'dist': round1(component.min_dist),
        'confidence': 1.0,
        'source': 'perceive_from_api',
        'count': len(component),
        'member_ids': [],
        'poi_key': f'{dim}|{component.name}|{x},{y},{z}',
    }


def _assign_poi_ids(pois, prev_scene):
    """Keep ids stable across runs by matching ``poi_key`` against the previous scene."""
    previous = {}
    for old in (prev_scene or {}).get('pois') or []:
        if not isinstance(old, dict):
            continue
        key = old.get('poi_key') or f"{old.get('label')}|{old.get('anchor')}"
        if key and key not in previous:
            previous[key] = old.get('id')

    used = set()
    for poi in pois:
        old_id = previous.get(poi['poi_key'])
        if old_id:
            poi['id'] = old_id
            used.add(old_id)

    next_index = 0
    for poi in pois:
        if poi.get('id'):
            continue
        while f'poi_{next_index}' in used:
            next_index += 1
        poi['id'] = f'poi_{next_index}'
        used.add(poi['id'])
        next_index += 1


def _select_components(components, cap):
    """Rank by ``dist - family bonus`` and keep the list diverse via per-family caps."""
    scored = []
    for component in components:
        bonus = rules.FAMILY_BONUS.get(component.family, 0.0)
        anchor = component.nearest
        scored.append((component.min_dist - bonus, component.min_dist, component.name,
                       pos_key(anchor['pos']), component))
    scored.sort(key=lambda row: row[:4])

    selected = []
    per_family = defaultdict(int)
    for _score, _dist, _name, _key, component in scored:
        if len(selected) >= cap:
            break
        limit = rules.FAMILY_MAX_POIS.get(component.family, rules.DEFAULT_MAX_POIS)
        if per_family[component.family] >= limit:
            continue
        per_family[component.family] += 1
        selected.append(component)

    # Fallback fill: if the per-family caps left slots unused (common in a pure forest),
    # take the next best components regardless of family instead of returning a short list.
    if len(selected) < cap:
        chosen = {(component.name, pos_key(component.nearest['pos'])) for component in selected}
        for _score, _dist, _name, _key, component in scored:
            if len(selected) >= cap:
                break
            identity = (component.name, pos_key(component.nearest['pos']))
            if identity in chosen:
                continue
            selected.append(component)
            chosen.add(identity)
    return selected


def _meaningful_properties(properties):
    """Drop block-state noise such as ``{"snowy": false}`` but keep ``{"age": 3}``."""
    if not isinstance(properties, dict) or not properties:
        return None
    kept = {}
    for key, value in properties.items():
        if value is None or value is False:
            continue
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
            continue
        if isinstance(value, str) and value.lower() in ('none', 'false'):
            continue
        kept[key] = value
    return kept or None


def _make_candidates(pairs, settings):
    """Anchor of every POI first, then a round-robin by distance so no early POI starves the rest."""
    total_cap = settings.cap_blocks
    per_poi = settings.cap_per_poi
    seen = set()
    order = []

    # Pass 1: every selected POI contributes its anchor, so a POI is never dangling.
    for poi, component in pairs:
        anchor = component.nearest
        key = pos_key(anchor['pos'])
        if key in seen:
            continue
        seen.add(key)
        order.append((poi['id'], anchor))

    # Pass 2: round-robin over POIs (nearest member first within each POI).
    queues = [(poi['id'], component.blocks[:per_poi]) for poi, component in pairs]
    for rank in range(per_poi):
        if len(order) >= total_cap:
            break
        for poi_id, members in queues:
            if len(order) >= total_cap:
                break
            if rank >= len(members):
                continue
            block = members[rank]
            key = pos_key(block['pos'])
            if key in seen:
                continue
            seen.add(key)
            order.append((poi_id, block))

    order.sort(key=lambda item: (item[1]['dist'], item[1]['pos'][1],
                                 item[1]['pos'][0], item[1]['pos'][2]))
    blocks, member_ids = [], defaultdict(list)
    for index, (poi_id, block) in enumerate(order):
        block_id = f'b{index}'
        row = {
            'id': block_id,
            'name': block['name'],
            'pos': pos_out(block['pos']),
            'dist': round1(block['dist']),
            'poi': poi_id,
        }
        properties = _meaningful_properties(block.get('properties'))
        if properties:
            row['properties'] = properties
        blocks.append(row)
        member_ids[poi_id].append(block_id)
    return blocks, member_ids


def _make_entities(entities, cap):
    rows = []
    for entity in sorted(entities or [], key=lambda e: (e.get('dist', 0.0), e.get('name') or '')):
        pos = pos3(entity.get('pos'))
        if pos is None:
            continue
        row = {
            'name': entity.get('name'),
            'type': entity.get('type'),
            'pos': pos_out(pos),
            'dist': round1(entity.get('dist', 0.0)),
        }
        if isinstance(entity.get('entity_id'), int):
            row['entity_id'] = entity['entity_id']
        if entity.get('health') is not None:
            row['health'] = entity['health']
        if entity.get('item'):
            row['item'] = entity['item']
        rows.append(row)
        if len(rows) >= cap:
            break
    return rows


def build_scene_update(obs, *, prev_scene=None, settings=None):
    """Turn one observation bundle into ``pois`` / ``candidates`` / ``threat``."""
    started = time.perf_counter()
    settings = settings or Settings()
    dim = _get(obs, 'dim') or ((_get(obs, 'status') or {}).get('dimension')) or 'overworld'
    inventory = _get(obs, 'inventory') or {}
    status = _get(obs, 'status') or {}

    blocks_in = [b for b in (_get(obs, 'blocks') or []) if pos3(b.get('pos'))]
    # Blocks of non-POI families (leaves, flowers, grass carpets...) can never reach the
    # scene, so they are dropped before clustering — that is where most of the volume is.
    blocks_used = [b for b in blocks_in
                   if rules.poi_enabled(rules.family_of(b['name']), b['name'])]
    components = cluster_blocks(blocks_used)
    poi_components = [c for c in components
                      if rules.poi_enabled(c.family, c.name)
                      and len(c) >= rules.poi_min_count(c.family)]

    selected = _select_components(poi_components, settings.cap_pois)
    pois = [_make_poi(component, dim) for component in selected]
    _assign_poi_ids(pois, prev_scene)

    pairs = list(zip(pois, selected))
    blocks_out, member_ids = _make_candidates(pairs, settings)
    _attach_member_ids(pairs, member_ids)

    entities_out = _make_entities(_get(obs, 'entities'), settings.cap_entities)
    recipes_out = feasibility(inventory, cap=settings.cap_recipes)
    threat = compute_threat(status, entities_out)

    family_counts = defaultdict(int)
    for component in components:
        family_counts[component.family] += 1

    self_pos = pos3(_get(obs, 'self_pos') or status.get('pos'))
    diag = {
        'dim': dim,
        'self_pos': pos_out(self_pos) if self_pos else None,
        'blocks_observed': len(blocks_in),
        'blocks_used': len(blocks_used),
        'components': len(components),
        'components_by_family': dict(sorted(family_counts.items())),
        'pois_available': len(poi_components),
        'pois_selected': len(pois),
        'pois_truncated': max(0, len(poi_components) - len(pois)),
        'candidates_blocks': len(blocks_out),
        'candidates_entities': len(entities_out),
        'recipes': len(recipes_out),
        'inventory_items': len(inventory),
        'threat': threat['level'],
        'build_ms': round((time.perf_counter() - started) * 1000.0, 2),
    }
    return PerceiveResult(pois=pois, blocks=blocks_out, entities=entities_out,
                          recipes=recipes_out, threat=threat, diag=diag)
