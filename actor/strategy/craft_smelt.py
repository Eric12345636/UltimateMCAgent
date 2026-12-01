# -*- coding: utf-8 -*-
"""工作台/熔炉/镐合成：先到位再 craft，禁止远台空刷。"""
from __future__ import annotations

from .constants import LOG_TYPES, STONE_LIKE
from . import primitives as P
from .mobility import approach, dig_or_approach, step_toward
from .util import dist3, fill_item, floor_pos, wood_logs, wood_planks


def place_on_support(item, cands, self_pos, recent=None):
    sx, sy, sz = floor_pos(self_pos)
    recent = recent or []
    bad = {
        tuple(int(x) for x in (r.get('pos') or []))
        for r in recent[-12:]
        if r.get('action') == 'place'
        and r.get('error') in {'occupied', 'place_failed', 'no_support', 'blocked_by_self'}
        and isinstance(r.get('pos'), list) and len(r['pos']) >= 3
    }
    # 刚 occupied：先挖开再放
    last = recent[-1] if recent else None
    if (
        last and last.get('action') == 'place'
        and last.get('error') == 'occupied'
        and isinstance(last.get('pos'), list)
    ):
        return P.dig('挖开占用放置格', last['pos'])
    for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1), (2, 0), (0, 2)):
        cell = [sx + ddx, sy, sz + ddz]
        if tuple(cell) in bad:
            continue
        return P.place(f'放置 {item}', item, cell)
    return P.dig('放置前清邻格', [sx + 1, sy, sz])


def _table_approach_fails(recent):
    return sum(
        1 for r in (recent or [])[-10:]
        if (
            '工作台' in str(r.get('reason') or '')
            or (
                r.get('action') == 'craft'
                and r.get('error') in {'path_not_found', 'need_crafting_table', 'no_window'}
            )
        )
        and (
            r.get('error') in {'path_not_found', 'no_progress', 'stalled', 'need_crafting_table', 'no_window'}
            or r.get('action') == 'control'
        )
    )


def _remake_table_here(inv, cands, self_pos, recent=None):
    """寻路到不了旧台：用背包材料就地合成/放置。"""
    if inv.get('crafting_table', 0) >= 1:
        return place_on_support('crafting_table', cands, self_pos, recent=recent)
    if wood_planks(inv) >= 4:
        return P.craft('就地重做工作台', 'crafting_table', 1)
    if wood_logs(inv) >= 1:
        for log, plank in (
            ('oak_log', 'oak_planks'), ('spruce_log', 'spruce_planks'),
            ('birch_log', 'birch_planks'),
        ):
            if inv.get(log, 0) >= 1:
                return P.craft(f'合成 {plank}', plank, 4)
    return None


def ensure_near_table(inv, cands, self_pos, recent=None):
    inv = inv or {}
    fails = _table_approach_fails(recent)
    # 走近失败两次：放弃旧台，就地重放（即使候选里有「近台」）
    if fails >= 2:
        remake = _remake_table_here(inv, cands, self_pos, recent=recent)
        if remake:
            return remake

    near = [
        b for b in (cands or [])
        if b.get('name') == 'crafting_table' and b.get('pos')
        and dist3(self_pos, b['pos']) <= 6.0
    ]
    if near:
        if dist3(self_pos, near[0]['pos']) <= 3.5:
            return None
        if fails >= 1:
            remake = _remake_table_here(inv, cands, self_pos, recent=recent)
            if remake:
                return remake
        return approach('靠近工作台', self_pos, near[0]['pos'], recent, range_=2)

    # 背包已有台：就地放置，禁止追远处世界台（夜间躲怪时尤易空转）
    if inv.get('crafting_table', 0) >= 1:
        return place_on_support('crafting_table', cands, self_pos, recent=recent)

    # 有木可就地做台：优先本地合成，勿追远处世界台
    remake = _remake_table_here(inv, cands, self_pos, recent=recent)
    if remake and (fails >= 1 or wood_logs(inv) >= 1 or wood_planks(inv) >= 4):
        return remake

    far = [
        b for b in (cands or [])
        if b.get('name') == 'crafting_table' and b.get('pos')
    ]
    if far:
        far.sort(key=lambda b: dist3(self_pos, b['pos']))
        # 仅近台才走过去；过远直接放弃改本地（上面 remake 已试）
        if dist3(self_pos, far[0]['pos']) <= 16:
            return approach('走近远处工作台', self_pos, far[0]['pos'], recent, range_=2)
    for plank in ('oak_planks', 'birch_planks', 'spruce_planks', 'jungle_planks'):
        if inv.get(plank, 0) >= 4:
            return P.craft('合成 crafting_table', 'crafting_table', 1)
    for log, plank in (
        ('oak_log', 'oak_planks'), ('birch_log', 'birch_planks'), ('spruce_log', 'spruce_planks'),
    ):
        if inv.get(log, 0) >= 1 and inv.get(plank, 0) < 4:
            return P.craft(f'合成 {plank}', plank, 4)
    return None


