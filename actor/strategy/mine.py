# -*- coding: utf-8 -*-
"""阶梯东下 + 鱼骨平巷；禁止直井挖脚下。"""
from __future__ import annotations

from .constants import (
    DIAMOND_Y, FISHBONE_Y, ORE_ALL, ORE_COAL, ORE_DIAMOND, ORE_IRON,
)
from . import primitives as P
from .climb import climb_up
from .mobility import approach, dig_or_approach
from .util import (
    dist3, floor_pos, is_solid_cand, path_stuck, pick_blocks, pos_key,
    within_reach, yaw_toward,
)


def ensure_pick(inv, hand, tier='wood', recent=None):
    inv = inv or {}
    order = {
        'wood': ['wooden_pickaxe', 'stone_pickaxe', 'iron_pickaxe'],
        'stone': ['stone_pickaxe', 'iron_pickaxe'],
        'iron': ['iron_pickaxe', 'stone_pickaxe'],
    }[tier]
    if hand in order and inv.get(hand, 0) >= 1:
        return None
    if tier in {'stone', 'iron'} and hand == 'wooden_pickaxe':
        for item in order:
            if inv.get(item, 0) >= 1:
                return P.equip(f'换下木镐，装备 {item}', item)
    for r in reversed(recent or []):
        if r.get('action') == 'equip':
            item = r.get('item')
            if r.get('ok') and item in order and inv.get(item, 0) >= 1:
                return None
            break
    for item in order:
        if inv.get(item, 0) >= 1:
            return P.equip(f'装备 {item}', item)
    return None


