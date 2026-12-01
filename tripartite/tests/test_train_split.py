import json
import tempfile
import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.actor import validate_actor_action
from tripartite.train_split import (
    build, extract_all, extract_actor_examples, _actor_step_keep, ground_scene_for_actor,
)
from tripartite.evaluate import online_eval_template, eval_actor_offline


def _write_mini_episode(path: Path):
    events = [
        {'type': 'meta', 'run_id': 'e1'},
        {
            'type': 'subgoal',
            'subgoal': {
                'schema': 'subgoal/v1', 'subgoal_id': 'sg_0', 'rev': 0,
                'parent': {'type': 'advancement', 'id': 'story/root'},
                'intent': 'obtain',
                'target': {'kind': 'item', 'name': 'oak_log', 'count': 1},
                'done_when': {'inventory_gte': {'oak_log': 1}},
                'fail_when': ['timeout'],
                'budget': {'timeout_s': 30, 'no_progress_s': 10},
            },
        },
        {
            'type': 'scene',
            'trigger': 'new_subgoal',
            'scene': {
                'schema': 'scene/v1', 'rev': 1, 'updated_at': 'Z',
                'freshness': {'stale': False, 'full_perceive_at': 'Z', 'patch_at': 'Z'},
                'self': {'pos': [0, 64, 0]},
                'inventory': {},
                'threat': {'level': 'safe', 'nearest': None},
                'pois': [{'id': 'poi_0', 'label': 'oak_log', 'anchor': [3, 64, 4]}],
                'candidates': {
                    'blocks': [{'id': 'b0', 'name': 'oak_log', 'pos': [3, 64, 4]}],
                    'entities': [], 'recipes': [],
                },
                'memory': {'known_types': ['oak_log']},
            },
        },
        {
            'type': 'trace',
            'observation': {'raw_obs': {'status': {'pos': [0, 64, 0]}}},
            'decision': {'reason': '挖', 'action': 'dig', 'args': {'pos': [3, 64, 4]}},
            'result': {'ok': True},
            'error': None,
        },
        {
            'type': 'report',
            'report': {
                'schema': 'subgoal_report/v1', 'subgoal_id': 'sg_0', 'rev': 0,
                'status': 'done', 'code': None,
            },
            'progress': {
                'schema': 'progress/v1', 'rev': 1,
                'focus': {'type': 'advancement', 'id': 'story/root'},
                'completed_advancements': [],
                'inventory_key': {'oak_log': 1},
                'deps': {}, 'last_report': {'subgoal_id': 'sg_0', 'status': 'done', 'code': None},
                'failures': [], 'resource_hints': ['oak_log'], 'budget': {'elapsed_s': 5},
            },
        },
        {
            'type': 'subgoal',
            'subgoal': {
                'schema': 'subgoal/v1', 'subgoal_id': 'sg_1', 'rev': 0,
                'parent': {'type': 'advancement', 'id': 'story/root'},
                'intent': 'obtain',
                'target': {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                'done_when': {'inventory_gte': {'oak_planks': 4}},
                'fail_when': ['timeout'],
                'budget': {'timeout_s': 30, 'no_progress_s': 10},
            },
        },
        {'type': 'complete', 'ok': True},
    ]
    path.write_text('\n'.join(json.dumps(e, ensure_ascii=False) for e in events) + '\n', encoding='utf-8')


class TestTrainSplit(unittest.TestCase):
    def test_extract_and_build(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            ep1 = td / 'a.jsonl'
            ep2 = td / 'b.jsonl'
            _write_mini_episode(ep1)
            _write_mini_episode(ep2)
            events = [json.loads(l) for l in ep1.read_text(encoding='utf-8').splitlines() if l.strip()]
            bags = extract_all(events)
            self.assertGreaterEqual(len(bags['actor']), 1)
            self.assertGreaterEqual(len(bags['planner']), 1)
            self.assertGreaterEqual(len(bags['perceiver']), 1)

            out = td / 'sft'
            stats = build([str(ep1), str(ep2)], out, seed=0, val_fraction=0.5)
            self.assertIn('actor', stats)
            self.assertTrue((out / 'actor' / 'train.jsonl').exists() or (out / 'actor' / 'valid.jsonl').exists())
            self.assertTrue((out / 'dataset_manifest.json').exists())

    def test_offline_actor_eval_with_oracle(self):
        rows = [{
            'messages': [
                {'role': 'system', 'content': 'x'},
                {'role': 'user', 'content': '{}'},
                {'role': 'assistant', 'content': json.dumps(
                    {'reason': 'r', 'action': 'craft', 'args': {'item': 'oak_planks', 'count': 4}},
                    ensure_ascii=False,
                )},
            ]
        }]

        def predict(messages):
            return rows[0]['messages'][-1]['content']

        m = eval_actor_offline(rows, predict)
        self.assertEqual(m['action_name_accuracy'], 1.0)
        self.assertEqual(m['exact_args_accuracy'], 1.0)

    def test_online_template(self):
        t = online_eval_template()
        self.assertIn('craft_table', t['tasks'])
        self.assertIn('task_success_rate', t['metrics'])

    def test_actor_waste_and_success_filter(self):
        self.assertFalse(_actor_step_keep({'reason': '溺水回避：上浮', 'action': 'move_to', 'args': {}}))
        self.assertFalse(_actor_step_keep({'reason': '鱼骨卡住待命', 'action': 'status', 'args': {}}))
        self.assertTrue(_actor_step_keep({'reason': '阶梯挖头前', 'action': 'dig', 'args': {'pos': [1, 2, 3]}}))
        events = [
            {'type': 'meta'},
            {'type': 'subgoal', 'subgoal': {'subgoal_id': 'sg'}},
            {'type': 'scene', 'scene': {}},
            {
                'type': 'trace',
                'decision': {'reason': '溺水回避：上浮', 'action': 'move_to', 'args': {}},
                'error': None,
            },
            {
                'type': 'trace',
                'decision': {'reason': '阶梯挖头前', 'action': 'dig', 'args': {'pos': [1, 2, 3]}},
                'error': None,
            },
            {
                'type': 'trace',
                'decision': {'reason': '阶梯挖头前', 'action': 'dig', 'args': {'pos': [1, 2, 3]}},
                'error': None,
            },
            {
                'type': 'trace',
                'decision': {'reason': '阶梯挖头前', 'action': 'dig', 'args': {'pos': [1, 2, 3]}},
                'error': None,
            },
            {'type': 'complete', 'ok': False},
        ]
        # 溺水丢掉；连续同决策只留 1
        self.assertEqual(len(extract_actor_examples(events)), 1)
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            bad = td / 'fail.jsonl'
            bad.write_text(
                '\n'.join(json.dumps(e, ensure_ascii=False) for e in events) + '\n',
                encoding='utf-8',
            )
            with self.assertRaises(ValueError):
                build([str(bad)], td / 'out', success_only=True)

    def test_move_to_grounded_via_allowlist(self):
        scene = {
            'schema': 'scene/v1', 'rev': 1, 'updated_at': 'Z',
            'freshness': {'stale': False, 'full_perceive_at': 'Z', 'patch_at': 'Z'},
            'self': {'pos': [0, 64, 0]},
            'inventory': {},
            'threat': {'level': 'safe', 'nearest': None},
            'pois': [],
            'candidates': {
                'blocks': [{'id': 'b0', 'name': 'dirt', 'pos': [1, 63, 1]}],
                'entities': [], 'recipes': [],
            },
            'memory': {},
        }
        decision = {
            'reason': '靠近目标',
            'action': 'move_to',
            'args': {'pos': [10, 65, 10], 'range': 2},
        }
        with self.assertRaises(Exception):
            validate_actor_action(decision, scene)
        grounded = ground_scene_for_actor(
            scene, decision, observe_allowlist=[{'pos': [10, 65, 10]}],
        )
        validate_actor_action(decision, grounded)
        wp = [b for b in grounded['candidates']['blocks'] if b.get('source') == 'observe_allowlist']
        self.assertEqual(len(wp), 1)
        self.assertEqual(wp[0]['pos'], [10.0, 65.0, 10.0])

        events = [
            {'type': 'meta'},
            {'type': 'subgoal', 'subgoal': {'subgoal_id': 'sg'}},
            {'type': 'scene', 'scene': scene},
            {
                'type': 'trace',
                'observation': {
                    'scene': scene,
                    'observe_allowlist': [{'pos': [10, 65, 10]}],
                },
                'decision': decision,
                'error': None,
            },
            {'type': 'complete', 'ok': True},
        ]
        stats = {}
        rows = extract_actor_examples(events, stats_out=stats)
        self.assertEqual(len(rows), 1)
        self.assertEqual(stats.get('grounded_injected'), 1)
        user = json.loads(rows[0]['messages'][1]['content'])
        validate_actor_action(decision, user['scene'])


if __name__ == '__main__':
    unittest.main()
