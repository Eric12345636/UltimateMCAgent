import json
import tempfile
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.actor import validate_actor_action
from tripartite.scene import empty_scene, apply_full_perceive
from tripartite.trajectory import TrajectoryWriter, load_episode
from tripartite.subgoal import ContractError


class TestActor(unittest.TestCase):
    def setUp(self):
        self.scene = apply_full_perceive(
            empty_scene(),
            blocks=[{'id': 'b0', 'name': 'oak_log', 'pos': [3, 64, 4], 'dist': 2.8}],
            entities=[{'entity_id': 12, 'name': 'zombie', 'dist': 5.0}],
            recipes=[{'id': 'r0', 'item': 'oak_planks', 'feasible': True}],
            pois=[],
        )

    def test_dig_grounded(self):
        d = {'reason': '砍树', 'action': 'dig', 'args': {'pos': [3, 64, 4], 'collect': True}}
        validate_actor_action(d, self.scene)

    def test_dig_ungrounded(self):
        d = {'reason': '瞎挖', 'action': 'dig', 'args': {'pos': [99, 64, 99]}}
        with self.assertRaises(ContractError):
            validate_actor_action(d, self.scene)

    def test_craft_no_pos(self):
        d = {'reason': '合成', 'action': 'craft', 'args': {'item': 'oak_planks', 'count': 4}}
        validate_actor_action(d, self.scene)

    def test_admin_blocked(self):
        with self.assertRaises(ContractError):
            validate_actor_action(
                {'reason': 'x', 'action': 'stop', 'args': {}},
                self.scene,
            )

    def test_allowlist(self):
        d = {'reason': '刚观察到', 'action': 'dig', 'args': {'pos': [9, 70, 1]}}
        with self.assertRaises(ContractError):
            validate_actor_action(d, self.scene)
        validate_actor_action(
            d, self.scene,
            observe_allowlist=[{'pos': [9, 70, 1]}],
        )


class TestTrajectory(unittest.TestCase):
    def test_roundtrip(self):
        scene = apply_full_perceive(
            empty_scene(),
            blocks=[{'id': 'b0', 'name': 'oak_log', 'pos': [3, 64, 4]}],
            pois=[],
        )
        subgoal = {
            'schema': 'subgoal/v1',
            'subgoal_id': 'sg_1',
            'rev': 0,
            'parent': {'type': 'advancement', 'id': 'story/root'},
            'intent': 'obtain',
            'target': {'kind': 'item', 'name': 'oak_log', 'count': 1},
            'done_when': {'inventory_gte': {'oak_log': 1}},
            'fail_when': ['dead', 'timeout'],
            'budget': {'timeout_s': 60, 'no_progress_s': 20},
        }
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'ep.jsonl'
            with TrajectoryWriter(path) as w:
                w.meta(run_id='t1', harness_version='tripartite-test')
                w.subgoal(subgoal)
                w.scene(scene, trigger='new_subgoal')
                w.trace(
                    observation={'subgoal': subgoal, 'scene': scene},
                    decision={'reason': '挖', 'action': 'dig', 'args': {'pos': [3, 64, 4]}},
                    result={'ok': True},
                    scene=scene,
                )
                w.report({
                    'schema': 'subgoal_report/v1',
                    'subgoal_id': 'sg_1',
                    'rev': 0,
                    'status': 'done',
                    'code': None,
                })
                w.complete(ok=True, task='oak_log')
            events = load_episode(path)
            types = [e['type'] for e in events]
            self.assertEqual(types, ['meta', 'subgoal', 'scene', 'trace', 'report', 'complete'])
            # scrub: ensure no crash on password keys
            raw = path.read_text(encoding='utf-8')
            self.assertNotIn('password', raw)


if __name__ == '__main__':
    unittest.main()
