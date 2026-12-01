# -*- coding: utf-8 -*-
"""走近目标：move_to(allow_partial) → control 短冲 → climb。"""
from __future__ import annotations

import math

from . import primitives as P
from .climb import climb_up
from .util import floor_pos, is_solid_cand, path_stuck, pos_key, within_reach, yaw_toward


def y_toward(sy, ty, *, max_step=2):
    sy, ty = float(sy), float(ty)
    dy = ty - sy
    if abs(dy) < 0.6:
        return int(round(sy))
    step = max(1, min(int(max_step), int(math.ceil(abs(dy)))))
    return int(round(sy + (step if dy > 0 else -step)))


def step_toward(self_pos, target, recent, *, step=None):
    sx, sy, sz = float(self_pos[0]), float(self_pos[1]), float(self_pos[2])
    tx, ty, tz = float(target[0]), float(target[1]), float(target[2])
    dx, dz = tx - sx, tz - sz
    mag = math.hypot(dx, dz) or 1.0
    if step is None:
        step = 6.0 if mag > 40 else (4.0 if mag > 12 else 3.0)
    dest_y = y_toward(sy, ty, max_step=2)
    dest = [int(round(sx + step * dx / mag)), dest_y, int(round(sz + step * dz / mag))]
    failed = {
        pos_key(r.get('pos')) for r in (recent or [])
        if r.get('action') == 'move_to' and r.get('error')
    }
    if pos_key(dest) in failed:
        n = sum(1 for r in (recent or []) if r.get('action') == 'move_to')
        ang = (n % 4) * (math.pi / 2) + math.atan2(dz, dx)
        dest = [
            int(round(sx + step * math.cos(ang))),
            dest_y,
            int(round(sz + step * math.sin(ang))),
        ]
    return dest


