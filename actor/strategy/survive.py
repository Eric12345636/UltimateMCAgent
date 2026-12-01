# -*- coding: utf-8 -*-
"""生存：地表遇敌逃窜/挖三填一；地下夜里继续采矿。"""
from __future__ import annotations

from .constants import DIGGABLE_SOFT, NIGHT_MINE_WOOD_EQ, SURFACE_Y
from . import primitives as P
from .mobility import flee_horizontal
from .util import (
    fill_item, floor_pos, hand_name, has_pickaxe, is_daytime, pos_key,
    wood_logs, wood_planks,
)


def can_night_mine(inv, hand=None):
    """已有镐（含手持），或木头充足：夜间用下矿躲避，不地表等天亮。"""
    inv = inv or {}
    if has_pickaxe(inv, hand):
        return True
    return wood_logs(inv) * 4 + wood_planks(inv) >= NIGHT_MINE_WOOD_EQ


def _night_mine_descend(self_pos, inv, recent, cands, self_info=None):
    """夜间阶梯下矿避夜（有镐直接挖；仅有木头则先软挖下钻）。"""
    from .constants import ORE_COAL, ORE_IRON
    from .mine import stair_descend
    from .util import is_solid_cand
    sx, sy, sz = floor_pos(self_pos)
    # 地表空转「阶梯走下去」：先挖脚下/身前，禁止反复 move_to
    walk_stall = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') in {'move_to', 'control'}
        and '夜间下矿' in str(r.get('reason') or '')
        and r.get('error') in {'no_progress', 'path_not_found', 'stalled'}
    )
    if walk_stall >= 2 or float(self_pos[1]) >= SURFACE_Y - 1:
        foot = [sx, sy - 1, sz]
        body = [sx + 1, sy, sz]
        step = [sx + 1, sy - 1, sz]
        for cell, label in (
            (foot, '夜间下矿挖脚下'),
            (step, '夜间下矿挖落脚'),
            (body, '夜间下矿挖身前'),
        ):
            if is_solid_cand(cands, cell) or walk_stall >= 2:
                return P.dig(label, cell)
    d = stair_descend(
        self_pos, cands, set(), recent,
        ore_types=list(ORE_IRON + ORE_COAL),
    )
    if d:
        out = dict(d)
        # 走下去已失败多次：改挖，勿再包裹同款 move_to
        if (
            walk_stall >= 2
            and out.get('action') in {'move_to', 'control'}
            and '走下去' in str(out.get('reason') or '')
        ):
            return P.dig('夜间下矿硬挖脚下', [sx, sy - 1, sz])
        out['reason'] = '夜间下矿避夜：' + str(d.get('reason') or '阶梯')
        return out
    foot = [sx, sy - 1, sz]
    return P.dig(f'夜间下矿避夜 y={float(self_pos[1]):.0f}', foot)


def _collect_hostiles(scene, self_info):
    ents = ((scene or {}).get('candidates') or {}).get('entities') or []
    out = []
    for e in ents:
        if not isinstance(e, dict):
            continue
        if e.get('type') == 'hostile' or str(e.get('name') or '') in {
            'zombie', 'skeleton', 'creeper', 'spider', 'enderman', 'witch',
            'drowned', 'husk', 'stray', 'phantom',
        }:
            out.append(e)
    nh = (self_info or {}).get('nearest_hostile')
    if isinstance(nh, dict) and nh.get('pos'):
        out.append({
            'name': nh.get('name') or 'hostile',
            'type': 'hostile',
            'pos': list(nh['pos']),
            'dist': nh.get('dist'),
        })
    return out


