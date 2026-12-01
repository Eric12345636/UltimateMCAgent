"""Stdlib unit tests for the rule Planner + Perceiver label alignment."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.subgoal import validate_subgoal
from tripartite.progress import validate_progress

from planner.labels import is_valid_structure_label, STRUCTURE_LABELS
from planner.rule_planner import (
    RulePlanner,
    bootstrap_progress,
    load_dep_graph,
    plan_next_subgoal,
    update_progress,
)


FIXTURES = ROOT / 'tripartite' / 'examples' / 'fixtures'


class TestLabels(unittest.TestCase):
    def test_core_labels(self):
        for label in ('oak_log_cluster', 'ore_vein', 'water_source', 'crafting_table', 'stone_cluster'):
            self.assertTrue(is_valid_structure_label(label), label)
        self.assertFalse(is_valid_structure_label(''))
        self.assertIn('ore_vein', STRUCTURE_LABELS)


class TestRulePlanner(unittest.TestCase):
    def test_kickoff_obtain_logs(self):
        p = RulePlanner()
        sg = p.kickoff()
        validate_subgoal(sg)
        self.assertEqual(sg['intent'], 'obtain')
        self.assertEqual(sg['target']['kind'], 'item')
        self.assertEqual(sg['target']['name'], 'oak_log')

    def test_golden_after_table(self):
        progress = json.loads((FIXTURES / 'progress.after_table.json').read_text(encoding='utf-8'))
        report = json.loads((FIXTURES / 'report.done.json').read_text(encoding='utf-8'))
        validate_progress(progress)
        # Align inventory with deps: after table, next should push sticks / wooden pick / stone chain
        graph = load_dep_graph()
        progress = update_progress(progress, report, graph=graph,
                                   inventory_key=progress['inventory_key'])
        sg = plan_next_subgoal(progress, report, graph=graph)
        validate_subgoal(sg)
        # Should not re-ask for crafting_table
        self.assertFalse(
            sg.get('target', {}).get('kind') == 'item' and sg['target'].get('name') == 'crafting_table'
        )

    def test_chain_reaches_iron(self):
        graph = load_dep_graph()
        inv = {
            'oak_log': 8, 'oak_planks': 16, 'crafting_table': 1, 'stick': 8,
            'wooden_pickaxe': 1, 'cobblestone': 16, 'stone_pickaxe': 1,
            'furnace': 1, 'raw_iron': 3, 'coal': 2, 'iron_ingot': 3, 'iron_pickaxe': 1,
        }
        prog = bootstrap_progress(graph, inventory=inv, completed_advancements=['story/root'])
        sg = plan_next_subgoal(prog, None, graph=graph)
        validate_subgoal(sg)
        self.assertEqual(sg['target'].get('kind'), 'advancement')
        self.assertEqual(sg['target'].get('id'), 'story/iron_tools')

    def test_structure_labels_valid(self):
        graph = load_dep_graph()
        for ms in graph['milestones']:
            for key in ('subgoal', 'explore_fallback', 'alt_structure'):
                tpl = ms.get(key)
                if not tpl:
                    continue
                tgt = tpl.get('target') or {}
                if tgt.get('kind') == 'structure':
                    self.assertTrue(
                        is_valid_structure_label(tgt['label']),
                        f"{ms['id']} {key} label={tgt.get('label')}",
                    )


class TestSynth(unittest.TestCase):
    def test_synth_small(self):
        from planner.train.synth_data import synthesize, write_split
        import tempfile
        examples = synthesize(n_episodes=2, seed=1, fail_prob=0.3)
        self.assertGreater(len(examples), 2)
        for ex in examples:
            self.assertEqual(ex['split_role'], 'planner')
            sg = json.loads(ex['messages'][-1]['content'])
            validate_subgoal(sg)
        with tempfile.TemporaryDirectory() as td:
            meta = write_split(examples, td, seed=1)
            self.assertGreater(meta['n_train'], 0)


if __name__ == '__main__':
    unittest.main()