def approach(
    reason, self_pos, target, recent=None, *,
    range_=2, stop_on=None, inv=None, cands=None, self_info=None,
):
    """走近；失败则 control 朝目标冲；目标更高则 climb。"""
    recent = recent or []
    if within_reach(self_pos, target) and abs(float(self_pos[1]) - float(target[1])) <= 1.5:
        return None  # 调用方应 dig/interact
    dest = step_toward(self_pos, target, recent)
    move_fails = sum(
        1 for r in recent[-8:]
        if r.get('action') in {'move_to', 'control'}
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
    )
    ctrl_n = sum(
        1 for r in recent[-6:]
        if r.get('action') == 'control' and reason in str(r.get('reason') or '')
    )
    air_fail = {
        pos_key(r.get('pos'))
        for r in recent[-16:]
        if r.get('action') == 'dig'
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    }
    dig_air_n = sum(
        1 for r in recent[-10:]
        if r.get('action') == 'dig'
        and reason.split('：')[0] in str(r.get('reason') or '')
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    )
    if move_fails >= 2 or path_stuck(recent) or ctrl_n >= 2 or dig_air_n >= 2:
        # 短冲/空挖无效：只挖候选实心；空/未知格直接走进，禁止盲挖空气
        if float(target[1]) >= float(self_pos[1]) + 1.0 and fill_ok(inv) and ctrl_n < 3:
            up = climb_up(self_pos, inv or {}, recent=recent, cands=cands, self_info=self_info)
            if up:
                return up
        sx, sy, sz = floor_pos(self_pos)
        dx = 1 if float(target[0]) >= float(self_pos[0]) else -1
        dz = 0
        if abs(float(target[2]) - float(self_pos[2])) > abs(float(target[0]) - float(self_pos[0])):
            dx, dz = 0, (1 if float(target[2]) >= float(self_pos[2]) else -1)
        # 空挖过多：按次数换侧，避免每 tick 都转
        if dig_air_n >= 3:
            turn = (dig_air_n // 3) % 4
            for _ in range(turn):
                dx, dz = -dz if dx else 1, dx if dz == 0 else -dx
        walk_stall = sum(
            1 for r in recent[-8:]
            if r.get('action') in {'move_to', 'control'}
            and reason.split('：')[0] in str(r.get('reason') or '')
            and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
        )
        # 目标更高：上坡阶梯（挖头前/身前），禁止下坡远离
        if float(target[1]) >= float(self_pos[1]) + 1.0:
            up_cells = (
                ([sx + dx, sy + 2, sz + dz], f'{reason}：上坡挖头前'),
                ([sx + dx, sy + 1, sz + dz], f'{reason}：上坡挖身前'),
                ([sx, sy + 2, sz], f'{reason}：上坡挖头顶'),
            )
            for cell, label in up_cells:
                if pos_key(cell) in air_fail:
                    continue
                if is_solid_cand(cands, cell):
                    return P.dig(label, cell)
            if fill_ok(inv):
                up = climb_up(self_pos, inv or {}, recent=recent, cands=cands, self_info=self_info)
                if up:
                    return up
            far = step_toward(self_pos, target, recent, step=4)
            # 强制 dest 不低于自身，避免下坡
            if far[1] < sy:
                far = [far[0], sy + 1, far[2]]
            if walk_stall >= 2:
                return P.control(
                    f'{reason}：上坡短冲',
                    forward=True, jump=True, yaw=yaw_toward(self_pos, target),
                    ms=500, stop_on=stop_on if stop_on is not None else [],
                )
            return P.move_to(
                f'{reason}：上坡走近',
                far, range_=2, allow_partial=True, stop_on=stop_on, timeout=12000,
            )
        if float(target[1]) < float(self_pos[1]) - 0.5:
            stair_cells = (
                ([sx + dx, sy + 1, sz + dz], f'{reason}：阶梯开头前'),
                ([sx + dx, sy, sz + dz], f'{reason}：阶梯开身前'),
                ([sx + dx, sy - 1, sz + dz], f'{reason}：阶梯开落脚'),
            )
            solid_hit = False
            for cell, label in stair_cells:
                if pos_key(cell) in air_fail:
                    continue
                if is_solid_cand(cands, cell):
                    solid_hit = True
                    return P.dig(label, cell)
            # 前方无实心候选：空旷下坡，大步走向目标，禁止抠空气/一格挪步空转
            if not solid_hit and (dig_air_n >= 2 or walk_stall >= 1):
                short_n = sum(
                    1 for r in recent[-10:]
                    if r.get('action') == 'control'
                    and '下坡短冲' in str(r.get('reason') or '')
                )
                # 短冲多次无效：强制挖阶梯格，禁止空转短冲
                if short_n >= 2 or walk_stall >= 5:
                    for cell, label in stair_cells:
                        if pos_key(cell) not in air_fail:
                            return P.dig(label, cell)
                    return P.control(
                        f'{reason}：下坡侧移',
                        left=True, jump=True, ms=400,
                        stop_on=stop_on if stop_on is not None else [],
                    )
                far = step_toward(self_pos, target, recent, step=5)
                if walk_stall >= 3 and short_n < 2:
                    yaw = yaw_toward(self_pos, target)
                    return P.control(
                        f'{reason}：下坡短冲',
                        forward=True, jump=True, yaw=yaw, ms=500,
                        stop_on=stop_on if stop_on is not None else [],
                    )
                return P.move_to(
                    f'{reason}：下坡走近',
                    far, range_=2, allow_partial=True, stop_on=stop_on, timeout=12000,
                )
            # 挪步已卡且候选未覆盖：探测挖一格
            if walk_stall >= 2:
                for cell, label in stair_cells:
                    if pos_key(cell) not in air_fail:
                        return P.dig(label, cell)
            body = [sx + dx, sy, sz + dz]
            foot = [sx + dx, sy - 1, sz + dz]
            dest = foot if pos_key(body) in air_fail else body
            return P.move_to(
                f'{reason}：阶梯挪步',
                dest,
                range_=1, allow_partial=True, stop_on=stop_on, timeout=8000,
            )
        cell = [sx + dx, sy, sz + dz]
        # 候选已是实心时，忽略过期 air_fail，必须挖不能走
        if is_solid_cand(cands, cell) or (walk_stall >= 2 and pos_key(cell) not in air_fail):
            return P.dig(f'{reason}：挖开挡路', cell)
        if pos_key(cell) in air_fail:
            # 真正的空气：大步朝目标，避免对邻格 move_to path_not_found
            far = step_toward(self_pos, target, recent, step=4)
            return P.move_to(
                f'{reason}：绕空格走近',
                far, range_=2, allow_partial=True, stop_on=stop_on, timeout=12000,
            )
        return P.move_to(
            f'{reason}：走进挖空', cell,
            range_=0, allow_partial=True, stop_on=stop_on, timeout=8000,
        )
    if move_fails >= 1 and dig_air_n < 2:
        yaw = yaw_toward(self_pos, target)
        return P.control(
            f'{reason}：control 短冲',
            forward=True, jump=float(target[1]) > float(self_pos[1]) + 0.5,
            yaw=yaw, ms=400, stop_on=stop_on if stop_on is not None else [],
        )
    return P.move_to(
        reason, dest, range_=range_, allow_partial=True,
        stop_on=stop_on, timeout=12000,
    )


def fill_ok(inv):
    from .util import fill_item
    return fill_item(inv) is not None


def dig_or_approach(reason, self_pos, block, recent=None, *, inv=None, cands=None, self_info=None):
    """块够得着就挖（API dig 会自寻路走近）；否则 approach。"""
    from .util import dist3
    recent = recent or []
    pos = list(block['pos']) if isinstance(block, dict) else list(block)
    last = recent[-1] if recent else None
    if (
        last and last.get('error') == 'dig_unconfirmed'
        and pos_key(last.get('pos')) == pos_key(pos)
    ):
        look_n = sum(1 for r in recent[-4:] if r.get('action') == 'look')
        if look_n < 1:
            return P.look('dig_unconfirmed 后看向目标', pos=pos)
        return approach(
            'dig_unconfirmed 后靠近', self_pos, pos, recent,
            range_=1, inv=inv, cands=cands, self_info=self_info,
        )
    # 该格已确认空气：放弃，交给上层换目标
    air_here = sum(
        1 for r in recent[-12:]
        if r.get('action') == 'dig'
        and pos_key(r.get('pos')) == pos_key(pos)
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    )
    if air_here >= 1:
        return None
    # 近距直接 dig（API 会自走近）；远距或 too_far/path 失败则先 approach。
    d = dist3(self_pos, pos)
    dig_fails_same = sum(
        1 for r in recent[-8:]
        if r.get('action') == 'dig'
        and pos_key(r.get('pos')) == pos_key(pos)
        and r.get('error') in {'path_not_found', 'out_of_reach', 'too_far'}
    )
    approach_stall = sum(
        1 for r in recent[-12:]
        if '靠近后' in str(r.get('reason') or '')
        and (
            r.get('error') in {'nothing_to_dig', 'path_not_found', 'no_progress'}
            or r.get('action') == 'control'
        )
    )
    # 目标偏高且靠近空转：改爬升，勿放弃给远低矿
    if float(pos[1]) >= float(self_pos[1]) + 1.0 and (approach_stall >= 3 or dig_fails_same >= 1):
        if fill_ok(inv):
            from .climb import climb_up
            up = climb_up(self_pos, inv or {}, recent=recent, cands=cands, self_info=self_info)
            if up:
                return up
        return P.control(
            f'靠近后{reason}：上跳',
            forward=True, jump=True, ms=450, stop_on=[],
        )
    # 靠近同一矿空转太久：放弃，交给上层换矿/阶梯下挖
    if approach_stall >= 4 and d > 3.5:
        return None
    if approach_stall >= 8:
        return None
    if d <= 5.2 and dig_fails_same < 2:
        return P.dig(reason, pos)
    if d <= 16 and dig_fails_same < 1 and approach_stall < 2:
        return P.dig(reason, pos)
    if dig_fails_same >= 1 and float(pos[1]) >= float(self_pos[1]) + 1 and fill_ok(inv):
        from .climb import climb_up
        up = climb_up(self_pos, inv or {}, recent=recent, cands=cands, self_info=self_info)
        if up:
            return up
    return approach(
        f'靠近后{reason}', self_pos, pos, recent,
        range_=2, inv=inv, cands=cands, self_info=self_info,
    )


def flee_horizontal(reason, self_pos, from_pos, recent=None, *, step=8, stop_on=None):
    sx, sy, sz = float(self_pos[0]), float(self_pos[1]), float(self_pos[2])
    hx, _, hz = float(from_pos[0]), float(from_pos[1]), float(from_pos[2])
    dx, dz = sx - hx, sz - hz
    norm = math.hypot(dx, dz) or 1.0
    dest = [
        int(round(sx + step * dx / norm)),
        int(round(sy)),
        int(round(sz + step * dz / norm)),
    ]
    fails = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') == 'move_to'
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
        and str(r.get('reason') or '').startswith('回避')
    )
    if fails >= 1:
        yaw = yaw_toward(self_pos, dest)
        return P.control(
            f'{reason}：control 撤',
            forward=True, yaw=yaw, ms=500,
            stop_on=stop_on if stop_on is not None else [],
        )
    return P.move_to(
        reason, dest, range_=2, allow_partial=True,
        stop_on=stop_on if stop_on is not None else [],
    )