def dig_shelter(self_pos, inv, recent, cands, self_info=None):
    """挖三填一浅洞；天亮后破顶爬出，禁止白天继续 wait。"""
    from .climb import climb_up
    fill = fill_item(inv)
    sx, sy, sz = floor_pos(self_pos)
    y = float(self_pos[1])
    day = is_daytime(self_info or {})
    night_digs = sum(
        1 for r in (recent or [])[-24:]
        if str(r.get('reason') or '').startswith('夜间钻地')
        and r.get('ok') is not False
        and r.get('error') not in {'nothing_to_dig', 'block_absent'}
    )
    sealed = any(
        str(r.get('reason') or '').startswith('夜间封顶') and r.get('ok')
        for r in (recent or [])[-16:]
    )
    in_hole = any(
        str(r.get('reason') or '').startswith(('夜间钻地', '夜间封顶', '夜间躲洞', '破顶出洞'))
        for r in (recent or [])[-30:]
    )
    # 天亮 / 白天困坑：破顶 / 垫高 / 无块则侧上挖阶，勿再 wait、勿再往下挖
    path_stuck_here = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') in {'move_to', 'control'}
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
    )
    hand = hand_name((self_info or {}).get('hand') or (self_info or {}).get('held'))
    early = not has_pickaxe(inv, hand)
    in_pit = early and y < SURFACE_Y
    # 已到地表：结束躲洞记忆，勿白天空刷破顶/探踏步（应回去砍树挖石）
    if day and y >= SURFACE_Y - 0.5 and (sealed or in_hole or night_digs >= 1):
        return None
    # 出洞：白天仍在坑内，或开局深坑（夜间也要爬到地表）
    if in_pit or (day and y < SURFACE_Y and (sealed or in_hole or night_digs >= 1 or path_stuck_here >= 2)):
        from .constants import AIRISH
        from .util import yaw_toward

        air_digs = {
            pos_key(r.get('pos'))
            for r in (recent or [])[-40:]
            if r.get('action') == 'dig'
            and r.get('error') in {'nothing_to_dig', 'block_absent'}
        }
        probed = {
            pos_key(r.get('pos')): (r.get('block_name') or r.get('name'))
            for r in (recent or [])[-24:]
            if r.get('action') == 'get_block' and r.get('ok')
        }

        def _known_air(cell):
            k = pos_key(cell)
            if k in air_digs:
                return True
            name = probed.get(k)
            return bool(name and name in AIRISH)

        def _known_solid(cell):
            name = probed.get(pos_key(cell))
            return bool(name and name not in AIRISH)

        last = (recent or [])[-1] if recent else None
        # 刚走上失败：朝目标短跳，勿再盲挖高处
        if (
            last and last.get('action') == 'move_to'
            and str(last.get('reason') or '').startswith('出洞走上')
            and last.get('error') in {'path_not_found', 'no_progress', 'stalled'}
            and isinstance(last.get('pos'), list)
        ):
            return P.control(
                '出洞跳上',
                forward=True, jump=True,
                yaw=yaw_toward(self_pos, last['pos']),
                ms=550, stop_on=[],
            )
        # 刚清完邻阶身/头：先走上该阶（目标=身前格顶面），禁止立刻去挖 y+5
        if (
            last and last.get('action') == 'dig'
            and last.get('ok') is not False
            and last.get('error') not in {'nothing_to_dig', 'block_absent', 'path_not_found'}
            and str(last.get('reason') or '').startswith(('侧上挖出洞', '出洞清头', '破顶出洞', '破头顶出洞'))
            and isinstance(last.get('pos'), list)
        ):
            dug = list(last['pos'])
            # 只接受邻格 ±1 高的阶；挖太高的格不能一步走上去
            if abs(int(dug[0]) - sx) + abs(int(dug[2]) - sz) == 1 and int(dug[1]) in {sy, sy + 1, sy + 2}:
                step = [int(dug[0]), sy + 1, int(dug[2])]
                return P.move_to(
                    '出洞走上',
                    step,
                    range_=0, allow_partial=True, stop_on=[], timeout=8000,
                )

        # 有填充物：官方跳搭优先；放置连败则改侧挖，勿空刷 place
        climb_place_fail = sum(
            1 for r in (recent or [])[-10:]
            if r.get('action') == 'place'
            and '出洞' in str(r.get('reason') or '')
            and r.get('error') in {
                'blocked_by_self', 'occupied', 'place_failed', 'no_support',
            }
        )
        if fill and climb_place_fail < 3:
            up = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
            if up:
                d = dict(up)
                d['reason'] = '出洞：' + str(up.get('reason') or '脚下起跳')
                return d

        # 头顶实心才挖；已是空气则跳过（避免 y 微抖后反复 nothing_to_dig）
        for cell, label in (([sx, sy + 2, sz], '破顶出洞'), ([sx, sy + 1, sz], '破头顶出洞')):
            if _known_air(cell):
                continue
            if _known_solid(cell) or pos_key(cell) not in probed:
                if pos_key(cell) not in probed and not _known_solid(cell):
                    return P.get_block(label.replace('出洞', '探顶'), cell)
                return P.dig(label, cell)

        # 空包单阶：挖「身前 sy+1 + 头前 sy+2」，脚旁 sy 作踏步；优先已探明可走的方向
        dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
        fail_dirs = {
            (int(r['pos'][0]) - sx, int(r['pos'][2]) - sz)
            for r in (recent or [])[-10:]
            if r.get('action') == 'move_to'
            and str(r.get('reason') or '').startswith('出洞走上')
            and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
            and isinstance(r.get('pos'), list)
        }
        n_esc = sum(
            1 for r in (recent or [])[-20:]
            if str(r.get('reason') or '').startswith(
                ('侧上挖出洞', '出洞清头', '出洞走上', '出洞跳上', '探高出洞', '破顶', '出洞：')
            )
        )

        def _dir_score(dx, dz):
            foot = [sx + dx, sy, sz + dz]
            body = [sx + dx, sy + 1, sz + dz]
            head = [sx + dx, sy + 2, sz + dz]
            score = 0
            if _known_solid(foot):
                score += 4
            if _known_solid(body) or _known_air(body):
                score += 2
            if _known_solid(head) or _known_air(head):
                score += 1
            if (dx, dz) in fail_dirs:
                score -= 5
            return score

        ranked = sorted(dirs, key=lambda d: (-_dir_score(*d), dirs.index(d)))
        # 无已探信息时按 n_esc 轮换，避免死磕一面
        if all(_dir_score(*d) <= 0 for d in ranked):
            ranked = dirs[n_esc % 4:] + dirs[: n_esc % 4]
        feet_air = 0
        feet_known = 0
        for dx, dz in ranked:
            body = [sx + dx, sy + 1, sz + dz]
            head = [sx + dx, sy + 2, sz + dz]
            foot = [sx + dx, sy, sz + dz]
            # 踏步必须是实心；若是空气则换向（挖掉踏步会掉下去）
            if pos_key(foot) not in probed and pos_key(foot) not in air_digs:
                return P.get_block('探高出洞踏步', foot)
            feet_known += 1
            if probed.get(pos_key(foot)) in AIRISH or pos_key(foot) in air_digs:
                feet_air += 1
                continue
            for cell, label in ((body, '侧上挖出洞'), (head, '出洞清头')):
                if _known_air(cell):
                    continue
                if pos_key(cell) not in probed:
                    return P.get_block(f'探高出洞 y+{cell[1] - sy}', cell)
                name = probed.get(pos_key(cell))
                if name and name not in AIRISH:
                    return P.dig(f'{label} {name}', cell)
            # 身+头已空、踏步实心 → 走上该阶
            if _known_air(body) and _known_air(head):
                return P.move_to(
                    '出洞走上', body,
                    range_=0, allow_partial=True, stop_on=[], timeout=8000,
                )
        # 四面踏步皆空 / 探格空转：直接凿邻壁身前，禁止无限 get_block
        if feet_air >= 3 or n_esc >= 6 or climb_place_fail >= 3:
            for dx, dz in ranked:
                for cell, label in (
                    ([sx + dx, sy + 1, sz + dz], '侧上挖出洞'),
                    ([sx + dx, sy + 2, sz + dz], '出洞清头'),
                ):
                    if _known_air(cell):
                        continue
                    if pos_key(cell) not in probed:
                        return P.get_block(f'探高出洞 y+{cell[1] - sy}', cell)
                    name = probed.get(pos_key(cell))
                    if name and name not in AIRISH:
                        return P.dig(f'{label} {name}', cell)
            # 硬挖也跳过已确认空气，避免 nothing_to_dig 空转后掉坑
            for dx, dz in ranked:
                for cell in (
                    [sx + dx, sy + 1, sz + dz],
                    [sx + dx, sy + 2, sz + dz],
                ):
                    if _known_air(cell):
                        continue
                    return P.dig('出洞硬挖身前', cell)
            return P.control(
                '出洞换向短冲',
                forward=True, jump=True,
                yaw=yaw_toward(
                    self_pos,
                    [sx + ranked[min(1, len(ranked) - 1)][0], sy + 1, sz + ranked[min(1, len(ranked) - 1)][1]],
                ),
                ms=500, stop_on=[],
            )
        return P.control(
            '出洞短冲',
            forward=True, jump=True,
            yaw=yaw_toward(self_pos, [sx + dirs[n_esc % 4][0], sy + 1, sz + dirs[n_esc % 4][1]]),
            ms=450, stop_on=[],
        )
    # 木头够 / 有镐：继续阶梯下矿避夜，禁止地表 wait（材料齐做石镐则让出决策）
    ready_stone_pick = (
        (inv or {}).get('cobblestone', 0) >= 3
        and (inv or {}).get('stick', 0) >= 2
        and (inv or {}).get('stone_pickaxe', 0) < 1
    )
    if ready_stone_pick and not day:
        return None  # 让 decide 去放台/合成石镐，勿继续钻地封顶
    if not day and can_night_mine(inv, hand):
        if night_digs >= 1 or sealed or in_hole or y < SURFACE_Y:
            return _night_mine_descend(self_pos, inv, recent, cands, self_info=self_info)

    if sealed and not day:
        return P.wait('夜间躲洞等天亮', 8)
    roof_fail = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') == 'place'
        and '夜间封顶' in str(r.get('reason') or '')
        and r.get('error') in {'no_support', 'occupied', 'blocked_by_self', 'place_failed'}
    )
    if night_digs >= 3 and not day:
        if fill and roof_fail < 2:
            return P.place('夜间封顶', fill, [sx, sy + 2, sz])
        return P.wait('夜间躲洞等天亮', 8)

    # 出洞爬到近地表后又夜间下钻且脚下是空气：停挖，封顶/等待（地表 y>=62 仍可正常挖三填一）
    foot_air = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') == 'dig'
        and str(r.get('reason') or '').startswith('夜间钻地')
        and r.get('error') in {'nothing_to_dig', 'block_absent'}
    )
    near_surface_climb = SURFACE_Y - 4 <= y < SURFACE_Y
    if foot_air >= 2 or (near_surface_climb and night_digs >= 1 and foot_air >= 1):
        if not day and can_night_mine(inv, hand) and has_pickaxe(inv, hand):
            return _night_mine_descend(self_pos, inv, recent, cands, self_info=self_info)
        if fill and not sealed and roof_fail < 2:
            return P.place('夜间封顶', fill, [sx, sy + 2, sz])
        if not day:
            return P.wait('夜间躲洞等天亮', 8)
        return None

    foot = [sx, sy - 1, sz]
    under = None
    for b in cands or []:
        if not b.get('pos'):
            continue
        if pos_key(b['pos']) == pos_key(foot):
            under = b
            break
    if under and under.get('name') in {'air', 'cave_air', 'void_air'}:
        return P.move_to(f'夜间下钻落点 y={y:.0f}', foot, range_=0, stop_on=[])
    dig_pos = list(under['pos']) if under and under.get('name') in DIGGABLE_SOFT else foot
    return P.dig(f'夜间钻地避怪 y={y:.0f}', dig_pos)


