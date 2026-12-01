# -*- coding: utf-8 -*-
"""溺水：posture jump 踩水 + control/dig 上岸。

oxygen：API 可能是气泡格(~0–20)或剩余 tick(~0–300)。
气充足时不要空刷 control，交给采矿。
"""
from __future__ import annotations

from .constants import AIRISH
from . import primitives as P
from .util import floor_pos, pos_key


def _o2_scale(oxygen):
    """返回 (critical, ok) 阈值，与 oxygen 同单位。"""
    if oxygen > 25:
        return 45.0, 120.0  # ticks
    return 6.0, 14.0  # 气泡格


def avoid_drown(self_pos, self_info, cands, recent=None, bad_pos=None):
    oxygen = self_info.get('oxygen')
    try:
        oxygen = 20.0 if oxygen is None else float(oxygen)
    except (TypeError, ValueError):
        oxygen = 20.0
    in_water = bool(self_info.get('in_water') or self_info.get('submerged'))
    jumping = bool(self_info.get('jumping'))
    recent = recent or []
    o2_crit, o2_ok = _o2_scale(oxygen)

    if not in_water:
        if jumping and oxygen >= o2_ok:
            drowned_recent = any(
                isinstance(r.get('reason'), str) and '溺水' in r['reason']
                for r in recent[-24:]
            )
            climbing = any(
                isinstance(r.get('reason'), str) and (
                    r['reason'].startswith('脚下') or r['reason'].startswith('爬树')
                    or '垫高' in r['reason']
                )
                for r in recent[-12:]
            )
            if drowned_recent and not climbing:
                return P.posture('出水停跳', jump=False)
        return None

    import math
    sx, sy, sz = floor_pos(self_pos)
    drown_ctrl = [
        r for r in recent[-10:]
        if r.get('action') == 'control' and '溺水' in str(r.get('reason') or '')
    ]
    ctrl_n = len(drown_ctrl)
    ctrl_fail = sum(
        1 for r in drown_ctrl
        if r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
    )
    # 气充足（tick≥ok，或气泡≥18 近满）：只挖头顶封死，否则放行挖矿
    air_plenty = (oxygen > 25 and oxygen >= o2_ok) or (oxygen <= 25 and oxygen >= 18)
    if air_plenty:
        for dy in (1, 2, 3):
            cell = [sx, sy + dy, sz]
            if pos_key(cell) in (bad_pos or set()):
                continue
            hit = next(
                (b for b in (cands or [])
                 if b.get('pos') and pos_key(b['pos']) == pos_key(cell)
                 and b.get('name') not in AIRISH),
                None,
            )
            if hit:
                return P.dig('溺水挖气眼', hit['pos'])
        return None
    # 气尚可但贴岸无效：放行
    if oxygen >= o2_ok and ctrl_fail >= 2:
        return None

    if not jumping:
        return P.posture(f'溺水回避：踩水上浮 o2={oxygen:.0f}', jump=True)

    # 头顶实心 → 挖气眼
    for dy in (1, 2, 3):
        cell = [sx, sy + dy, sz]
        if pos_key(cell) in (bad_pos or set()):
            continue
        hit = next(
            (b for b in (cands or [])
             if b.get('pos') and pos_key(b['pos']) == pos_key(cell)
             and b.get('name') not in AIRISH),
            None,
        )
        if hit:
            return P.dig('溺水挖气眼', hit['pos'])

    # 同点贴岸无效：先挖邻格上岸/开路，再换向冲
    if ctrl_fail >= 2 or ctrl_n >= 4 or oxygen <= o2_crit:
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, 1)):
            for dy in (0, 1):
                cell = [sx + dx, sy + dy, sz + dz]
                if pos_key(cell) in (bad_pos or set()):
                    continue
                hit = next(
                    (b for b in (cands or [])
                     if b.get('pos') and pos_key(b['pos']) == pos_key(cell)
                     and b.get('name') not in AIRISH),
                    None,
                )
                if hit:
                    return P.dig(f'溺水挖岸 {hit.get("name")}', hit['pos'])
        if oxygen <= o2_crit:
            yaw = (ctrl_n % 4) * (math.pi / 2)
            return P.control(
                f'溺水回避：换向冲 o2={oxygen:.0f}',
                forward=True, jump=True, yaw=yaw, ms=550, stop_on=[],
            )
        return None

    return P.control(
        f'溺水回避：control 贴岸 o2={oxygen:.0f}',
        forward=True, jump=True, ms=500, stop_on=[],
    )
