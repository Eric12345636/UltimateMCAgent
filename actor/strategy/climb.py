# -*- coding: utf-8 -*-
"""官方跳搭：posture{jump} → place 脚格。"""
from __future__ import annotations

from .constants import AIRISH, DIGGABLE_SOFT, STONE_LIKE
from . import primitives as P
from .util import fill_item, floor_pos, pos_key


def climb_up(self_pos, inv, recent=None, cands=None, self_info=None):
    """坑底/竖井回升：清头顶 → 起跳 → 脚下垫方块。"""
    fill = fill_item(inv)
    if not fill:
        return None
    sx, sy, sz = floor_pos(self_pos)
    feet = [sx, sy, sz]
    head = [sx, sy + 2, sz]
    recent = recent or []
    last = recent[-1] if recent else None
    jumping = bool((self_info or {}).get('jumping'))

    solid = set(STONE_LIKE) | set(DIGGABLE_SOFT) | {
        'oak_log', 'spruce_log', 'birch_log', 'jungle_log',
        'acacia_log', 'dark_oak_log', 'mangrove_log', 'cherry_log',
    }
    # 过期 candidates 常把头顶标成实心；空挖过则当作空气，继续跳搭
    air_cells = {
        pos_key(r.get('pos'))
        for r in recent[-16:]
        if r.get('action') == 'dig'
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    }
    head_hit = next(
        (
            b for b in (cands or [])
            if b.get('pos') and b.get('name') in solid
            and pos_key(b['pos']) == pos_key(head)
            and pos_key(b['pos']) not in air_cells
        ),
        None,
    )
    if head_hit:
        return P.dig('跳搭前挖头顶', head_hit['pos'])

    feet_fail = sum(
        1 for r in recent[-8:]
        if r.get('action') == 'place'
        and pos_key(r.get('pos')) == pos_key(feet)
        and r.get('error') in {'blocked_by_self', 'occupied', 'place_failed', 'no_support'}
    )
    last_reason = str(last.get('reason') or '') if last else ''
    just_jumped = bool(
        last
        and last.get('ok') is not False
        and last.get('error') is None
        and (
            last_reason in {'脚下起跳', '爬树起跳', '竖井起跳'}
            or last_reason.endswith('脚下起跳')
        )
    )
    if feet_fail < 2:
        if not jumping and not just_jumped:
            return P.posture('脚下起跳', jump=True)
        return P.place('脚下垫高', fill, feet)

    # 脚格连败：旁侧垫；旁侧也败则返回 None，交给出洞侧挖
    bad_place = {
        pos_key(r.get('pos'))
        for r in recent[-10:]
        if r.get('action') == 'place'
        and r.get('error') in {'occupied', 'place_failed', 'no_support', 'blocked_by_self'}
    }
    side_tries = sum(
        1 for r in recent[-8:]
        if r.get('action') == 'place'
        and '旁侧垫高' in str(r.get('reason') or '')
    )
    if side_tries < 3:
        for dy in (0, 1):
            for ddx, ddz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                cell = [sx + ddx, sy + dy, sz + ddz]
                if pos_key(cell) in bad_place:
                    continue
                return P.place('旁侧垫高', fill, cell)
    # 旁侧已败且头顶已知空气：停止跳搭，交由追矿改平巷/短冲
    if pos_key(head) not in air_cells:
        head_dig_fail = sum(
            1 for r in recent[-6:]
            if r.get('action') == 'dig'
            and pos_key(r.get('pos')) == pos_key(head)
            and r.get('error') in {'nothing_to_dig', 'block_absent', 'timeout'}
        )
        if head_dig_fail < 1:
            return P.dig('跳搭前挖头顶', head)
    return None
