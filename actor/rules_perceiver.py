"""规则 Perceiver v0：方块列表 → pois + candidates。"""
from __future__ import annotations

from tripartite.scene import (
    apply_full_perceive,
    cluster_blocks_to_pois,
    empty_scene,
    patch_scene,
)


def _recipes_from_inventory(inv):
    inv = inv or {}
    logs = int(inv.get('oak_log', 0))
    planks = int(inv.get('oak_planks', 0))
    sticks = int(inv.get('stick', 0))
    cobble = int(inv.get('cobblestone', 0))
    return [
        {
            'id': 'r0', 'item': 'oak_planks', 'feasible': logs >= 1,
            **({'missing': ['oak_log']} if logs < 1 else {}),
        },
        {
            'id': 'r1', 'item': 'crafting_table', 'feasible': planks >= 4,
            **({'missing': ['oak_planks']} if planks < 4 else {}),
        },
        {
            'id': 'r2', 'item': 'stick', 'feasible': planks >= 2,
            **({'missing': ['oak_planks']} if planks < 2 else {}),
        },
        {
            'id': 'r3', 'item': 'wooden_pickaxe',
            'feasible': planks >= 3 and sticks >= 2,
            **({'missing': ['oak_planks', 'stick']} if not (planks >= 3 and sticks >= 2) else {}),
        },
        {
            'id': 'r4', 'item': 'stone_pickaxe',
            'feasible': cobble >= 3 and sticks >= 2,
            **({'missing': ['cobblestone', 'stick']} if not (cobble >= 3 and sticks >= 2) else {}),
        },
        {
            'id': 'r5', 'item': 'furnace',
            'feasible': cobble >= 8,
            **({'missing': ['cobblestone']} if cobble < 8 else {}),
        },
        {
            'id': 'r6', 'item': 'iron_pickaxe',
            'feasible': int(inv.get('iron_ingot', 0)) >= 3 and sticks >= 2,
            **({'missing': ['iron_ingot', 'stick']}
               if not (int(inv.get('iron_ingot', 0)) >= 3 and sticks >= 2) else {}),
        },
        {
            'id': 'r7', 'item': 'iron_sword',
            'feasible': int(inv.get('iron_ingot', 0)) >= 2 and sticks >= 1,
            **({'missing': ['iron_ingot', 'stick']}
               if not (int(inv.get('iron_ingot', 0)) >= 2 and sticks >= 1) else {}),
        },
        {
            'id': 'r8', 'item': 'iron_shovel',
            'feasible': int(inv.get('iron_ingot', 0)) >= 1 and sticks >= 2,
            **({'missing': ['iron_ingot', 'stick']}
               if not (int(inv.get('iron_ingot', 0)) >= 1 and sticks >= 2) else {}),
        },
        {
            'id': 'r9', 'item': 'iron_axe',
            'feasible': int(inv.get('iron_ingot', 0)) >= 3 and sticks >= 2,
            **({'missing': ['iron_ingot', 'stick']}
               if not (int(inv.get('iron_ingot', 0)) >= 3 and sticks >= 2) else {}),
        },
        {
            'id': 'r10', 'item': 'iron_boots',
            'feasible': int(inv.get('iron_ingot', 0)) >= 4,
            **({'missing': ['iron_ingot']} if int(inv.get('iron_ingot', 0)) < 4 else {}),
        },
        {
            'id': 'r11', 'item': 'iron_helmet',
            'feasible': int(inv.get('iron_ingot', 0)) >= 5,
            **({'missing': ['iron_ingot']} if int(inv.get('iron_ingot', 0)) < 5 else {}),
        },
        {
            'id': 'r12', 'item': 'iron_leggings',
            'feasible': int(inv.get('iron_ingot', 0)) >= 7,
            **({'missing': ['iron_ingot']} if int(inv.get('iron_ingot', 0)) < 7 else {}),
        },
        {
            'id': 'r13', 'item': 'iron_chestplate',
            'feasible': int(inv.get('iron_ingot', 0)) >= 8,
            **({'missing': ['iron_ingot']} if int(inv.get('iron_ingot', 0)) < 8 else {}),
        },
        {
            'id': 'r14', 'item': 'bucket',
            'feasible': int(inv.get('iron_ingot', 0)) >= 3,
            **({'missing': ['iron_ingot']} if int(inv.get('iron_ingot', 0)) < 3 else {}),
        },
        {
            'id': 'r15', 'item': 'flint_and_steel',
            # mock：单燧石可合成；有铁锭时配方仍可行
            'feasible': int(inv.get('flint', 0)) >= 1,
            **({'missing': ['flint']} if int(inv.get('flint', 0)) < 1 else {}),
        },
    ]


