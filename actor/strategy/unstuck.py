# -*- coding: utf-8 -*-
"""空转检测与 API 对齐解卡：control / climb，禁止挖脚下越挖越深。"""
from __future__ import annotations

from .climb import climb_up
from . import primitives as P
from .util import floor_pos, fill_item, pos_key, yaw_toward


def decision_stall(recent, *, n=5):
    recent = recent or []
    if len(recent) < n:
        return False
    tail = recent[-n:]
    keys = [
        (r.get('action'), str(r.get('reason') or '')[:48], r.get('error'))
        for r in tail
    ]
    if len(set(keys)) == 1 and keys[0][2]:
        return True
    # 同成功 find_blocks 刷屏
    if all(r.get('action') == 'find_blocks' and r.get('ok') for r in tail):
        return True
    return False


def force_unstuck_decision(scene, recent=None):
    self_info = (scene or {}).get('self') or {}
    self_pos = self_info.get('pos') or [0, 64, 0]
    sx, sy, sz = floor_pos(self_pos)
    recent = recent or []
    inv = (scene or {}).get('inventory') or {}
    cands = ((scene or {}).get('candidates') or {}).get('blocks') or []
    last = recent[-1] if recent else None
    unstuck_n = sum(
        1 for r in recent[-10:]
        if str(r.get('reason') or '').startswith('空转解除')
    )

    place_fails = sum(
        1 for r in recent[-8:]
        if r.get('action') == 'place' and r.get('error')
    )

    # 刚挖到空气：禁止再挖同一过期候选；换邻格 / 搜石 / 短冲
    if last and last.get('action') == 'dig' and last.get('error') in {
        'nothing_to_dig', 'block_absent',
    }:
        air_pos = last.get('pos')
        dug_air = {
            pos_key(r.get('pos'))
            for r in recent[-20:]
            if r.get('action') == 'dig'
            and r.get('error') in {'nothing_to_dig', 'block_absent'}
        }
        # 同格空挖≥2：换向，勿信过期 stone 候选
        same_air = sum(
            1 for r in recent[-8:]
            if r.get('action') == 'dig'
            and r.get('error') in {'nothing_to_dig', 'block_absent'}
            and pos_key(r.get('pos')) == pos_key(air_pos)
        )
        if same_air >= 2 or unstuck_n >= 1:
            near_solid = [
                b for b in cands
                if b.get('pos') and b.get('name') not in ('air', 'cave_air', 'void_air', 'water', 'lava')
                and pos_key(b['pos']) not in dug_air
                and abs(int(b['pos'][0]) - sx) + abs(int(b['pos'][2]) - sz) <= 3
                and int(b['pos'][1]) >= sy - 1
            ]
            if near_solid:
                hit = min(
                    near_solid,
                    key=lambda b: (b['pos'][0] - sx) ** 2 + (b['pos'][2] - sz) ** 2,
                )
                return P.dig(f'空转解除：挖 {hit.get("name")}', hit['pos'])
            if unstuck_n < 3:
                return P.find_blocks(
                    '空转解除：搜石头',
                    ['stone', 'cobblestone', 'cobbled_deepslate', 'deepslate'],
                    radius=24,
                )
            return P.control(
                '空转解除：control 换向',
                forward=True, jump=True,
                yaw=(unstuck_n + 1) * 1.1, ms=450, stop_on=[],
            )
        if isinstance(air_pos, list) and int(air_pos[1]) <= sy:
            return P.move_to(
                '空转解除：走进挖空格',
                [int(air_pos[0]), int(air_pos[1]), int(air_pos[2])],
                range_=0, stop_on=[], timeout=8000,
            )
        offs = ((1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1), (1, 1, 0), (1, 0, 1))
        dx, dy, dz = offs[unstuck_n % len(offs)]
        cell = [sx + dx, sy + dy, sz + dz]
        if pos_key(cell) not in dug_air:
            return P.dig('空转解除：改挖邻格', cell)

    # path 失败且邻格有实心：挖开，勿空刷 control；禁止挖脚下支撑
    if last and last.get('action') in {'move_to', 'control'} and last.get('error') in {
        'path_not_found', 'no_progress', 'stalled',
    }:
        dug_air = {
            pos_key(r.get('pos'))
            for r in recent[-10:]
            if r.get('action') == 'dig'
            and r.get('error') in {'nothing_to_dig', 'block_absent'}
        }
        near_solid = [
            b for b in cands
            if b.get('pos') and b.get('name') not in ('air', 'cave_air', 'void_air', 'water', 'lava')
            and abs(int(b['pos'][0]) - sx) + abs(int(b['pos'][2]) - sz) <= 2
            and int(b['pos'][1]) >= sy  # 同层或更高，不挖脚底
            and pos_key(b['pos']) not in dug_air
        ]
        if near_solid:
            hit = min(
                near_solid,
                key=lambda b: (b['pos'][0] - sx) ** 2 + (b['pos'][2] - sz) ** 2,
            )
            return P.dig(f'空转解除：挖挡路 {hit.get("name")}', hit['pos'])

    # 垫高/放置连败 → control，禁止同格 place 空刷
    if unstuck_n >= 1 or place_fails >= 1:
        if last and last.get('action') == 'place' and last.get('error') == 'occupied' and last.get('pos'):
            return P.dig('空转解除：挖占用格', last['pos'])
        yaw = 0.0
        if last and isinstance(last.get('pos'), list):
            yaw = yaw_toward(self_pos, last['pos'])
        return P.control(
            '空转解除：control 换向',
            forward=True, jump=True, yaw=yaw + max(unstuck_n, 1) * 0.9,
            ms=450, stop_on=[],
        )

    if unstuck_n == 0 and fill_item(inv) and place_fails < 1:
        pillar = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
        if pillar and pillar.get('action') == 'posture':
            d = dict(pillar)
            d['reason'] = '空转解除：' + str(pillar.get('reason') or '脚下起跳')
            return d

    if last and last.get('error') == 'dig_unconfirmed' and last.get('pos'):
        return P.look('空转解除：看向未确认格', pos=last['pos'])

    if last and last.get('action') == 'place' and last.get('error') in {
        'no_support', 'occupied', 'place_failed', 'blocked_by_self',
    }:
        if fill_item(inv):
            pillar = climb_up(self_pos, inv, recent=recent, cands=cands, self_info=self_info)
            if pillar:
                d = dict(pillar)
                d['reason'] = '空转解除：' + str(pillar.get('reason') or '脚下垫高')
                return d
        pos = last.get('pos')
        if isinstance(pos, list) and int(pos[1]) >= sy:
            return P.dig('空转解除：清放置格', pos)

    if last and last.get('action') == 'move_to' and last.get('error') in {
        'path_not_found', 'no_progress', 'stalled',
    }:
        yaw = yaw_toward(self_pos, last.get('pos') or [sx + 2, sy, sz])
        return P.control('空转解除：control 前进', forward=True, yaw=yaw, ms=400, stop_on=[])

    if last and last.get('action') == 'dig' and last.get('error') == 'path_not_found':
        offs = ((1, 0, 0), (0, 0, 1), (-1, 0, 0), (0, 0, -1), (1, 1, 0), (1, 0, 1))
        dx, dy, dz = offs[unstuck_n % len(offs)]
        return P.dig('空转解除：改挖邻格', [sx + dx, sy + dy, sz + dz])

    if last and last.get('action') == 'craft' and last.get('error') in {
        'path_not_found', 'need_crafting_table', 'no_window',
    }:
        return P.control('空转解除：贴近再合成', forward=True, ms=350, stop_on=[])

    return P.control(
        '空转解除：短冲换环境',
        forward=True, yaw=unstuck_n * 1.1, ms=400, stop_on=[],
    )
