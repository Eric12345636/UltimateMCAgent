import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.subgoal import (
    ContractError, validate_subgoal, evaluate_done_when, validate_done_when,
)


def _base_subgoal(**overrides):
    doc = {
        'schema': 'subgoal/v1',
        'subgoal_id': 'sg_1',
        'rev': 0,
        'parent': {'type': 'advancement', 'id': 'story/iron_tools'},
        'intent': 'obtain',
        'target': {'kind': 'item', 'name': 'crafting_table', 'count': 1},
        'done_when': {'inventory_gte': {'crafting_table': 1}},
        'fail_when': ['dead', 'timeout', 'no_progress'],
        'budget': {'timeout_s': 120, 'no_progress_s': 45, 'max_actions': 40},
    }
    doc.update(overrides)
    return doc


class TestSubgoal(unittest.TestCase):
    def test_ok(self):
        validate_subgoal(_base_subgoal())

    def test_missing_done_when(self):
        doc = _base_subgoal()
        del doc['done_when']
        with self.assertRaises(ContractError):
            validate_subgoal(doc)

    def test_bad_intent(self):
        with self.assertRaises(ContractError):
            validate_subgoal(_base_subgoal(intent='fly'))

    def test_procedure_whitelist(self):
        validate_subgoal(_base_subgoal(
            intent='interact',
            target={'kind': 'procedure', 'name': 'smelt_in_furnace'},
            done_when={'inventory_gte': {'iron_ingot': 1}},
        ))
        with self.assertRaises(ContractError):
            validate_subgoal(_base_subgoal(
                intent='interact',
                target={'kind': 'procedure', 'name': 'hack_nether'},
            ))

    def test_done_when_all_any(self):
        validate_done_when({
            'all': [
                {'inventory_gte': {'cobblestone': 8}},
                {'any': [
                    {'inventory_gte': {'oak_log': 1}},
                    {'inventory_gte': {'birch_log': 1}},
                ]},
            ]
        })

    def test_unknown_pred(self):
        with self.assertRaises(ContractError):
            validate_done_when({'magic': True})

    def test_evaluate_inventory(self):
        dw = {'inventory_gte': {'oak_planks': 4}}
        self.assertFalse(evaluate_done_when(dw, {'inventory': {'oak_planks': 2}}))
        self.assertTrue(evaluate_done_when(dw, {'inventory': {'oak_planks': 4}}))

    def test_evaluate_delta(self):
        dw = {'inventory_delta_gte': {'cobblestone': 3}}
        state = {
            'inventory_baseline': {'cobblestone': 5},
            'inventory': {'cobblestone': 8},
        }
        self.assertTrue(evaluate_done_when(dw, state))
        state['inventory']['cobblestone'] = 6
        self.assertFalse(evaluate_done_when(dw, state))


if __name__ == '__main__':
    unittest.main()
