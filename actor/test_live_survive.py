# -*- coding: utf-8 -*-
"""Offline tests: night/hostile survive + death deps reset."""
from __future__ import annotations

import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from actor.collect import _deps_from_inv
from actor.live_judgment import judge_iron_episode
from actor.rules_actor import (
    decide_rules, _survive_threats, decision_stall, force_unstuck_decision,
)
import json
import tempfile


def _scene(*, is_day=True, hostiles=None, y=70, blocks=None):
    return {
        'schema': 'scene/v1',
        'rev': 1,
        'updated_at': 'Z',
        'freshness': {'stale': False, 'full_perceive_at': 'Z', 'patch_at': 'Z'},
        'self': {
            'pos': [10, y, 10],
            'is_day': is_day,
            'time_of_day': 1000 if is_day else 18000,
            'health': 18,
            'food': 12,
        },
        'inventory': {},
        'threat': {'level': 'safe', 'nearest': None},
        'pois': [],
        'candidates': {
            'blocks': blocks or [
                {'id': 'b0', 'name': 'dirt', 'pos': [10, y - 1, 10]},
            ],
            'entities': hostiles or [],
            'recipes': [],
        },
        'memory': {},
    }


class TestLiveSurvive(unittest.TestCase):
    def test_flee_hostile(self):
        # 中距先撤；贴脸（d<=4.5）改挖三填一
        scene = _scene(hostiles=[{
            'id': 'e0', 'name': 'zombie', 'type': 'hostile',
            'pos': [18, 70, 10], 'dist': 8.0, 'entity_id': 1,
        }])
        d = decide_rules(
            {'subgoal_id': 'sg_obtain_log_tools', 'intent': 'obtain',
             'target': {'name': 'oak_log'}, 'hints': {}},
            scene,
            [],
        )
        self.assertEqual(d['action'], 'move_to')
        self.assertIn('回避怪物', d['reason'])

    def test_close_hostile_dig_shelter(self):
        scene = _scene(is_day=False, y=70, hostiles=[{
            'id': 'e0', 'name': 'witch', 'type': 'hostile',
            'pos': [12, 70, 10], 'dist': 2.0, 'entity_id': 1,
        }])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertEqual(d['action'], 'dig')
        self.assertTrue(str(d['reason']).startswith('夜间钻地'))

    def test_night_surface_alone_no_shelter(self):
        # 地表夜里无怪：不躲不候，继续任务
        scene = _scene(is_day=False, y=70, hostiles=[])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNone(d)

    def test_night_shelter_dig(self):
        scene = _scene(is_day=False, y=70, hostiles=[{
            'id': 'e0', 'name': 'zombie', 'type': 'hostile',
            'pos': [40, 70, 10], 'dist': 28.0, 'entity_id': 1,
        }])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNotNone(d)
        self.assertEqual(d['action'], 'dig')
        self.assertTrue(str(d['reason']).startswith('夜间钻地'))

    def test_underground_night_keeps_mining(self):
        # 地下夜里不躲洞、不等天亮
        scene = _scene(is_day=False, y=40, hostiles=[])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNone(d)

    def test_night_shelter_stops_after_shallow_hole(self):
        scene = _scene(is_day=False, y=85, hostiles=[])
        recent = [
            {'action': 'dig', 'ok': True, 'reason': f'夜间钻地避怪 y={y}'}
            for y in (90, 89, 88)
        ]
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], recent, scene,
        )
        # 挖满三格且无填充物、无镐无木 → 等天亮
        self.assertEqual(d['action'], 'wait')
        self.assertIn('等天亮', d['reason'])

    def test_night_shelter_seal_after_three_digs(self):
        scene = _scene(is_day=False, y=85, hostiles=[])
        scene['inventory'] = {'dirt': 3}
        recent = [
            {'action': 'dig', 'ok': True, 'reason': f'夜间钻地避怪 y={y}'}
            for y in (90, 89, 88)
        ]
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], recent, scene,
        )
        self.assertEqual(d['action'], 'place')
        self.assertIn('封顶', d['reason'])

    def test_night_with_pick_mines_not_wait(self):
        # 有镐：夜间下矿避夜，不 wait
        scene = _scene(is_day=False, y=70, hostiles=[{
            'id': 'e0', 'name': 'zombie', 'type': 'hostile',
            'pos': [40, 70, 10], 'dist': 28.0, 'entity_id': 1,
        }])
        scene['inventory'] = {'wooden_pickaxe': 1, 'dirt': 4}
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNotNone(d)
        self.assertNotEqual(d['action'], 'wait')
        self.assertIn('夜间下矿', d['reason'])

    def test_night_wood_stock_mines_not_wait(self):
        # 有镐+木头：安全夜也下矿；无镐安全夜应放行合成（返回 None）
        scene = _scene(is_day=False, y=70, hostiles=[])
        scene['inventory'] = {'oak_log': 8, 'wooden_pickaxe': 1}
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNotNone(d)
        self.assertNotEqual(d['action'], 'wait')
        self.assertIn('夜间下矿', d['reason'])
        scene2 = _scene(is_day=False, y=70, hostiles=[])
        scene2['inventory'] = {'oak_log': 8}
        d2 = _survive_threats(
            scene2['self']['pos'], scene2['self'],
            scene2['candidates']['blocks'], [], scene2,
        )
        self.assertIsNone(d2)

    def test_night_no_move_through_ground(self):
        scene = _scene(is_day=False, y=91, blocks=[], hostiles=[{
            'id': 'e0', 'name': 'skeleton', 'type': 'hostile',
            'pos': [50, 91, 10], 'dist': 30.0, 'entity_id': 2,
        }])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            [], [], scene,
        )
        self.assertEqual(d['action'], 'dig')
        self.assertNotEqual(d['action'], 'move_to')

    def test_night_far_zombie_digs_not_flee_loop(self):
        scene = _scene(is_day=False, y=91, hostiles=[{
            'id': 'e0', 'name': 'zombie', 'type': 'hostile',
            'pos': [40, 91, 10], 'dist': 27.0, 'entity_id': 1,
        }])
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertEqual(d['action'], 'dig')
        self.assertIn('钻地', d['reason'])

    def test_flee_path_fail_then_dig(self):
        scene = _scene(is_day=False, y=91, hostiles=[{
            'id': 'e0', 'name': 'zombie', 'type': 'hostile',
            'pos': [12, 91, 10], 'dist': 2.0, 'entity_id': 1,
        }])
        recent = [{
            'action': 'move_to', 'ok': False, 'error': 'path_not_found',
            'reason': '回避怪物 zombie d=2 夜间',
        }]
        d = _survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], recent, scene,
        )
        self.assertEqual(d['action'], 'dig')

    def test_decision_stall_unstuck(self):
        recent = [
            {'action': 'move_to', 'ok': False, 'error': 'path_not_found',
             'reason': '先到矿脉上方', 'pos': [20, 70, 10]}
        ] * 4
        self.assertTrue(decision_stall(recent, n=4))
        scene = _scene(y=70)
        d = force_unstuck_decision(scene, recent)
        # 1.3.23：解卡优先 control / 垫高，不再挖脚下
        self.assertIn(d['action'], {'control', 'posture', 'place', 'dig', 'move_to'})
        self.assertIn('空转解除', d['reason'])

    def test_unstuck_air_walk_not_redig(self):
        scene = _scene(y=40)
        # 单次空挖：走进空格
        recent = [
            {'action': 'dig', 'ok': False, 'error': 'nothing_to_dig',
             'reason': '阶梯硬推进', 'pos': [11, 40, 10]},
        ]
        d = force_unstuck_decision(scene, recent)
        self.assertEqual(d['action'], 'move_to')
        self.assertIn('走进', d['reason'])
        # 同格连空挖：换目标，禁止再挖该空气格
        recent2 = recent + [
            {'action': 'dig', 'ok': False, 'error': 'nothing_to_dig',
             'reason': '空转解除：改挖身前', 'pos': [11, 40, 10]},
        ]
        d2 = force_unstuck_decision(scene, recent2)
        self.assertIn(d2['action'], {'find_blocks', 'dig', 'control', 'move_to'})
        if d2['action'] == 'dig':
            self.assertNotEqual(d2['args']['pos'], [11, 40, 10])

    def test_climb_underfoot(self):
        from actor.strategy.climb import climb_up
        d = climb_up([10.5, 58, 10.5], {'dirt': 3}, recent=[], cands=[])
        self.assertEqual(d['action'], 'posture')
        d2 = climb_up(
            [10.5, 58, 10.5], {'dirt': 3},
            recent=[{'reason': '脚下起跳', 'ok': True, 'action': 'posture'}],
            cands=[],
        )
        self.assertEqual(d2['action'], 'place')
        self.assertEqual(d2['args']['pos'][1], 58)

    def test_climb_skips_stale_head_air(self):
        from actor.strategy.climb import climb_up
        head = [10, 60, 10]
        d = climb_up(
            [10.5, 58.1, 10.5], {'gravel': 3},
            recent=[{
                'action': 'dig', 'ok': False, 'error': 'nothing_to_dig',
                'reason': '出洞：跳搭前挖头顶', 'pos': head,
            }],
            cands=[{'name': 'stone', 'pos': head}],
        )
        self.assertEqual(d['action'], 'posture')
        d2 = climb_up(
            [10.5, 58.1, 10.5], {'gravel': 3},
            recent=[
                {
                    'action': 'dig', 'ok': False, 'error': 'nothing_to_dig',
                    'reason': '出洞：跳搭前挖头顶', 'pos': head,
                },
                {'reason': '出洞：脚下起跳', 'ok': True, 'action': 'posture'},
            ],
            cands=[{'name': 'stone', 'pos': head}],
        )
        self.assertEqual(d2['action'], 'place')

    def test_empty_pit_stair_not_far_dig(self):
        # 空包深坑：先探/清邻阶身+头，禁止对 y+5 盲挖后 move
        from actor.strategy.survive import dig_shelter
        pos = [10.5, 55.2, 10.5]
        recent = [
            {'action': 'get_block', 'ok': True, 'reason': '破顶探顶',
             'pos': [10, 57, 10], 'block_name': 'air'},
            {'action': 'get_block', 'ok': True, 'reason': '破头顶探顶',
             'pos': [10, 56, 10], 'block_name': 'air'},
            {'action': 'get_block', 'ok': True, 'reason': '探高出洞踏步',
             'pos': [11, 55, 10], 'block_name': 'stone'},
            {'action': 'get_block', 'ok': True, 'reason': '探高出洞 y+1',
             'pos': [11, 56, 10], 'block_name': 'stone'},
        ]
        d = dig_shelter(pos, {}, recent, [], self_info={'is_day': True})
        self.assertEqual(d['action'], 'dig')
        self.assertIn('侧上挖出洞', d['reason'])
        self.assertEqual(d['args']['pos'], [11, 56, 10])

    def test_approach_ore_above_not_descend(self):
        from actor.strategy.mobility import approach
        from actor.strategy.mine import chase_ore
        self_pos = [2240, 52, 3400]
        ore = {'name': 'iron_ore', 'pos': [2244, 56, 3392]}
        ore_deep = {'name': 'iron_ore', 'pos': [2241, 30, 3398]}
        recent = [
            {'action': 'move_to', 'error': 'path_not_found', 'reason': '靠近后挖 iron_ore',
             'pos': [2242, 54, 3398]},
            {'action': 'move_to', 'error': 'no_progress', 'reason': '靠近后挖 iron_ore',
             'pos': [2242, 54, 3398]},
        ]
        d = approach(
            '靠近后挖 iron_ore', self_pos, ore['pos'], recent,
            inv={'dirt': 8, 'cobblestone': 4},
            cands=[ore, ore_deep, {'name': 'stone', 'pos': [2241, 54, 3399]}],
        )
        self.assertIsNotNone(d)
        self.assertNotIn('下坡', str(d.get('reason') or ''))
        d2 = chase_ore(
            self_pos,
            [ore, ore_deep, {'name': 'stone', 'pos': [2241, 53, 3399]}],
            set(), set(), recent,
            ore_types=['iron_ore'], inv={'dirt': 8, 'cobblestone': 4, 'stone_pickaxe': 1},
            hand='stone_pickaxe',
        )
        self.assertIsNotNone(d2)
        self.assertNotIn('下坡', str(d2.get('reason') or ''))
        # 不应去追 y=30 的远低矿
        pos = (d2.get('args') or {}).get('pos')
        if pos is not None:
            self.assertGreaterEqual(float(pos[1]), 48.0)

    def test_hand_pickaxe_not_early_pit(self):
        # 背包空但手持石镐：夜间应下矿，勿当开局无镐爬地表
        from actor.strategy.survive import can_night_mine, survive_threats
        self.assertTrue(can_night_mine({'dirt': 1}, hand='stone_pickaxe'))
        self.assertFalse(can_night_mine({'dirt': 1}, hand=None))
        scene = _scene(y=59)
        scene['self']['is_day'] = False
        scene['self']['hand'] = 'stone_pickaxe'
        scene['inventory'] = {'dirt': 1}
        recent = [
            {'action': 'dig', 'reason': '破顶出洞', 'ok': True, 'pos': [10, 61, 10]},
            {'action': 'get_block', 'reason': '破顶探顶', 'ok': True, 'pos': [10, 61, 10]},
        ]
        d = survive_threats(
            scene['self']['pos'], scene['self'],
            scene.get('candidates', {}).get('blocks') or [],
            recent, scene=scene,
        )
        reason = str((d or {}).get('reason') or '')
        self.assertFalse(reason.startswith(('破顶', '探高', '侧上挖出洞', '出洞')))

    def test_water_place_exhausted_opens_path(self):
        # 水中三格 place 都失败后应开路/短冲，禁止掉进平巷
        from actor.strategy.mine import chase_ore
        self_pos = [2262.5, 48.2, 3373.0]
        ore = {'name': 'iron_ore', 'pos': [2265, 50, 3371]}
        recent = [
            {'action': 'place', 'error': 'occupied', 'reason': '水中垫步 cobblestone',
             'pos': [2262, 48, 3372]},
            {'action': 'place', 'error': 'occupied', 'reason': '水中垫步 cobblestone',
             'pos': [2262, 48, 3372]},
            {'action': 'place', 'error': 'occupied', 'reason': '水中垫阶 cobblestone',
             'pos': [2262, 49, 3372]},
            {'action': 'place', 'error': 'occupied', 'reason': '水中垫阶 cobblestone',
             'pos': [2262, 49, 3372]},
            {'action': 'place', 'error': 'blocked_by_self', 'reason': '水中垫脚下 cobblestone',
             'pos': [2262, 48, 3373]},
            {'action': 'place', 'error': 'blocked_by_self', 'reason': '水中垫脚下 cobblestone',
             'pos': [2262, 48, 3373]},
        ]
        d = chase_ore(
            self_pos,
            [ore, {'name': 'stone', 'pos': [2263, 48, 3372]}],
            set(), set(), recent,
            ore_types=['iron_ore'],
            inv={'cobblestone': 20, 'stone_pickaxe': 1},
            hand='stone_pickaxe',
            self_info={'in_water': True, 'oxygen': 400},
        )
        self.assertIsNotNone(d)
        reason = str(d.get('reason') or '')
        self.assertNotIn('平巷', reason)
        self.assertTrue(
            '水中' in reason or d['action'] in {'look', 'dig', 'control'},
        )

    def test_chase_climb_fail_breaks_to_tunnel(self):
        # 追矿上爬 place/挖头顶连败后应改冲或平巷，勿再原地 place
        from actor.strategy.mine import chase_ore
        self_pos = [2262.7, 47.0, 3373.7]
        ore = {'name': 'iron_ore', 'pos': [2265, 50, 3371]}
        head = [2262, 49, 3373]
        recent = [
            {'action': 'place', 'error': 'occupied', 'reason': '追矿上爬v2：旁侧垫高',
             'pos': [2263, 47, 3373]},
            {'action': 'place', 'error': 'occupied', 'reason': '追矿上爬v2：旁侧垫高',
             'pos': [2261, 47, 3373]},
            {'action': 'place', 'error': 'blocked_by_self', 'reason': '追矿上爬v2：脚下垫高',
             'pos': [2262, 47, 3373]},
            {'action': 'dig', 'error': 'nothing_to_dig', 'reason': '追矿挖头顶v2 iron_ore',
             'pos': head},
        ]
        cands = [
            ore,
            {'name': 'stone', 'pos': [2263, 47, 3373]},
            {'name': 'stone', 'pos': [2263, 48, 3373]},
            {'name': 'air', 'pos': head},
        ]
        d = chase_ore(
            self_pos, cands, set(), set(), recent,
            ore_types=['iron_ore'],
            inv={'cobblestone': 12, 'stone_pickaxe': 1},
            hand='stone_pickaxe',
        )
        self.assertIsNotNone(d)
        reason = str(d.get('reason') or '')
        self.assertNotIn('上爬v2：旁侧', reason)
        self.assertNotIn('上爬v2：脚下', reason)
        self.assertNotEqual(
            (d.get('action'), reason.startswith('追矿挖头顶v2')),
            ('dig', True),
        )
        self.assertTrue(
            d['action'] in {'control', 'dig', 'get_block', 'move_to'}
            or '平巷' in reason
            or '改冲' in reason
            or '上跳' in reason,
        )

    def test_stair_deep_ore_no_far_approach(self):
        # 仅见 y-17 铁矿：挖阶梯/脚下，禁止对远 y approach 寻路
        from actor.strategy.mine import stair_descend
        self_pos = [2241.5, 47, 3397.5]
        ore = {'name': 'iron_ore', 'pos': [2241, 30, 3398]}
        recent = [
            {'action': 'dig', 'error': 'nothing_to_dig', 'reason': '阶梯挖头前',
             'pos': [2241, 48, 3398]},
            {'action': 'dig', 'error': 'nothing_to_dig', 'reason': '阶梯挖身前',
             'pos': [2241, 47, 3398]},
            {'action': 'move_to', 'error': 'path_not_found', 'reason': '阶梯走下去',
             'pos': [2245, 46, 3398]},
        ]
        d = stair_descend(self_pos, [ore], set(), recent=recent, ore_types=['iron_ore'])
        self.assertIsNotNone(d)
        self.assertNotIn('下坡靠近', str(d.get('reason') or ''))
        self.assertNotIn('下坡走近', str(d.get('reason') or ''))
        pos = (d.get('args') or {}).get('pos')
        if d['action'] == 'move_to' and pos is not None:
            self.assertLessEqual(abs(float(pos[1]) - 47.0), 2.0)
        if d['action'] == 'dig' and pos is not None:
            self.assertGreaterEqual(float(pos[1]), 45.0)

    def test_wood_prefers_low_log_after_high_fail(self):
        from actor.strategy.wood import bootstrap_wood
        self_pos = [2246.5, 65, 3395.5]
        cands = [
            {'name': 'spruce_log', 'pos': [2246, 71, 3395]},
            {'name': 'spruce_log', 'pos': [2246, 66, 3395]},
            {'name': 'spruce_log', 'pos': [2246, 64, 3395]},
        ]
        recent = [
            {'action': 'dig', 'error': 'path_not_found', 'reason': '挖掘原木',
             'pos': [2246, 71, 3395]},
            {'action': 'dig', 'error': 'path_not_found', 'reason': '挖掘原木',
             'pos': [2246, 69, 3395]},
        ]
        d = bootstrap_wood(self_pos, cands, set(), set(), recent, inv={'dirt': 2})
        self.assertEqual(d['action'], 'dig')
        pos = (d.get('args') or {}).get('pos')
        self.assertIsNotNone(pos)
        self.assertLessEqual(float(pos[1]), 66.0)

    def test_log_gather_yields_to_craft_after_dig_fail(self):
        # 已有原木且挖树连败：decide 应先合成木板/镐，勿继续空挖
        from actor.strategy.decide import decide_rules
        scene = _scene(y=67)
        scene['self']['is_day'] = False
        scene['inventory'] = {'spruce_log': 7, 'stick': 1}
        scene['candidates'] = {'blocks': [
            {'name': 'spruce_log', 'pos': [10, 71, 10]},
        ]}
        recent = [
            {'action': 'dig', 'error': 'path_not_found', 'reason': '挖掘原木',
             'pos': [10, 71, 10]},
            {'action': 'dig', 'error': 'nothing_to_dig', 'reason': '挖掘原木',
             'pos': [10, 70, 10]},
        ]
        sg = {
            'intent': 'obtain', 'subgoal_id': 'sg_obtain_log_tools',
            'target': {'kind': 'item', 'name': 'oak_log', 'count': 8},
        }
        d = decide_rules(sg, scene, recent)
        self.assertIsNotNone(d)
        self.assertEqual(d['action'], 'craft', msg=str(d))
        self.assertIn(
            'planks',
            str((d.get('args') or {}).get('item') or '') + str(d.get('reason') or ''),
        )

    def test_wood_stock_after_wooden_pickaxe(self):
        from actor.rules_planner import next_subgoal, TASK_IRON
        progress = {
            'inventory_key': {
                'wooden_pickaxe': 1, 'oak_planks': 4, 'oak_log': 1, 'stick': 2,
            },
            'deps': {},
            'flags': [],
            'rev': 1,
        }
        sg = next_subgoal(progress, task=TASK_IRON)
        self.assertIsNotNone(sg)
        sid = sg.get('subgoal_id') or sg.get('id')
        self.assertIn(sid, {'sg_obtain_log_stock', 'sg_craft_planks_stock'})

    def test_deps_reset_after_death(self):
        prev = _deps_from_inv({'stone_pickaxe': 1, 'oak_log': 3})
        self.assertTrue(prev['have_stone_pickaxe'])
        empty = _deps_from_inv({}, prev, sticky_tools=False)
        self.assertFalse(empty['have_stone_pickaxe'])
        sticky = _deps_from_inv({}, prev, sticky_tools=True)
        self.assertTrue(sticky['have_stone_pickaxe'])

    def test_judge_rejects_died_empty(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'ep.jsonl'
            events = [
                {'type': 'meta', 'env': {'keep_inventory': False}},
                {
                    'type': 'complete', 'ok': True, 'flags': ['died'],
                    'final_inventory': {'dirt': 2},
                    'judgment': {'deaths': 1},
                },
            ]
            p.write_text('\n'.join(json.dumps(e) for e in events) + '\n', encoding='utf-8')
            j = judge_iron_episode(p)
            self.assertEqual(j['verdict'], 'reject')


if __name__ == '__main__':
    unittest.main()
