# -*- coding: utf-8 -*-
from __future__ import annotations

import math


def pos_key(pos):
    if not isinstance(pos, (list, tuple)) or len(pos) != 3:
        return None
    try:
        return (int(round(float(pos[0]))), int(round(float(pos[1]))), int(round(float(pos[2]))))
    except (TypeError, ValueError):
        return None


def dist3(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


def spawn_r(pos):
    return math.hypot(float(pos[0]), float(pos[2]))


def floor_pos(self_pos):
    return [
        int(math.floor(float(self_pos[0]))),
        int(math.floor(float(self_pos[1]))),
        int(math.floor(float(self_pos[2]))),
    ]


def yaw_toward(self_pos, target):
    """mineflayer 约定：0 朝 -Z，弧度。"""
    dx = float(target[0]) - float(self_pos[0])
    dz = float(target[2]) - float(self_pos[2])
    return math.atan2(-dx, -dz)


def fill_item(inv):
    from .constants import FILL_PREF
    for k in FILL_PREF:
        if (inv or {}).get(k, 0) >= 1:
            return k
    return None


def hand_name(hand):
    if isinstance(hand, dict):
        return hand.get('name')
    return hand


def has_pickaxe(inv, hand=None):
    """背包或手持任一镐即视为已有镐（死后感知偶发只剩 hand）。"""
    picks = ('wooden_pickaxe', 'stone_pickaxe', 'iron_pickaxe')
    if any((inv or {}).get(k, 0) >= 1 for k in picks):
        return True
    return hand_name(hand) in picks


def wood_planks(inv):
    inv = inv or {}
    return sum(
        inv.get(k, 0) for k in (
            'oak_planks', 'birch_planks', 'spruce_planks', 'jungle_planks',
            'acacia_planks', 'dark_oak_planks', 'cherry_planks', 'mangrove_planks',
        )
    )


def wood_logs(inv):
    from .constants import LOG_TYPES
    return sum((inv or {}).get(k, 0) for k in LOG_TYPES)


def recent_stats(recent):
    bad_pos, stuck_move = set(), set()
    for r in recent or []:
        if r.get('action') == 'dig' and r.get('ok') is False:
            key = pos_key(r.get('pos'))
            if key:
                bad_pos.add(key)
        if r.get('action') == 'move_to':
            key = pos_key(r.get('pos'))
            if r.get('error') in {'stalled', 'no_progress', 'path_not_found'} and key:
                stuck_move.add(key)
    moves = [r for r in (recent or [])[-6:] if r.get('action') == 'move_to']
    if len(moves) >= 4:
        keys = {pos_key(r.get('pos')) for r in moves}
        if len(keys) <= 2:
            stuck_move.update(k for k in keys if k)
    return bad_pos, stuck_move


def path_stuck(recent, *, window=8):
    recent = recent or []
    no_prog = sum(
        1 for r in recent[-window:]
        if r.get('action') == 'move_to'
        and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
    )
    finds = sum(1 for r in recent[-window:] if r.get('action') == 'find_blocks')
    return no_prog >= 2 or (no_prog >= 1 and finds >= 3)


def is_daytime(self_info):
    if self_info.get('is_day') is True:
        return True
    if self_info.get('is_day') is False:
        return False
    tod = self_info.get('time_of_day')
    try:
        t = int(tod)
    except (TypeError, ValueError):
        return True
    return 0 <= t < 12000


def pick_blocks(cands, names, bad_pos, stuck_move, self_pos, *, min_spawn_r=0):
    names = set(names or [])
    out = []
    for b in cands or []:
        if b.get('name') not in names or not b.get('pos'):
            continue
        key = pos_key(b['pos'])
        if key in bad_pos or key in stuck_move:
            continue
        if min_spawn_r and spawn_r(b['pos']) < min_spawn_r:
            continue
        out.append(b)
    out.sort(key=lambda b: dist3(self_pos, b['pos']))
    return out


def within_reach(self_pos, target, *, reach=None, max_dy=None):
    """API /dig 在约 5 格内会自己走近；垂直差过大时仍交由 approach/climb。"""
    from .constants import REACH
    r = REACH if reach is None else float(reach)
    dy = abs(float(self_pos[1]) - float(target[1]))
    # 默认允许较高目标（树干）；max_dy 显式收紧用于平巷邻格
    lim = 8.0 if max_dy is None else float(max_dy)
    return dist3(self_pos, target) <= r and dy <= lim


def cand_at(cands, cell):
    """候选里该格的块；没有则 None。"""
    key = pos_key(cell)
    if key is None:
        return None
    for b in cands or []:
        if b.get('pos') and pos_key(b['pos']) == key:
            return b
    return None


def is_solid_cand(cands, cell):
    """候选显示为可挖实心（非空气）。未知格返回 False——禁止盲挖。"""
    from .constants import AIRISH
    hit = cand_at(cands, cell)
    if not hit:
        return False
    name = hit.get('name')
    return bool(name) and name not in AIRISH
