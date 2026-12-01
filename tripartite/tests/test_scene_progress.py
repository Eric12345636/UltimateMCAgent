import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.scene import (
    DIRTY_TRIGGERS, empty_scene, patch_scene, should_full_perceive,
    apply_full_perceive, cluster_blocks_to_pois, validate_scene,
)
from tripartite.progress import empty_progress, apply_report_to_progress, validate_progress
from tripartite.report import validate_report


class TestScene(unittest.TestCase):
    def test_empty_and_triggers_table(self):
        sc = empty_scene()
        validate_scene(sc)
        self.assertTrue(sc['freshness']['stale'])
        self.assertIn('new_subgoal', DIRTY_TRIGGERS)
        self.assertTrue(should_full_perceive('new_subgoal', sc))
        self.assertFalse(should_full_perceive('planner_turn', sc))
        self.assertFalse(should_full_perceive('action_result', sc))

    def test_patch_removes_block(self):
        sc = empty_scene()
        sc = apply_full_perceive(sc, blocks=[
            {'id': 'b0', 'name': 'oak_log', 'pos': [1, 64, 2], 'dist': 1.0},
            {'id': 'b1', 'name': 'oak_log', 'pos': [2, 64, 2], 'dist': 2.0},
        ], pois=[])
        self.assertFalse(sc['freshness']['stale'])
        sc2 = patch_scene(sc, remove_block_positions=[[1, 64, 2]], inventory={'oak_log': 1})
        self.assertEqual(len(sc2['candidates']['blocks']), 1)
        self.assertEqual(sc2['inventory']['oak_log'], 1)
        self.assertEqual(sc2['rev'], sc['rev'] + 1)

    def test_cluster_pois(self):
        blocks = [
            {'id': 'b0', 'name': 'oak_log', 'pos': [0, 64, 0]},
            {'id': 'b1', 'name': 'oak_log', 'pos': [1, 64, 0]},
            {'id': 'b2', 'name': 'coal_ore', 'pos': [20, 40, 0]},
        ]
        pois = cluster_blocks_to_pois(blocks, dist=2)
        self.assertEqual(len(pois), 2)
        labels = {p['label'] for p in pois}
        self.assertIn('oak_log_cluster', labels)


class TestProgress(unittest.TestCase):
    def test_apply_report(self):
        prog = empty_progress(focus_id='story/iron_tools')
        validate_progress(prog)
        report = {
            'schema': 'subgoal_report/v1',
            'subgoal_id': 'sg_1',
            'rev': 0,
            'status': 'failed',
            'code': 'unreachable',
            'snapshot': {'health': 18, 'food': 16, 'pos': [1.0, 64.0, 0.0]},
        }
        validate_report(report)
        out = apply_report_to_progress(
            prog, report,
            inventory_key={'oak_log': 3},
            failure_node='obtain_iron_ore',
        )
        self.assertEqual(out['rev'], 1)
        self.assertEqual(out['last_report']['status'], 'failed')
        self.assertEqual(out['failures'][0]['count'], 1)
        out2 = apply_report_to_progress(out, report, failure_node='obtain_iron_ore')
        self.assertEqual(out2['failures'][0]['count'], 2)


if __name__ == '__main__':
    unittest.main()