def survive_threats(self_pos, self_info, cands, recent, scene=None):
    """遇敌撤退 / 地表挖三填一。永不 attack。地下夜里不 wait。"""
    hostiles = _collect_hostiles(scene, self_info)
    hurt_flee = any(
        r.get('error') in {'interrupted', 'hurt', 'dead'}
        or 'hurt' in str(r.get('error') or '')
        for r in (recent or [])[-6:]
    )
    day = is_daytime(self_info)
    health = float(self_info.get('health') or 20)
    y = float(self_pos[1])

    nearest = None
    dist = 99.0
    if hostiles:
        nearest = min(hostiles, key=lambda e: float(e.get('dist') or 1e9))
        dist = float(nearest.get('dist') or 99)

    alert = 16 if (hurt_flee or health <= 12) else (12 if day else 10)
    if nearest and str(nearest.get('name') or '') == 'creeper':
        alert = max(alert, 14)

    flee_fails = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') in {'move_to', 'control'}
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
        and str(r.get('reason') or '').startswith('回避怪物')
    )
    raining = bool(self_info.get('raining') or self_info.get('thundering'))
    in_night_hole = any(
        str(r.get('reason') or '').startswith(('夜间钻地', '夜间封顶', '夜间躲洞', '夜间下钻'))
        for r in (recent or [])[-20:]
    )
    on_surface = y >= SURFACE_Y
    # 近身/撤失败：即使地下也挖三填一（女巫 d=2 不能只 control）
    emergency = bool(
        nearest and (
            dist <= 4.5 or (hurt_flee and dist <= 8) or (flee_fails >= 1 and dist <= 12)
        )
    )
    need_shelter = (
        (on_surface or in_night_hole or emergency)
        and (not day or raining or emergency)
        and (nearest is not None or hurt_flee or in_night_hole)
    )

    inv = (scene or {}).get('inventory') or {}
    hand = hand_name(self_info.get('hand') or self_info.get('held'))
    mine_ok = can_night_mine(inv, hand)

    # 白天困坑：破顶爬出（含新局无夜间记忆；仅开局无镐时，避免打断正常挖矿）
    path_stuck_here = sum(
        1 for r in (recent or [])[-6:]
        if r.get('action') in {'move_to', 'control'}
        and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
    )
    early = not has_pickaxe(inv, hand)
    # 开局深坑：有寻路失败/出洞痕迹/空挖 stone 时优先爬出（有镐则视为正常挖矿）
    stone_flail = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') in {'dig', 'find_blocks'}
        and (
            r.get('error') in {'nothing_to_dig', 'path_not_found', 'block_absent'}
            or 'stone' in str(r.get('reason') or '').lower()
        )
    )
    escaping = any(
        str(r.get('reason') or '').startswith(('出洞', '破顶', '探高出洞', '侧上挖出洞', '夜间钻地'))
        for r in (recent or [])[-20:]
    )
    in_pit = early and y < SURFACE_Y and (
        path_stuck_here >= 1 or in_night_hole or escaping or stone_flail >= 1
    )
    # 材料已够做石镐：夜间先让合成/放置工作台，勿空刷阶梯 move
    can_craft_stone = (
        inv.get('cobblestone', 0) >= 3
        and inv.get('stick', 0) >= 2
        and inv.get('stone_pickaxe', 0) < 1
        and (
            inv.get('crafting_table', 0) >= 1
            or wood_planks(inv) >= 4
        )
    )
    # 有镐：夜间优先下矿避夜。无镐仅木头够时——近敌才钻地，安全夜交给合成镐
    if (
        mine_ok and not day and not emergency and not can_craft_stone
        and (need_shelter or in_night_hole or on_surface)
    ):
        if in_pit and early:
            pass  # 无镐深坑仍先爬出
        elif not has_pickaxe(inv, hand) and not (
            nearest and dist <= alert
        ) and not hurt_flee and not in_night_hole:
            pass  # 安全夜：勿空手阶梯，让 decide 先 craft
        else:
            return _night_mine_descend(self_pos, inv, recent, cands, self_info=self_info)

    # 白天已出地表：清掉夜间躲洞优先级，让挖石/砍树继续
    if day and on_surface and in_night_hole and not emergency:
        return None
    if in_night_hole or in_pit or (path_stuck_here >= 2 and early and y < SURFACE_Y):
        return dig_shelter(self_pos, inv, recent, cands, self_info=self_info)

    if need_shelter and (
        in_night_hole or flee_fails >= 1 or emergency
        or not (nearest and dist <= alert)
    ):
        return dig_shelter(self_pos, inv, recent, cands, self_info=self_info)

    if nearest and (hurt_flee or dist <= alert) and flee_fails < 2 and not emergency:
        return flee_horizontal(
            f'回避怪物 {nearest.get("name")} d={dist:.0f}'
            f'{" 夜间" if not day else ""}'
            f'{" 挨打" if hurt_flee else ""}',
            self_pos, nearest['pos'], recent,
            step=10 if (hurt_flee or dist <= 8) else 6,
            stop_on=[],
        )

    if need_shelter:
        return dig_shelter(self_pos, inv, recent, cands, self_info=self_info)
    return None


# 测试兼容别名
_survive_threats = survive_threats