def build_candidates(blocks, inventory):
    cands = []
    for i, b in enumerate(blocks or []):
        if not isinstance(b, dict) or 'pos' not in b:
            continue
        cands.append({
            'id': f'b{i}',
            'name': b.get('name'),
            'pos': list(b['pos']),
            'dist': b.get('dist'),
        })
    pois = cluster_blocks_to_pois(cands, dist=2.0)
    poi_by_name = {}
    for p in pois:
        for item in p.get('items') or []:
            poi_by_name.setdefault(item, p['id'])
    for b in cands:
        b['poi'] = poi_by_name.get(b.get('name'))
    return pois, cands, _recipes_from_inventory(inventory)


def _fetch_hostiles(world, *, radius=32):
    """拉敌对实体；status.nearest_hostile 作兜底，避免 get_entities 空窗。"""
    entities = []
    list_ents = getattr(world, 'list_entities', None)
    if callable(list_ents):
        try:
            hostiles = list_ents(radius=radius, types=['hostile'])
        except Exception:
            hostiles = []
        entities = [
            {
                'id': f'e{i}',
                'name': h.get('name'),
                'type': h.get('type') or 'hostile',
                'pos': list(h['pos']),
                'dist': h.get('dist'),
                'entity_id': h.get('id'),
            }
            for i, h in enumerate(hostiles)
            if h.get('pos')
        ]
    status = getattr(world, '_status', None) or {}
    nh = status.get('nearest_hostile') if isinstance(status, dict) else None
    if not nh and hasattr(world, 'nearest_hostile'):
        nh = world.nearest_hostile
    if isinstance(nh, dict) and nh.get('pos') is None and nh.get('id') is not None:
        # status 常只有 id/name/dist，无 pos 时仍记 type 供威胁等级
        pass
    if isinstance(nh, dict) and nh.get('pos'):
        eid = nh.get('id')
        if not any(e.get('entity_id') == eid for e in entities):
            entities.append({
                'id': f'e{len(entities)}',
                'name': nh.get('name'),
                'type': 'hostile',
                'pos': list(nh['pos']),
                'dist': nh.get('dist'),
                'entity_id': eid,
            })
    return entities


def full_perceive(world, scene=None):
    status = world.snapshot_status()
    inv = world.snapshot_inventory()
    # 尽量多拿资源类方块；API 无 types 时走摘要
    try:
        blocks = world.list_blocks(radius=32)
    except TypeError:
        blocks = world.list_blocks()
    if scene is None:
        scene = empty_scene(pos=status['pos'], dim=status['dim'])
    scene = patch_scene(
        scene,
        status={**status, 'empty_slots': status.get('empty_slots', 36)},
        inventory=inv,
    )
    pois, block_cands, recipes = build_candidates(blocks, inv)
    entities = _fetch_hostiles(world, radius=32)
    # threat.level 由 apply_full_perceive 按契约算（safe/warn/danger）
    return apply_full_perceive(
        scene, pois=pois, blocks=block_cands, entities=entities, recipes=recipes,
    )


def patch_after_action(scene, world, *, removed_pos=None, extra_blocks=None, refresh_entities=True):
    status = world.snapshot_status()
    inv = world.snapshot_inventory()
    scene = patch_scene(
        scene,
        status={**status, 'empty_slots': status.get('empty_slots', 36)},
        inventory=inv,
        remove_block_positions=[removed_pos] if removed_pos else None,
    )
    blocks = list(scene['candidates']['blocks'])
    if extra_blocks:
        existing = {tuple(b['pos']) for b in blocks if b.get('pos')}
        for i, b in enumerate(extra_blocks):
            if not b.get('pos'):
                continue
            key = tuple(b['pos'])
            if key in existing:
                continue
            blocks.append({
                'id': f'x{i}',
                'name': b.get('name'),
                'pos': list(b['pos']),
                'dist': b.get('dist'),
            })
    # 真服时间/天气推进 + 夜间刷怪：每步刷新敌对，避免 find_blocks 后实体被清空
    if refresh_entities:
        entities = _fetch_hostiles(world, radius=28)
    else:
        entities = scene['candidates']['entities']
    scene = apply_full_perceive(
        scene,
        pois=scene['pois'],
        blocks=blocks,
        entities=entities,
        recipes=_recipes_from_inventory(inv),
    )
    return scene
