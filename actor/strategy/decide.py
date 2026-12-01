# -*- coding: utf-8 -*-
"""优先级栈：溺水 → 生存 → 背包 → 合成/熔炼 → 子目标采矿。"""
from __future__ import annotations

from .constants import (
    ARMOR_SLOTS, DIAMOND_Y, FISHBONE_Y, IRON_CRAFTABLES, LOG_TYPES,
    ORE_COAL, ORE_DIAMOND, ORE_IRON, SAFE_SPAWN_R,
)
from .craft_smelt import craft_target, repair_pick_or_gather, smelt_iron
from .drown import avoid_drown
from .inventory import relieve_inventory
from .mine import chase_ore, dig_down, ensure_pick
from . import primitives as P
from .survive import survive_threats
from .util import dist3, has_pickaxe, recent_stats, spawn_r, wood_logs, wood_planks
from .wood import bootstrap_wood


def decide_rules(subgoal, scene, recent=None):
    target = (subgoal or {}).get('target') or {}
    intent = (subgoal or {}).get('intent')
    sid = (subgoal or {}).get('subgoal_id') or ''
    want = target.get('name')
    want_names = list(target.get('names') or ([want] if want else []))
    inv = (scene or {}).get('inventory') or {}
    self_info = (scene or {}).get('self') or {}
    self_pos = self_info.get('pos') or [0, 64, 0]
    cands = ((scene or {}).get('candidates') or {}).get('blocks') or []
    hand = self_info.get('hand') or self_info.get('held')
    if isinstance(hand, dict):
        hand = hand.get('name')
    empty_slots = self_info.get('empty_slots')
    if empty_slots is None:
        empty_slots = 36
    recent = recent or []
    bad_pos, stuck_move = recent_stats(recent)

    # —— 溺水 ——
    d = avoid_drown(self_pos, self_info, cands, recent=recent, bad_pos=bad_pos)
    if d:
        return d

    # —— 饥饿：有食物就吃（无食物不拦主线）——
    food = self_info.get('food')
    try:
        food_n = int(food) if food is not None else 20
    except (TypeError, ValueError):
        food_n = 20
    if food_n <= 6:
        for item in (
            'cooked_beef', 'cooked_porkchop', 'cooked_mutton', 'cooked_chicken',
            'cooked_cod', 'cooked_salmon', 'bread', 'baked_potato', 'carrot',
            'apple', 'golden_carrot', 'beef', 'porkchop', 'mutton', 'chicken',
            'cod', 'salmon', 'potato', 'melon_slice', 'sweet_berries',
            'dried_kelp', 'cookie', 'pumpkin_pie',
        ):
            if inv.get(item, 0) >= 1:
                return P.use_item(f'饥饿{food_n}，吃 {item}', item)

    # —— 生存 ——
    d = survive_threats(self_pos, self_info, cands, recent, scene)
    if d:
        return d

    # —— 满包 ——
    d = relieve_inventory(inv, recent, empty_slots=empty_slots)
    if d:
        return d

    # —— 出生保护：无树可挖才远撤；已有原木候选则就近开搞（避免撤到树旁又被拉回）——
    spawn = spawn_r(self_pos)
    craft_here = intent == 'obtain' and want in (
        set(IRON_CRAFTABLES) | {
            'crafting_table', 'stick', 'furnace', 'wooden_pickaxe', 'stone_pickaxe',
            'oak_planks', 'birch_planks', 'spruce_planks',
        }
    )
    getting_wood = want in LOG_TYPES or want == 'oak_log' or sid.startswith('sg_obtain_log')
    # 已有木镐/近树/本地合成：勿反复远撤打断挖石
    bootstrapped = (
        has_pickaxe(inv, hand)
        or wood_logs(inv) >= 1
        or wood_planks(inv) >= 1
    )
    near_logs = [
        b for b in cands
        if b.get('name') in LOG_TYPES and b.get('pos') and dist3(self_pos, b['pos']) <= 48
    ]
    if (
        spawn < SAFE_SPAWN_R
        and not craft_here
        and not bootstrapped
        and not near_logs
        and (intent in {'mine', 'reach', 'explore'} or getting_wood)
    ):
        from .util import floor_pos
        sx, sy, sz = floor_pos(self_pos)
        dest = [sx + 80, sy + 2, sz + 40]
        return P.move_to(
            f'开局远撤 r={spawn:.0f}→{SAFE_SPAWN_R}',
            dest, range_=4, allow_partial=True, timeout=15000,
        )

    # —— 穿甲 ——
    for item, slot in ARMOR_SLOTS.items():
        if inv.get(item, 0) >= 1:
            # 简化：有就 equip（重复 equip 无害）
            recent_eq = any(
                r.get('action') == 'equip' and r.get('item') == item and r.get('ok')
                for r in recent[-6:]
            )
            if not recent_eq:
                return P.equip(f'装备 {item}', item, slot)

    # —— 烧铁子目标 ——
    if want == 'iron_ingot' or sid.startswith('sg_smelt') or 'smelt' in sid:
        want_n = int(target.get('count') or 3)
        d = smelt_iron(inv, cands, recent, self_pos, want_ingots=want_n)
        if d:
            return d

    # —— 合成子目标 ——
    if intent == 'obtain' and want and want not in LOG_TYPES and want != 'oak_log':
        # 铁镐需要锭
        if want == 'iron_pickaxe' and inv.get('iron_ingot', 0) < 3:
            d = smelt_iron(inv, cands, recent, self_pos, want_ingots=3)
            if d:
                return d
        if want in IRON_CRAFTABLES and want != 'bucket':
            cost = {
                'iron_sword': 2, 'iron_shovel': 1, 'iron_axe': 3, 'iron_pickaxe': 3,
                'iron_boots': 4, 'iron_helmet': 5, 'iron_leggings': 7, 'iron_chestplate': 8,
            }.get(want, 3)
            if inv.get('iron_ingot', 0) < cost:
                d = smelt_iron(inv, cands, recent, self_pos, want_ingots=cost)
                if d:
                    return d
        d = craft_target(want, inv, cands, self_pos, recent=recent)
        if d:
            return d

    # —— 回升挖煤 ——
    if sid == 'sg_ascend_for_coal':
        eq = ensure_pick(inv, hand, 'stone', recent=recent)
        if eq:
            return eq
        if float(self_pos[1]) >= FISHBONE_Y - 1.0:
            return P.move_to(
                '已到鱼骨层附近',
                [
                    int(self_pos[0]), FISHBONE_Y, int(self_pos[2]),
                ],
                range_=2, allow_partial=True,
            )
        from .climb import climb_up
        up = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
        if up:
            return up
        sx = int(self_pos[0])
        sy = int(self_pos[1])
        sz = int(self_pos[2])
        return P.dig('回升挖头顶', [sx, sy + 2, sz])

    # —— 下矿 / 钻石层 ——
    if intent == 'reach' or sid in {'sg_descend', 'sg_descend_diamond'}:
        floor_y = DIAMOND_Y if sid == 'sg_descend_diamond' else FISHBONE_Y
        ore_types = list(ORE_DIAMOND) if sid == 'sg_descend_diamond' else list(ORE_IRON + ORE_COAL)
        stop = repair_pick_or_gather(inv, cands, self_pos, recent=recent)
        if stop:
            return stop
        return dig_down(
            self_pos, cands, bad_pos, recent=recent,
            inv=inv, hand=hand, floor_y=floor_y, ore_types=ore_types,
        )

    # —— 采矿 ——
    if intent == 'mine' or sid.startswith('sg_mine'):
        ore_types = want_names or list(ORE_IRON + ORE_COAL)
        if want in ORE_DIAMOND or any(n in ORE_DIAMOND for n in want_names):
            ore_types = list(ORE_DIAMOND)
        elif want in ORE_COAL or any(n in ORE_COAL for n in want_names):
            ore_types = list(ORE_COAL)
        elif want in ORE_IRON or any(n in ORE_IRON for n in want_names):
            ore_types = list(ORE_IRON)
        stop = repair_pick_or_gather(inv, cands, self_pos, recent=recent)
        if stop:
            return stop
        # 已在矿层以下只挖煤：就地平巷
        if set(ore_types) <= set(ORE_COAL) and float(self_pos[1]) < FISHBONE_Y - 2:
            return dig_down(
                self_pos, cands, bad_pos, recent=recent,
                inv=inv, hand=hand, floor_y=float(self_pos[1]), ore_types=ore_types,
            )
        d = chase_ore(
            self_pos, cands, bad_pos, stuck_move, recent,
            ore_types=ore_types, inv=inv, hand=hand, self_info=self_info,
        )
        if d:
            return d
        return dig_down(
            self_pos, cands, bad_pos, recent=recent,
            inv=inv, hand=hand, floor_y=FISHBONE_Y, ore_types=ore_types,
        )

    # —— 原木 ——
    if want in LOG_TYPES or want == 'oak_log' or sid.startswith('sg_obtain_log'):
        logs_n = wood_logs(inv)
        dig_wood_fail = sum(
            1 for r in recent[-12:]
            if r.get('action') == 'dig'
            and '挖掘原木' in str(r.get('reason') or '')
            and r.get('error') in {
                'path_not_found', 'nothing_to_dig', 'out_of_reach', 'too_far',
            }
        )
        # 已有够做镐的原木：挖失败/夜间/囤够则先合成，勿在树冠空刷
        if (
            not has_pickaxe(inv, hand)
            and logs_n >= 3
            and (
                dig_wood_fail >= 2
                or logs_n >= 6
                or wood_planks(inv) + logs_n * 4 >= 24
                or not bool(self_info.get('is_day', True))
            )
        ):
            d = craft_target('wooden_pickaxe', inv, cands, self_pos, recent=recent)
            if d:
                return d
        d = bootstrap_wood(
            self_pos, cands, bad_pos, stuck_move, recent,
            inv=inv, self_info=self_info,
        )
        if d:
            return d

    # —— 探索 / 兜底：无木则找树 ——
    if sum(inv.get(k, 0) for k in LOG_TYPES) < 1:
        d = bootstrap_wood(
            self_pos, cands, bad_pos, stuck_move, recent,
            inv=inv, self_info=self_info,
        )
        if d:
            return d

    if intent == 'explore':
        stop = repair_pick_or_gather(inv, cands, self_pos, recent=recent)
        if stop:
            return stop
        return dig_down(
            self_pos, cands, bad_pos, recent=recent,
            inv=inv, hand=hand, floor_y=FISHBONE_Y, ore_types=list(ORE_IRON + ORE_COAL),
        )

    return P.status('观察状态')