def stair_descend(self_pos, cands, bad_pos, recent=None, *, ore_types=None):
    """朝最近矿（否则东向）阶梯：头前→身前→落脚→走下去。"""
    sx, sy, sz = floor_pos(self_pos)
    dug_fail = {
        pos_key(r.get('pos'))
        for r in (recent or [])
        if r.get('action') == 'dig'
        and r.get('error') in {'nothing_to_dig', 'block_absent', 'path_not_found'}
    }
    dug_fail |= set(bad_pos or [])

    # 可见矿优先（同层/偏高，勿被远低矿带偏）
    ores = _prefer_ores(
        self_pos,
        pick_blocks(cands, ore_types or ORE_ALL, dug_fail, set(), self_pos),
    )
    near_ore = [b for b in ores if within_reach(self_pos, b['pos'])]
    if near_ore:
        return P.dig(f'阶梯旁挖 {near_ore[0].get("name")}', near_ore[0]['pos'])

    ddx, ddz = 1, 0
    if ores:
        tx, _, tz = ores[0]['pos']
        if abs(float(tz) - float(self_pos[2])) > abs(float(tx) - float(self_pos[0])):
            ddx, ddz = 0, (1 if float(tz) >= float(self_pos[2]) else -1)
        else:
            ddx, ddz = (1 if float(tx) >= float(self_pos[0]) else -1), 0
    eye = [sx + ddx, sy + 1, sz + ddz]
    body = [sx + ddx, sy, sz + ddz]
    step = [sx + ddx, sy - 1, sz + ddz]

    # 含「夜间下矿避夜：阶梯…」前缀，勿只用 startswith('阶梯')
    walk_fails = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') in {'move_to', 'control'}
        and '阶梯' in str(r.get('reason') or '')
        and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
    )
    dig_air = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') == 'dig'
        and '阶梯' in str(r.get('reason') or '')
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    )
    hard_n = sum(
        1 for r in (recent or [])[-8:]
        if '阶梯硬推进' in str(r.get('reason') or '')
        and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
    )
    solid_any = False
    for cell, label in ((eye, '阶梯挖头前'), (body, '阶梯挖身前'), (step, '阶梯挖落脚')):
        if pos_key(cell) in dug_fail:
            continue
        if is_solid_cand(cands, cell):
            solid_any = True
            return P.dig(label, cell)
    # 硬推进连败：强制挖脚下/换向开阶，禁止空刷 control
    if hard_n >= 2:
        if hard_n >= 3:
            ddx, ddz = -ddz, ddx
            eye = [sx + ddx, sy + 1, sz + ddz]
            body = [sx + ddx, sy, sz + ddz]
            step = [sx + ddx, sy - 1, sz + ddz]
        under = [sx, sy - 1, sz]
        if pos_key(under) not in dug_fail:
            return P.dig('阶梯挖脚下', under)
        for cell, label in ((eye, '阶梯挖头前'), (body, '阶梯挖身前'), (step, '阶梯挖落脚')):
            if pos_key(cell) not in dug_fail:
                return P.dig(label, cell)
        return P.control(
            '阶梯换向短冲',
            forward=True, jump=True, yaw=yaw_toward(self_pos, [sx + ddx, sy - 1, sz + ddz]),
            ms=450, stop_on=[],
        )
    # 空旷：大步朝矿/东方下坡，避免抠空气
    if not solid_any and (dig_air >= 2 or walk_fails >= 1):
        # 候选里若仍有同层/偏高矿（即使 dug_fail），禁止被远低矿带去下坡
        raw_high = [
            b for b in pick_blocks(cands, ore_types or ORE_ALL, set(), set(), self_pos)
            if float(b['pos'][1]) >= float(self_pos[1]) - 1.0
        ]
        focus = (raw_high or ores or [None])[0]
        if focus is not None:
            oy = float(focus['pos'][1])
            if oy >= float(self_pos[1]) - 1.0:
                tun = tunnel_toward(self_pos, focus['pos'], cands, recent)
                if tun:
                    return tun
                d = approach(
                    f'阶梯追矿 {focus.get("name")}',
                    self_pos, focus['pos'], recent, range_=2,
                )
                if d and '下坡' not in str(d.get('reason') or ''):
                    return d
                return P.control('阶梯追矿短跳', forward=True, jump=True, ms=450, stop_on=[])
            # 远低矿：禁止 approach 寻路（洞穴 path_not_found 空转），只朝 XZ 挖阶梯/挖脚下
            if dig_air >= 3 or walk_fails >= 2:
                # 主轴前方已空挖：转 90° 再开阶梯
                ddx, ddz = -ddz, ddx
                eye = [sx + ddx, sy + 1, sz + ddz]
                body = [sx + ddx, sy, sz + ddz]
                step = [sx + ddx, sy - 1, sz + ddz]
            under = [sx, sy - 1, sz]
            if dig_air >= 2 and pos_key(under) not in dug_fail:
                return P.dig('阶梯挖脚下', under)
            for cell, label in ((eye, '阶梯挖头前'), (body, '阶梯挖身前'), (step, '阶梯挖落脚')):
                if pos_key(cell) not in dug_fail:
                    return P.dig(label, cell)
            # 前方全空：先挖脚下再挪，勿空刷硬推进
            under = [sx, sy - 1, sz]
            if walk_fails >= 2 and pos_key(under) not in dug_fail:
                return P.dig('阶梯挖脚下', under)
            if walk_fails >= 2:
                return P.control('阶梯硬推进', forward=True, jump=True, ms=450, stop_on=[])
            return P.move_to('阶梯走下去', body, range_=1, allow_partial=True, timeout=8000)
        far_y = sy - 1
        far = [sx + ddx * 4, far_y, sz + ddz * 4]
        under = [sx, sy - 1, sz]
        if walk_fails >= 2 and pos_key(under) not in dug_fail:
            return P.dig('阶梯挖脚下', under)
        if walk_fails >= 2:
            return P.control('阶梯硬推进', forward=True, jump=True, ms=450, stop_on=[])
        return P.move_to('阶梯走下去', far, range_=2, allow_partial=True, timeout=12000)
    if walk_fails >= 2:
        for cell, label in ((eye, '阶梯挖头前'), (body, '阶梯挖身前'), (step, '阶梯挖落脚')):
            if pos_key(cell) not in dug_fail:
                return P.dig(label, cell)
        under = [sx, sy - 1, sz]
        if pos_key(under) not in dug_fail:
            return P.dig('阶梯挖脚下', under)
        return P.control('阶梯硬推进', forward=True, ms=350, stop_on=[])
    return P.move_to('阶梯走下去', body, range_=1, allow_partial=True, timeout=8000)