def craft_with_table(want, count, inv, cands, self_pos, recent=None):
    """需要工作台的合成：先确保近台。"""
    needs_table = want not in {
        'oak_planks', 'birch_planks', 'spruce_planks', 'jungle_planks',
        'acacia_planks', 'dark_oak_planks', 'stick',
    }
    if needs_table:
        ens = ensure_near_table(inv, cands, self_pos, recent=recent)
        if ens:
            return ens
    miss = sum(
        1 for r in (recent or [])[-4:]
        if r.get('action') == 'craft'
        and r.get('item') == want
        and r.get('error') == 'missing_ingredients'
    )
    if miss >= 1:
        return None  # 缺料：上层改挖石/补棍，勿连刷 craft
    craft_fails = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') == 'craft'
        and r.get('item') == want
        and r.get('error') in {'path_not_found', 'need_crafting_table', 'no_window'}
    )
    if craft_fails >= 2:
        ens = ensure_near_table(inv, cands, self_pos, recent=recent)
        if ens:
            return ens
        if inv.get('crafting_table', 0) >= 1 or wood_planks(inv) >= 4:
            if inv.get('crafting_table', 0) < 1:
                return P.craft('就地重做工作台', 'crafting_table', 1)
            return place_on_support('crafting_table', cands, self_pos, recent=recent)
    return P.craft(f'合成 {want}', want, count)


