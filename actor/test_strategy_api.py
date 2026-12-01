# -*- coding: utf-8 -*-
"""Offline tests for API 1.3.23 strategy primitives."""
from __future__ import annotations

import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from actor.strategy.climb import climb_up
from actor.strategy.mine import stair_descend
from actor.strategy.mobility import dig_or_approach
from actor.strategy.survive import survive_threats
from actor.strategy.craft_smelt import craft_with_table
from actor.strategy.unstuck import force_unstuck_decision
from tripartite.actor import validate_action_shape
from tripartite.subgoal import ContractError


def _scene(*, is_day=True, y=70, hostiles=None, inv=None):
    return {
        'self': {
            'pos': [10.5, y, 10.5],
            'is_day': is_day,
            'health': 18,
            'jumping': False,
        },
        'inventory': inv or {},
        'candidates': {
            'blocks': [{'id': 'b0', 'name': 'dirt', 'pos': [10, y - 1, 10]}],
            'entities': hostiles or [],
        },
    }


class TestStrategyApi(unittest.TestCase):
    def test_control_look_shape(self):
        validate_action_shape('control', {'forward': True, 'ms': 300})
        validate_action_shape('look', {'yaw': 1.0, 'pitch': 0.0})
        validate_action_shape('look', {'x': 1, 'y': 2, 'z': 3})
        with self.assertRaises(ContractError):
            validate_action_shape('control', {'ms': 300})

    def test_climb_jump_then_place(self):
        d1 = climb_up([10.5, 58, 10.5], {'dirt': 4}, recent=[], cands=[])
        self.assertEqual(d1['action'], 'posture')
        self.assertTrue(d1['args'].get('jump'))
        d2 = climb_up(
            [10.5, 58, 10.5], {'dirt': 4},
            recent=[{'reason': '脚下起跳', 'ok': True, 'action': 'posture'}],
            cands=[],
        )
        self.assertEqual(d2['action'], 'place')
        self.assertEqual(d2['args']['pos'], [10, 58, 10])

    def test_stair_sequence(self):
        # 候选实心才挖；无候选则直接走，禁止盲挖空气
        d_air = stair_descend([10.5, 64, 10.5], [], set(), recent=[])
        self.assertEqual(d_air['action'], 'move_to')
        cands = [
            {'name': 'stone', 'pos': [11, 65, 10]},
            {'name': 'stone', 'pos': [11, 64, 10]},
            {'name': 'stone', 'pos': [11, 63, 10]},
        ]
        d = stair_descend([10.5, 64, 10.5], cands, set(), recent=[])
        self.assertEqual(d['action'], 'dig')
        self.assertIn('阶梯', d['reason'])

    def test_underground_night_no_wait(self):
        scene = _scene(is_day=False, y=40)
        d = survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertIsNone(d)

    def test_surface_hostile_digs(self):
        scene = _scene(is_day=False, y=70, hostiles=[{
            'name': 'zombie', 'type': 'hostile', 'pos': [40, 70, 10], 'dist': 28,
        }])
        d = survive_threats(
            scene['self']['pos'], scene['self'],
            scene['candidates']['blocks'], [], scene,
        )
        self.assertEqual(d['action'], 'dig')

    def test_craft_moves_before_far_table(self):
        # 远台（>16）放弃追赶：有木则就地做台，否则仍可能 craft 缺料路径
        inv = {'cobblestone': 3, 'stick': 2, 'oak_planks': 4}
        cands = [{'name': 'crafting_table', 'pos': [100, 64, 100]}]
        d = craft_with_table('stone_pickaxe', 1, inv, cands, [10, 64, 10], recent=[])
        self.assertIn(d['action'], {'craft', 'place', 'move_to', 'control'})
        if d['action'] == 'craft':
            self.assertTrue(
                'crafting_table' in str(d.get('reason') or '')
                or '工作台' in str(d.get('reason') or '')
                or (d.get('args') or {}).get('item') == 'crafting_table'
                or (d.get('args') or {}).get('recipe') == 'crafting_table'
            )

    def test_dig_unconfirmed_look(self):
        block = {'name': 'stone', 'pos': [12, 64, 10]}
        recent = [{
            'action': 'dig', 'ok': False, 'error': 'dig_unconfirmed',
            'pos': [12, 64, 10],
        }]
        d = dig_or_approach('挖石', [10.5, 64, 10.5], block, recent)
        self.assertEqual(d['action'], 'look')

    def test_unstuck_uses_control(self):
        scene = _scene(y=70)
        recent = [
            {'action': 'move_to', 'ok': False, 'error': 'path_not_found',
             'reason': '先到矿脉上方', 'pos': [20, 70, 10]}
        ] * 4
        d = force_unstuck_decision(scene, recent)
        self.assertIn(d['action'], {'control', 'posture', 'place', 'dig', 'move_to'})
        self.assertIn('空转解除', d['reason'])


if __name__ == '__main__':
    unittest.main()