def fishbone_mine(self_pos, cands, bad_pos, recent=None, *, ore_types=None):
    ores = pick_blocks(cands, ore_types or (ORE_IRON + ORE_COAL), bad_pos, set(), self_pos)
    if ores:
        hit = ores[0]
        if within_reach(self_pos, hit['pos']):
            return P.dig(f'鱼骨挖 {hit.get("name")}', hit['pos'])
        return approach(f'鱼骨靠近 {hit.get("name")}', self_pos, hit['pos'], recent, range_=2)

    finds = sum(1 for r in (recent or [])[-6:] if r.get('action') == 'find_blocks')
    if finds < 2:
        return P.find_blocks('鱼骨搜矿', ore_types or (ORE_IRON + ORE_COAL), radius=32)

    sx, sy, sz = floor_pos(self_pos)
    # 平巷：东挖身前两格高
    for cell, label in (
        ([sx + 1, sy + 1, sz], '鱼骨挖头前'),
        ([sx + 1, sy, sz], '鱼骨挖身前'),
    ):
        if pos_key(cell) not in bad_pos:
            return P.dig(label, cell)
    return P.move_to('鱼骨前进', [sx + 1, sy, sz], range_=1, allow_partial=True)


def tunnel_toward(self_pos, target, cands, recent=None, *, inv=None):
    """同层朝目标挖 2 格高巷道；未知先 get_block；空则搭桥，实心则挖。"""
    from .util import fill_item
    sx, sy, sz = floor_pos(self_pos)
    tx, ty, tz = float(target[0]), float(target[1]), float(target[2])
    if abs(tz - float(self_pos[2])) > abs(tx - float(self_pos[0])):
        dx, dz = 0, (1 if tz >= float(self_pos[2]) else -1)
    else:
        dx, dz = (1 if tx >= float(self_pos[0]) else -1), 0
    # 目标明显更低才交给阶梯
    if ty < float(self_pos[1]) - 1.5:
        return None
    air_fail = {
        pos_key(r.get('pos'))
        for r in (recent or [])[-12:]
        if r.get('action') == 'dig'
        and r.get('error') in {
            'nothing_to_dig', 'block_absent', 'timeout', 'path_not_found',
        }
    }
    body = [sx + dx, sy, sz + dz]
    eye = [sx + dx, sy + 1, sz + dz]
    foot = [sx + dx, sy - 1, sz + dz]
    for cell, label in ((eye, '平巷挖头前'), (body, '平巷挖身前')):
        if pos_key(cell) in air_fail:
            continue
        if is_solid_cand(cands, cell):
            return P.dig(label, cell)
    # 朝向前半球的邻格实心（斜向挡路）
    forward_solid = []
    for b in cands or []:
        if not b.get('pos') or not is_solid_cand([b], b['pos']):
            continue
        bx, by, bz = b['pos']
        if int(by) < sy or int(by) > sy + 1:
            continue
        if pos_key(b['pos']) in air_fail:
            continue
        fdx, fdz = int(bx) - sx, int(bz) - sz
        if abs(fdx) + abs(fdz) == 0 or abs(fdx) + abs(fdz) > 2:
            continue
        if dx and fdx * dx < 0:
            continue
        if dz and fdz * dz < 0:
            continue
        forward_solid.append(b)
    if forward_solid:
        hit = min(forward_solid, key=lambda b: (b['pos'][0] - sx) ** 2 + (b['pos'][2] - sz) ** 2)
        return P.dig(f'平巷挖 {hit.get("name")}', hit['pos'])

    # 只计平巷自身失败，避免被追矿/躲开的 move 污染导致乱换向
    path_n = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') in {'move_to', 'control'}
        and '平巷' in str(r.get('reason') or '')
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
    )
    # 候选只有矿、看不见石头：先 get_block 探身前
    probed = {
        pos_key(r.get('pos')): r.get('block_name') or r.get('name')
        for r in (recent or [])[-8:]
        if r.get('action') == 'get_block' and r.get('ok')
    }
    if pos_key(body) not in probed and path_n >= 1:
        return P.get_block('平巷探路', body)
    bname = probed.get(pos_key(body))
    from .constants import AIRISH
    if bname and bname not in AIRISH and pos_key(body) not in air_fail:
        return P.dig(f'平巷挖探明 {bname}', body)
    # 身前是空气 / 已挖空：脚下若空则搭桥，否则走进
    place_occ = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') == 'place'
        and r.get('error') in {'occupied', 'blocked_by_self', 'no_support'}
        and pos_key(r.get('pos')) == pos_key(foot)
    )
    if path_n >= 1 or (bname in AIRISH) or pos_key(body) in air_fail:
        if pos_key(foot) not in probed and place_occ < 1:
            return P.get_block('平巷探落脚', foot)
        fname = probed.get(pos_key(foot))
        fill = fill_item(inv)
        # occupied=脚下已有块，别再 place；空气才搭桥
        if (
            fill and place_occ < 1
            and fname in AIRISH
        ):
            place_n = sum(1 for r in (recent or [])[-4:] if r.get('action') == 'place')
            if place_n < 2:
                return P.place(f'平巷搭桥 {fill}', fill, foot)
        # 主轴卡住：只清「朝目标」半球内实心，禁止挖身后搭桥导致掉头
        if path_n >= 3:
            near_solid = []
            for b in cands or []:
                if not b.get('pos') or not is_solid_cand([b], b['pos']):
                    continue
                bx, by, bz = b['pos']
                if int(by) < sy or int(by) > sy + 1:
                    continue
                if abs(int(bx) - sx) + abs(int(bz) - sz) > 2:
                    continue
                if pos_key(b['pos']) in air_fail:
                    continue
                fdx, fdz = int(bx) - sx, int(bz) - sz
                if dx and fdx * dx < 0:
                    continue
                if dz and fdz * dz < 0:
                    continue
                near_solid.append(b)
            if near_solid:
                hit = min(
                    near_solid,
                    key=lambda b: (
                        (float(b['pos'][0]) - tx) ** 2 + (float(b['pos'][2]) - tz) ** 2
                    ),
                )
                return P.dig(f'平巷清障 {hit.get("name")}', hit['pos'])
            # 换向：垂直于主轴，选更靠近目标的一侧
            if dx == 0:
                cand_alts = ((1, 0), (-1, 0))
            else:
                cand_alts = ((0, 1), (0, -1))
            alt_dx, alt_dz = min(
                cand_alts,
                key=lambda a: (sx + a[0] - tx) ** 2 + (sz + a[1] - tz) ** 2,
            )
            alt = [sx + alt_dx, sy, sz + alt_dz]
            if pos_key(alt) not in probed:
                return P.get_block('平巷换向探路', alt)
            aname = probed.get(pos_key(alt))
            if aname and aname not in AIRISH:
                return P.dig(f'平巷换向挖 {aname}', alt)
            # 换向也走不动：硬挖身前/头前，禁止空刷 move
            for cell, label in ((body, '平巷硬挖身前'), (eye, '平巷硬挖头前')):
                if pos_key(cell) not in air_fail:
                    return P.dig(label, cell)
            return P.control(
                '平巷换向短冲',
                forward=True, jump=True,
                yaw=yaw_toward(self_pos, [sx + alt_dx, sy, sz + alt_dz]),
                ms=450, stop_on=[],
            )
        if path_n >= 2:
            short_fail = sum(
                1 for r in (recent or [])[-8:]
                if '平巷短冲' in str(r.get('reason') or '')
                and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
            )
            if short_fail >= 2:
                under = [sx, sy - 1, sz]
                if pos_key(under) not in air_fail:
                    return P.dig('平巷卡死挖脚下', under)
                return P.control(
                    '平巷换层短冲',
                    forward=True, jump=True, yaw=yaw_toward(self_pos, target),
                    ms=500, stop_on=[],
                )
            return P.control(
                '平巷短冲',
                forward=True, jump=True, yaw=yaw_toward(self_pos, target),
                ms=450, stop_on=[],
            )
    return P.move_to('平巷前进', body, range_=1, allow_partial=True, timeout=8000)