def repair_pick_or_gather(inv, cands, self_pos, recent=None):
    """无石/铁镐时禁止继续挖矿。"""
    inv = inv or {}
    if any(inv.get(k, 0) >= 1 for k in ('iron_pickaxe', 'stone_pickaxe')):
        return None
    if inv.get('cobblestone', 0) >= 3 and inv.get('stick', 0) >= 2:
        return craft_with_table('stone_pickaxe', 1, inv, cands, self_pos, recent=recent)
    if inv.get('cobblestone', 0) >= 3 and wood_planks(inv) >= 2:
        return P.craft('合成 stick', 'stick', 4)
    if inv.get('cobblestone', 0) >= 3 and wood_logs(inv) >= 1:
        for log, plank in (
            ('oak_log', 'oak_planks'), ('birch_log', 'birch_planks'), ('spruce_log', 'spruce_planks'),
        ):
            if inv.get(log, 0) >= 1:
                return P.craft(f'合成 {plank}', plank, 4)
    if inv.get('cobblestone', 0) < 3:
        from .util import pos_key
        has_pick = any(
            inv.get(k, 0) >= 1 for k in ('wooden_pickaxe', 'stone_pickaxe', 'iron_pickaxe')
        )
        air_fail = {
            pos_key(r.get('pos'))
            for r in (recent or [])[-30:]
            if r.get('action') == 'dig'
            and r.get('error') in {'nothing_to_dig', 'block_absent'}
        }
        path_fail = {
            pos_key(r.get('pos'))
            for r in (recent or [])[-20:]
            if r.get('action') == 'dig'
            and r.get('error') in {'timeout', 'path_not_found', 'out_of_reach', 'too_far'}
        }
        stone_names = set(STONE_LIKE) | {'andesite', 'diorite', 'granite'}
        stones = [
            b for b in (cands or [])
            if b.get('name') in stone_names and b.get('pos')
            and pos_key(b['pos']) not in air_fail
            and pos_key(b['pos']) not in path_fail
        ]
        stones.sort(key=lambda b: (
            abs(float(b['pos'][1]) - float(self_pos[1])),
            dist3(self_pos, b['pos']),
        ))
        # 只挖近距同层石；远石 dig 会 pathfinding timeout 空转 60s
        near = [
            b for b in stones
            if dist3(self_pos, b['pos']) <= 8
            and abs(float(b['pos'][1]) - float(self_pos[1])) <= 3
        ]
        if has_pick and near:
            d = dig_or_approach('木镐挖石凑圆石', self_pos, near[0], recent)
            if d:
                return d
        if has_pick:
            finds = sum(
                1 for r in (recent or [])[-6:]
                if r.get('action') == 'find_blocks' and 'stone' in str(r.get('reason') or '').lower()
            )
            if finds < 2:
                return P.find_blocks(
                    '缺圆石，搜石头',
                    ['stone', 'cobblestone', 'cobbled_deepslate', 'deepslate', 'andesite', 'diorite', 'granite'],
                    radius=24,
                )
            # 阶梯找石：跳过已空挖格
            sx, sy, sz = floor_pos(self_pos)
            for cell, label in (
                ([sx + 1, sy + 1, sz], '阶梯找石挖头前'),
                ([sx + 1, sy, sz], '阶梯找石挖身前'),
                ([sx + 1, sy - 1, sz], '阶梯找石挖落脚'),
                ([sx - 1, sy, sz], '阶梯找石挖西'),
                ([sx, sy, sz + 1], '阶梯找石挖南'),
            ):
                if pos_key(cell) in air_fail:
                    continue
                return P.dig(label, cell)
            return P.control('找石短冲', forward=True, jump=True, ms=400, stop_on=[])
        # 做木镐
        if wood_planks(inv) >= 3 and inv.get('stick', 0) >= 2:
            return P.craft('合成 wooden_pickaxe', 'wooden_pickaxe', 1)
        if wood_planks(inv) >= 2 and inv.get('stick', 0) < 2:
            return P.craft('合成 stick', 'stick', 4)
        if wood_logs(inv) >= 1:
            for log, plank in (
                ('oak_log', 'oak_planks'), ('spruce_log', 'spruce_planks'), ('birch_log', 'birch_planks'),
            ):
                if inv.get(log, 0) >= 1:
                    return P.craft(f'合成 {plank}', plank, 4)
    return None


def smelt_iron(inv, cands, recent, self_pos, *, want_ingots=3):
    recent = recent or []
    furnaces = [b for b in cands if b.get('name') == 'furnace' and b.get('pos')]
    furnaces.sort(key=lambda b: dist3(self_pos, b['pos']))
    near = [b for b in furnaces if dist3(self_pos, b['pos']) <= 5.5]
    no_win = sum(
        1 for r in recent[-8:]
        if r.get('action') == 'window/view' and r.get('error') == 'no_window'
    )
    if no_win >= 2 or (furnaces and not near):
        if inv.get('furnace', 0) >= 1 or inv.get('cobblestone', 0) >= 8:
            if inv.get('furnace', 0) < 1:
                return craft_with_table('furnace', 1, inv, cands, self_pos, recent=recent)
            return place_on_support('furnace', cands, self_pos, recent=recent)
        if furnaces:
            return approach('走近远处熔炉', self_pos, furnaces[0]['pos'], recent, range_=2)

    if not furnaces:
        if inv.get('furnace', 0) >= 1:
            return place_on_support('furnace', cands, self_pos, recent=recent)
        if inv.get('cobblestone', 0) >= 8:
            return craft_with_table('furnace', 1, inv, cands, self_pos, recent=recent)
        stones = [b for b in (cands or []) if (b.get('name') or '') in STONE_LIKE and b.get('pos')]
        stones.sort(key=lambda b: dist3(self_pos, b['pos']))
        if stones:
            return dig_or_approach('挖石做熔炉', self_pos, stones[0], recent)
        return P.find_blocks('缺熔炉，先搜石头', ['stone', 'cobblestone', 'furnace'], radius=32)

    target = near[0] if near else furnaces[0]
    target_pos = list(target['pos'])
    if dist3(self_pos, target_pos) > 4.5:
        return approach('靠近熔炉', self_pos, target_pos, recent, range_=2)

    last = recent[-1] if recent else None
    if last and last.get('action') in {'window/act', 'wait', 'place'} and last.get('ok'):
        return P.decision('刷新熔炉窗口', 'window/view', {'target': {'pos': target_pos}})

    last_view = None
    for r in reversed(recent):
        if r.get('action') == 'window/view':
            last_view = r
            break
    if not last_view or not last_view.get('ok'):
        return P.decision('查看熔炉', 'window/view', {'target': {'pos': target_pos}})

    have = int(inv.get('iron_ingot', 0) or 0)
    still_need = max(1, int(want_ingots) - have)
    sections = last_view.get('sections') or {}
    out = sections.get('output') or []
    out_n = sum(
        int(x.get('count') or 0) for x in out
        if isinstance(x, dict) and x.get('name') == 'iron_ingot'
    )
    if out_n >= 1:
        return P.decision('取出铁锭', 'window/act', {
            'target': {'pos': target_pos},
            'ops': [{'op': 'take', 'from': 'output', 'item': 'iron_ingot', 'count': min(64, out_n)}],
        })
    burning = bool((last_view.get('info') or {}).get('burning'))
    if burning:
        return P.wait('等铁炼完', 5)
    fuel_n = inv.get('coal', 0) + inv.get('charcoal', 0)
    raw = inv.get('raw_iron', 0)
    if raw < 1:
        return None
    ops = []
    if fuel_n >= 1:
        fuel = 'coal' if inv.get('coal', 0) >= 1 else 'charcoal'
        ops.append({'op': 'put', 'to': 'fuel', 'item': fuel, 'count': min(8, fuel_n)})
    ops.append({'op': 'put', 'to': 'input', 'item': 'raw_iron', 'count': min(still_need, raw)})
    return P.decision('装填熔炉', 'window/act', {
        'target': {'pos': target_pos},
        'ops': ops,
    })


