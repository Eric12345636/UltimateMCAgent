# -*- coding: utf-8 -*-
"""开局找树。"""
from __future__ import annotations

from .constants import LOG_TYPES, SAFE_SPAWN_R
from . import primitives as P
from .climb import climb_up
from .mobility import approach, dig_or_approach
from .util import dist3, fill_item, pick_blocks, pos_key, spawn_r


def bootstrap_wood(self_pos, cands, bad_pos, stuck_move, recent, inv=None, self_info=None):
    inv = inv or {}
    from .util import wood_logs
    # 寻路/空挖失败的原木格：换下一棵，禁止连刷
    path_fail = {
        pos_key(r.get('pos'))
        for r in (recent or [])[-16:]
        if r.get('action') == 'dig'
        and r.get('error') in {
            'path_not_found', 'out_of_reach', 'too_far', 'nothing_to_dig',
            'block_absent',
        }
    }
    # 已有较多原木且连败：停砍，交还 decide 去合成
    high_fail_pre = sum(
        1 for r in (recent or [])[-10:]
        if r.get('action') == 'dig'
        and '挖掘原木' in str(r.get('reason') or '')
        and r.get('error') in {
            'path_not_found', 'out_of_reach', 'too_far', 'nothing_to_dig',
        }
    )
    if wood_logs(inv) >= 6 and high_fail_pre >= 2:
        return None
    # 优先近树；mock/保护区外再选远的
    logs = pick_blocks(cands, LOG_TYPES, bad_pos, stuck_move, self_pos, min_spawn_r=0)
    logs = [b for b in logs if pos_key(b.get('pos')) not in path_fail]
    near = [b for b in logs if dist3(self_pos, b['pos']) <= 16]
    if near:
        logs = near
    elif spawn_r(self_pos) < SAFE_SPAWN_R:
        far = pick_blocks(
            cands, LOG_TYPES, bad_pos, stuck_move, self_pos, min_spawn_r=SAFE_SPAWN_R,
        )
        far = [b for b in far if pos_key(b.get('pos')) not in path_fail]
        if far:
            logs = far
    if not logs:
        finds = sum(1 for r in (recent or [])[-4:] if r.get('action') == 'find_blocks')
        if finds < 2:
            return P.find_blocks('搜索原木', LOG_TYPES, radius=64)
        from .util import floor_pos
        sx, sy, sz = floor_pos(self_pos)
        path_n = sum(
            1 for r in (recent or [])[-6:]
            if r.get('action') in {'move_to', 'control'}
            and str(r.get('reason') or '').startswith('探路找树')
            and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
        )
        # 困在洞里 / 寻路失败：先破顶或垫高，禁止空刷探路
        if path_n >= 2:
            if fill_item(inv):
                up = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
                if up:
                    return up
            return P.dig('探路破顶', [sx, sy + 2, sz])
        if path_n >= 1:
            return P.control('探路找树：短冲', forward=True, jump=True, ms=400, stop_on=[])
        return P.move_to('探路找树', [sx + 8, sy, sz + 4], range_=2, allow_partial=True)

    # 先砍低处树干：同层/略高优先，禁止专挑树冠导致 dig|path_not_found
    logs.sort(key=lambda b: (
        0 if abs(float(b['pos'][1]) - float(self_pos[1])) <= 1.5 else 1,
        abs(float(b['pos'][1]) - float(self_pos[1])),
        float(b['pos'][1]),
        dist3(self_pos, b['pos']),
    ))
    # 连败过高位：强制改砍最低原木
    high_fail = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') == 'dig'
        and '挖掘原木' in str(r.get('reason') or '')
        and r.get('error') in {'path_not_found', 'out_of_reach', 'too_far', 'nothing_to_dig'}
    )
    if high_fail >= 2:
        logs = sorted(logs, key=lambda b: (float(b['pos'][1]), dist3(self_pos, b['pos'])))

    for hit in logs[:6]:
        # 仅当目标只比自身高 2～3 且近距时垫高；更高改选下一低原木
        dy = float(hit['pos'][1]) - float(self_pos[1])
        if 2.0 <= dy <= 3.5 and fill_item(inv) and dist3(self_pos, hit['pos']) <= 4:
            climb_fails = sum(
                1 for r in (recent or [])[-8:]
                if str(r.get('reason') or '').startswith(('脚下', '爬树', '跳搭'))
                and r.get('error')
            )
            if climb_fails < 3:
                up = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
                if up:
                    return up
        if dy > 3.5:
            continue
        d = dig_or_approach(
            '挖掘原木', self_pos, hit, recent,
            inv=inv, cands=cands, self_info=self_info,
        )
        if d:
            return d
    # 只见高树干：先走到树下再垫高，勿直接换搜空转
    from .util import floor_pos, yaw_toward
    sx, sy, sz = floor_pos(self_pos)
    high = [
        b for b in logs
        if float(b['pos'][1]) - float(self_pos[1]) > 3.5
    ]
    if high:
        # 按树柱（xz）聚合，优先最近且近期未连败的一棵
        cols = {}
        for b in high:
            key = (int(b['pos'][0]), int(b['pos'][2]))
            cols.setdefault(key, []).append(b)
        under_fail_all = sum(
            1 for r in (recent or [])[-10:]
            if any(
                k in str(r.get('reason') or '')
                for k in ('走到树下', '冲向树下', '树下开路', '爬树')
            )
            and r.get('error') in {
                'path_not_found', 'no_progress', 'stalled', 'nothing_to_dig',
            }
        )
        # 连败后换下一棵树柱
        col_keys = sorted(
            cols.keys(),
            key=lambda k: dist3(self_pos, [k[0], sy, k[1]]),
        )
        if under_fail_all >= 4:
            col_keys = col_keys[1:] + col_keys[:1]
        ck = col_keys[0]
        hit = min(cols[ck], key=lambda b: float(b['pos'][1]))
        under = [ck[0], sy, ck[1]]
        if abs(float(self_pos[0]) - under[0]) + abs(float(self_pos[2]) - under[2]) > 2.5:
            if under_fail_all < 2:
                return P.move_to(
                    '走到树下', under, range_=1, allow_partial=True, timeout=10000,
                )
            mid = []
            for b in cands or []:
                if not b.get('pos') or b.get('name') in {
                    'air', 'cave_air', 'water', 'lava',
                }:
                    continue
                if dist3(self_pos, b['pos']) > 3.2:
                    continue
                if dist3(b['pos'], under) >= dist3(self_pos, under) - 0.2:
                    continue
                mid.append(b)
            if mid and under_fail_all < 6:
                mid.sort(key=lambda b: dist3(self_pos, b['pos']))
                return P.dig(f'树下开路 {mid[0].get("name")}', mid[0]['pos'])
            if under_fail_all >= 3:
                # 短冲也走不动：挖脚下/邻格脱困（此处常悬空/卡方块）
                for cell, label in (
                    ([sx, sy - 1, sz], '树卡挖脚下'),
                    ([sx + 1, sy, sz], '树卡挖身前'),
                    ([sx - 1, sy, sz], '树卡挖身后'),
                    ([sx, sy, sz + 1], '树卡挖侧'),
                    ([sx, sy, sz - 1], '树卡挖侧2'),
                    ([sx, sy + 1, sz], '树卡挖头'),
                ):
                    dug = sum(
                        1 for r in (recent or [])[-8:]
                        if r.get('action') == 'dig'
                        and pos_key(r.get('pos')) == pos_key(cell)
                    )
                    if dug < 1:
                        return P.dig(label, cell)
            return P.control(
                '冲向树下',
                forward=True, jump=True,
                yaw=yaw_toward(self_pos, under) + 0.9 * (under_fail_all % 4),
                ms=550, stop_on=[],
            )
        if fill_item(inv):
            up = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
            if up:
                d = dict(up)
                d['reason'] = '爬树：' + str(up.get('reason') or '垫高')
                return d
        return P.control(
            '爬树短跳',
            forward=True, jump=True,
            yaw=yaw_toward(self_pos, hit['pos']),
            ms=500, stop_on=[],
        )
    # 当前树不可达：先挪位再换搜，禁止原地空刷 find_blocks
    swap_n = sum(
        1 for r in (recent or [])[-8:]
        if r.get('action') == 'find_blocks'
        and '换树' in str(r.get('reason') or '')
    )
    if swap_n >= 2:
        # 轮换四向远挪，避免总往同一侧 path_not_found
        dirs = ((16, 10), (-16, 10), (16, -10), (-18, -8), (24, 0), (0, 24))
        di = swap_n % len(dirs)
        dest = [sx + dirs[di][0], sy, sz + dirs[di][1]]
        move_n = sum(
            1 for r in (recent or [])[-8:]
            if (
                '换树挪位' in str(r.get('reason') or '')
                or '换树短冲' in str(r.get('reason') or '')
            )
            and r.get('error') in {'path_not_found', 'no_progress', 'stalled'}
        )
        if move_n >= 2:
            # 身前挡路则挖；否则换 yaw 短冲
            body = [sx + (1 if dirs[di][0] >= 0 else -1), sy, sz]
            if any(
                b.get('pos') and pos_key(b['pos']) == pos_key(body)
                and b.get('name') not in {'air', 'cave_air', 'water'}
                for b in (cands or [])
            ):
                return P.dig('换树清障', body)
            return P.control(
                '换树短冲',
                forward=True, jump=True,
                yaw=yaw_toward(self_pos, dest) + 0.7 * (move_n % 3),
                ms=550, stop_on=[],
            )
        return P.move_to('换树挪位', dest, range_=3, allow_partial=True, timeout=10000)
    return P.find_blocks('换树搜索原木', LOG_TYPES, radius=64)