def dig_down(
    self_pos, cands, bad_pos, recent=None, *,
    inv=None, hand=None, floor_y=None, ore_types=None,
):
    floor_y = FISHBONE_Y if floor_y is None else float(floor_y)
    ore_types = list(ore_types or (
        ORE_DIAMOND if floor_y <= DIAMOND_Y + 5 else (ORE_IRON + ORE_COAL)
    ))
    need_iron = bool(set(ore_types) & set(ORE_DIAMOND))
    eq = ensure_pick(inv or {}, hand, 'iron' if need_iron else 'stone', recent=recent)
    if eq:
        return eq
    # 已见矿：同层平巷；矿在上方则垫高/追，禁止再往下挖远离（勿回调 chase 防递归）
    ores = _prefer_ores(
        self_pos,
        pick_blocks(cands, ore_types, bad_pos or set(), set(), self_pos),
    )
    if ores:
        from .util import fill_item
        oy = float(ores[0]['pos'][1])
        sy = float(self_pos[1])
        if abs(oy - sy) <= 2.0:
            tun = tunnel_toward(self_pos, ores[0]['pos'], cands, recent, inv=inv)
            if tun:
                return tun
        if oy >= sy - 0.5:
            if oy >= sy + 1.5 and fill_item(inv or {}):
                up = climb_up(self_pos, inv or {}, recent=recent, cands=cands)
                if up:
                    d = dict(up)
                    d['reason'] = f'见矿上爬：{up.get("reason") or "垫高"}'
                    return d
            tun = tunnel_toward(
                self_pos,
                [ores[0]['pos'][0], max(oy, sy + 1), ores[0]['pos'][2]],
                cands, recent, inv=inv,
            )
            if tun:
                return tun
            d = dig_or_approach(
                f'挖 {ores[0].get("name")}', self_pos, ores[0], recent,
                inv=inv, cands=cands,
            )
            if d is not None and '下坡' not in str(d.get('reason') or ''):
                return d
            return P.control('见矿上跳', forward=True, jump=True, ms=450, stop_on=[])
    if float(self_pos[1]) <= floor_y + 1.0:
        return fishbone_mine(
            self_pos, cands, bad_pos, recent=recent, ore_types=ore_types,
        )
    return stair_descend(
        self_pos, cands, bad_pos, recent=recent, ore_types=ore_types,
    )