def craft_target(want, inv, cands, self_pos, recent=None):
    """按子目标合成通用入口。"""
    inv = inv or {}
    if want in LOG_TYPES or want == 'oak_log':
        return None
    if want.endswith('_planks') or want == 'oak_planks':
        for log, plank in (
            ('oak_log', 'oak_planks'), ('spruce_log', 'spruce_planks'), ('birch_log', 'birch_planks'),
        ):
            if inv.get(log, 0) >= 1:
                return P.craft(f'合成 {plank}', plank, 4)
        return None
    if want == 'stick':
        if wood_planks(inv) >= 2:
            return P.craft('合成 stick', 'stick', 4)
        return None
    if want == 'crafting_table':
        return ensure_near_table(inv, cands, self_pos, recent=recent) or P.craft(
            '合成 crafting_table', 'crafting_table', 1,
        )
    if want == 'wooden_pickaxe':
        if inv.get('stick', 0) < 2 and wood_planks(inv) >= 2:
            return P.craft('合成 stick', 'stick', 4)
        if wood_planks(inv) < 3 and wood_logs(inv) >= 1:
            for log, plank in (
                ('oak_log', 'oak_planks'), ('spruce_log', 'spruce_planks'), ('birch_log', 'birch_planks'),
            ):
                if inv.get(log, 0) >= 1:
                    return P.craft(f'合成 {plank}', plank, 4)
        # 必须经近台逻辑：远处置物台会 path_not_found 空转
        return craft_with_table('wooden_pickaxe', 1, inv, cands, self_pos, recent=recent)
    if want == 'stone_pickaxe':
        if inv.get('cobblestone', 0) < 3:
            return None  # 交给挖石子目标，禁止缺料空 craft
        if inv.get('stick', 0) < 2:
            if wood_planks(inv) >= 2:
                return P.craft('合成 stick', 'stick', 4)
            return None
        return craft_with_table('stone_pickaxe', 1, inv, cands, self_pos, recent=recent)
    if want in {'furnace'} or want in {
        'iron_pickaxe', 'iron_sword', 'iron_shovel', 'iron_axe',
        'iron_helmet', 'iron_chestplate', 'iron_leggings', 'iron_boots', 'bucket',
    }:
        return craft_with_table(want, 1, inv, cands, self_pos, recent=recent)
    return craft_with_table(want, 1, inv, cands, self_pos, recent=recent)