def _prefer_ores(self_pos, ores):
    """同层/偏高优先；有近层矿时忽略远低于脚下的矿，避免追 y-20 下坡空转。"""
    if not ores:
        return []
    sy = float(self_pos[1])
    # 优先：不低于脚下 2 格的矿（含略高）
    band = [o for o in ores if float(o['pos'][1]) >= sy - 2.0]
    if band:
        return sorted(band, key=lambda o: (
            0 if float(o['pos'][1]) >= sy - 0.5 else 1,
            abs(float(o['pos'][1]) - sy),
            (float(o['pos'][0]) - float(self_pos[0])) ** 2
            + (float(o['pos'][2]) - float(self_pos[2])) ** 2,
        ))
    # 其次：垂直差 ≤6
    near = [o for o in ores if abs(float(o['pos'][1]) - sy) <= 6.0]
    if near:
        return sorted(near, key=lambda o: abs(float(o['pos'][1]) - sy))
    return ores


def chase_ore(self_pos, cands, bad_pos, stuck_move, recent, *, ore_types, inv=None, hand=None, self_info=None):
    from .util import fill_item
    ores = _prefer_ores(
        self_pos,
        pick_blocks(cands, ore_types, bad_pos, stuck_move, self_pos),
    )
    if not ores:
        if path_stuck(recent):
            return dig_down(
                self_pos, cands, bad_pos, recent=recent,
                inv=inv, hand=hand, ore_types=ore_types,
            )
        finds = sum(1 for r in (recent or [])[-4:] if r.get('action') == 'find_blocks')
        if finds < 2:
            return P.find_blocks(f'搜索 {ore_types[:4]}', ore_types, radius=48)
        return dig_down(
            self_pos, cands, bad_pos, recent=recent,
            inv=inv, hand=hand, ore_types=ore_types,
        )
    approach_fails = sum(
        1 for r in (recent or [])[-12:]
        if r.get('action') in {'move_to', 'control', 'dig'}
        and (
            'iron_ore' in str(r.get('reason') or '')
            or '平巷' in str(r.get('reason') or '')
        )
        and r.get('error') in {
            'path_not_found', 'no_progress', 'stalled', 'nothing_to_dig',
        }
    )
    # 同层远矿平巷空转很久才拉黑（过早拉黑会改去东向瞎下阶梯）
    if approach_fails >= 14 and ores:
        key = pos_key(ores[0].get('pos'))
        if key:
            bad_pos = set(bad_pos or ()) | {key}
        ores = _prefer_ores(
            self_pos,
            pick_blocks(cands, ore_types, bad_pos, stuck_move, self_pos),
        )
        if not ores:
            finds = sum(1 for r in (recent or [])[-4:] if r.get('action') == 'find_blocks')
            if finds < 2:
                return P.find_blocks(f'搜索 {ore_types[:4]}', ore_types, radius=48)
            return dig_down(
                self_pos, cands, bad_pos, recent=recent,
                inv=inv, hand=hand, ore_types=ore_types,
            )
    # 逐个试；靠近空转返回 None 则换下一近层矿（勿掉到远低矿）
    for hit in ores[:5]:
        oy = float(hit['pos'][1])
        sy = float(self_pos[1])
        # 远低于当前层：跳过（应走阶梯总流程，不在追矿里下窜）
        if oy < sy - 4.0:
            continue
        d_ore = dist3(self_pos, hit['pos'])
        # 贴脸才直接 dig（REACH=4.8 时 API 仍常 path_not_found）
        if within_reach(self_pos, hit['pos'], reach=3.2, max_dy=2.0):
            return P.dig(f'挖 {hit.get("name")}', hit['pos'])
        # 近矿且在水里：朝矿向垫步，勿先 climb 空刷 place
        if (
            d_ore <= 7.0
            and (self_info or {}).get('in_water')
            and fill_item(inv or {})
        ):
            sx, sy, sz = floor_pos(self_pos)
            fill = fill_item(inv or {})
            tdx = 1 if float(hit['pos'][0]) >= float(self_pos[0]) else -1
            tdz = 1 if float(hit['pos'][2]) >= float(self_pos[2]) else -1
            if abs(float(hit['pos'][0]) - float(self_pos[0])) >= abs(
                float(hit['pos'][2]) - float(self_pos[2])
            ):
                step = [sx + tdx, sy, sz]
            else:
                step = [sx, sy, sz + tdz]
            water_place_fail = sum(
                1 for r in (recent or [])[-8:]
                if r.get('action') == 'place'
                and '水中' in str(r.get('reason') or '')
                and r.get('error') in {
                    'blocked_by_self', 'occupied', 'place_failed', 'no_support',
                }
            )
            if water_place_fail < 3:
                for cell, label in (
                    (step, f'水中垫步 {fill}'),
                    ([step[0], sy + 1, step[2]], f'水中垫阶 {fill}'),
                    ([sx, sy, sz], f'水中垫脚下 {fill}'),
                ):
                    pf = sum(
                        1 for r in (recent or [])[-6:]
                        if r.get('action') == 'place'
                        and pos_key(r.get('pos')) == pos_key(cell)
                        and r.get('error')
                    )
                    if pf < 2:
                        return P.place(label, fill, cell)
                # 各格 place 都已失败：勿 fall-through 进平巷
            # 垫步失败/占满：开路只挖天然石，勿挖刚垫的 cobble（易 dig|timeout）
            dig_bad = {
                pos_key(r.get('pos'))
                for r in (recent or [])[-10:]
                if r.get('action') == 'dig'
                and r.get('error') in {
                    'timeout', 'path_not_found', 'nothing_to_dig',
                    'dig_unconfirmed',
                }
            }
            placed = {
                pos_key(r.get('pos'))
                for r in (recent or [])[-12:]
                if r.get('action') == 'place' and r.get('ok') is not False
                and not r.get('error')
            }
            mid = []
            for b in cands or []:
                if not b.get('pos') or b.get('name') in (
                    'air', 'cave_air', 'water', 'lava',
                    'cobblestone', 'dirt', 'gravel',
                ):
                    continue
                if not is_solid_cand([b], b['pos']):
                    continue
                if pos_key(b['pos']) in dig_bad or pos_key(b['pos']) in placed:
                    continue
                if dist3(self_pos, b['pos']) > 3.5:
                    continue
                if dist3(b['pos'], hit['pos']) >= d_ore:
                    continue
                mid.append(b)
            if mid:
                mid.sort(key=lambda b: dist3(self_pos, b['pos']))
                return P.dig(
                    f'水中开路 {mid[0].get("name")}', mid[0]['pos'],
                )
            if within_reach(self_pos, hit['pos'], reach=4.5, max_dy=3.0):
                look_n = sum(
                    1 for r in (recent or [])[-4:]
                    if r.get('action') == 'look'
                )
                if look_n < 1:
                    return P.look('水中看向铁矿', pos=hit['pos'])
                return P.dig(f'水中强挖 {hit.get("name")}', hit['pos'])
            return P.control(
                '水中朝矿短冲',
                forward=True, jump=True,
                yaw=yaw_toward(self_pos, hit['pos']),
                ms=500, stop_on=[],
            )
        if d_ore <= 5.5:
            tun = tunnel_toward(
                self_pos,
                [hit['pos'][0], max(oy, sy), hit['pos'][2]],
                cands, recent, inv=inv,
            )
            if tun:
                return tun
            d = dig_or_approach(
                f'挖 {hit.get("name")}', self_pos, hit, recent,
                inv=inv, cands=cands, self_info=self_info,
            )
            if d is not None and '下坡' not in str(d.get('reason') or ''):
                return d
        # 近层且水平较远：同层朝 XZ 平巷，勿 dig 远程寻路 / 勿因 y±2 放弃平巷
        if abs(oy - sy) <= 3.0 and d_ore > 5.5:
            tun = tunnel_toward(
                self_pos,
                [hit['pos'][0], sy, hit['pos'][2]],
                cands, recent, inv=inv,
            )
            if tun:
                return tun
        # 矿在上方且够不着：先垫高/清头顶，禁止下坡远离
        if oy >= sy + 1.0 and d_ore > 4.5:
            sx, _, sz = floor_pos(self_pos)
            head = [sx, int(sy) + 2, sz]
            climb_fail = sum(
                1 for r in (recent or [])[-12:]
                if (
                    '追矿上爬v2' in str(r.get('reason') or '')
                    or '追矿挖头顶v2' in str(r.get('reason') or '')
                )
                and r.get('error') in {
                    'occupied', 'blocked_by_self', 'place_failed', 'no_support',
                    'nothing_to_dig', 'block_absent', 'timeout', 'path_not_found',
                }
            )
            head_air = any(
                r.get('action') == 'dig'
                and pos_key(r.get('pos')) == pos_key(head)
                and r.get('error') in {'nothing_to_dig', 'block_absent'}
                for r in (recent or [])[-10:]
            )
            # place/挖头顶连败：改朝矿平巷抬升，勿再原地跳搭空转
            if climb_fail < 3 and fill_item(inv or {}):
                up = climb_up(
                    self_pos, inv or {}, recent=recent,
                    cands=cands, self_info=self_info,
                )
                if up:
                    d = dict(up)
                    d['reason'] = f'追矿上爬v2：{up.get("reason") or "垫高"}'
                    return d
            if climb_fail < 3 and not head_air and approach_fails < 8:
                return P.dig(f'追矿挖头顶v2 {hit.get("name")}', head)
            # 无填充物 / 爬升已败：朝矿向平巷抬一层
            tun = tunnel_toward(
                self_pos,
                [hit['pos'][0], sy + 1, hit['pos'][2]],
                cands, recent, inv=inv,
            )
            if tun:
                return tun
            if climb_fail >= 3:
                return P.control(
                    '追矿上爬改冲',
                    forward=True, jump=True,
                    yaw=yaw_toward(self_pos, hit['pos']),
                    ms=550, stop_on=[],
                )
            return P.control('追矿上跳', forward=True, jump=True, ms=450, stop_on=[])
        d = dig_or_approach(
            f'挖 {hit.get("name")}', self_pos, hit, recent,
            inv=inv, cands=cands, self_info=self_info,
        )
        if d is not None:
            # 任何「下坡」靠近同层/偏高矿：改平巷，勿采纳
            if (
                oy >= sy - 1.0
                and isinstance(d.get('reason'), str)
                and '下坡' in d['reason']
            ):
                tun = tunnel_toward(
                    self_pos,
                    [hit['pos'][0], max(oy, sy), hit['pos'][2]],
                    cands, recent, inv=inv,
                )
                if tun:
                    return tun
                continue
            return d
        # approach 空转：同层/偏高矿不要拉黑，下 tick 继续爬；仅远低矿拉黑
        if oy < sy - 2.0:
            key = pos_key(hit.get('pos'))
            if key:
                bad_pos = set(bad_pos or ()) | {key}
    same = [o for o in ores if abs(float(o['pos'][1]) - float(self_pos[1])) <= 2.0]
    if same:
        tun = tunnel_toward(self_pos, same[0]['pos'], cands, recent, inv=inv)
        if tun:
            return tun
    # 矿整体偏高：垫高/短跳，勿再 dig_down 远离
    if ores and float(ores[0]['pos'][1]) > float(self_pos[1]) + 0.5:
        if fill_item(inv or {}):
            up = climb_up(
                self_pos, inv or {}, recent=recent,
                cands=cands, self_info=self_info,
            )
            if up:
                return up
        return P.control('追矿短跳', forward=True, jump=True, ms=450, stop_on=[])
    return dig_down(
        self_pos, cands, bad_pos, recent=recent,
        inv=inv, hand=hand, ore_types=ore_types,
    )
