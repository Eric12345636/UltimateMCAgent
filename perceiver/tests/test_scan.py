"""Unit tests: observation normalisation (the two ``find_blocks`` payload shapes)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perceiver import rules
from perceiver.scan import (bundle_from_snapshot, discovered_types, inventory_counts,
                            normalize_blocks, normalize_entities)

DATA = Path(__file__).resolve().parent / 'data'
SELF = (10.0, 64.0, 0.0)


class TestBlocks(unittest.TestCase):
    def test_typed_payload_dist_is_recomputed(self):
        payload = {'total': 2, 'blocks': [
            {'name': 'oak_log', 'pos': [18, 65, 2], 'dist': 999.0, 'properties': {'axis': 'y'}},
            {'name': 'oak_log', 'pos': [18, 66, 2], 'dist': 1.0},
        ]}
        blocks = normalize_blocks(payload, SELF)
        self.assertEqual([b['dist'] for b in blocks], [round((64 + 1 + 4) ** 0.5, 1),
                                                       round((64 + 4 + 4) ** 0.5, 1)])
        self.assertEqual(blocks[0]['properties'], {'axis': 'y'})
        self.assertNotIn('properties', blocks[1])

    def test_duplicates_are_collapsed(self):
        payload = {'blocks': [{'name': 'stone', 'pos': [1, 64, 1]},
                              {'name': 'stone', 'pos': [1, 64, 1]}]}
        self.assertEqual(len(normalize_blocks(payload, SELF)), 1)

    def test_invalid_rows_are_dropped(self):
        payload = {'blocks': [{'name': '', 'pos': [1, 2, 3]},
                              {'name': 'stone', 'pos': [1, 2]},
                              {'name': 'stone', 'pos': 'nope'},
                              'not a dict']}
        self.assertEqual(normalize_blocks(payload, SELF), [])

    def test_summary_payload_is_not_blocks(self):
        summary = {'radius': 24, 'scanned': 3483,
                   'blocks': {'oak_log': {'count': 2, 'nearest': [18, 65, 2], 'dist': 8.3}}}
        self.assertEqual(normalize_blocks(summary, SELF), [])
        self.assertEqual(discovered_types(summary), ['oak_log'])

    def test_empty_payloads(self):
        self.assertEqual(normalize_blocks({}, SELF), [])
        self.assertEqual(normalize_blocks(None, SELF), [])
        self.assertEqual(discovered_types(None), [])


class TestEntities(unittest.TestCase):
    def test_id_becomes_entity_id(self):
        payload = {'entities': [{'id': 12345, 'type': 'hostile', 'name': 'zombie',
                                 'pos': [95.5, 64.2, -195.0], 'health': 20}]}
        rows = normalize_entities(payload, SELF)
        self.assertEqual(rows[0]['entity_id'], 12345)
        self.assertEqual(rows[0]['type'], 'hostile')
        self.assertEqual(rows[0]['health'], 20)
        self.assertAlmostEqual(rows[0]['dist'], 212.9, places=1)

    def test_invalid_entities_dropped(self):
        payload = {'entities': [{'name': 'cow', 'pos': [1, 2]}, {'pos': [1, 2, 3]}]}
        self.assertEqual(normalize_entities(payload, SELF), [])

    def test_item_entities_keep_item_field(self):
        payload = {'entities': [{'id': 9, 'type': 'item', 'name': 'item',
                                 'pos': [11, 64, 0], 'item': 'oak_logx1'}]}
        self.assertEqual(normalize_entities(payload, SELF)[0]['item'], 'oak_logx1')


class TestInventory(unittest.TestCase):
    def test_items_armour_and_offhand_are_merged(self):
        payload = {
            'items': [{'name': 'oak_log', 'count': 3, 'slot': 0},
                      {'name': 'oak_log', 'count': 2, 'slot': 1}],
            'armor': {'head': {'name': 'iron_helmet', 'count': 1, 'slot': 5},
                      'chest': None, 'legs': None, 'feet': None},
            'offhand': {'name': 'shield', 'count': 1},
            'empty_slots': 30,
        }
        self.assertEqual(inventory_counts(payload),
                         {'iron_helmet': 1, 'oak_log': 5, 'shield': 1})


class TestSnapshotReplay(unittest.TestCase):
    def test_bundle_from_minimal_snapshot(self):
        obs = bundle_from_snapshot(DATA / 'bundle_min.json')
        self.assertEqual(obs.dim, 'overworld')
        self.assertEqual(obs.inventory, {'oak_log': 1})
        self.assertEqual([b['name'] for b in obs.blocks], ['oak_log', 'oak_log'])
        self.assertEqual(obs.entities[0]['entity_id'], 7)
        self.assertIn('oak_log', obs.discovered)
        self.assertEqual(obs.diag['blocks_observed'], 2)

    def test_bundle_from_raw_obs_wrapper(self):
        doc = {'raw_obs': json.loads((DATA / 'bundle_min.json').read_text(encoding='utf-8'))}
        path = DATA / '_wrapped_tmp.json'
        path.write_text(json.dumps(doc), encoding='utf-8')
        try:
            obs = bundle_from_snapshot(path)
            self.assertEqual(len(obs.blocks), 2)
        finally:
            path.unlink(missing_ok=True)


class TestRuleTables(unittest.TestCase):
    def test_allowlist_is_dimension_aware(self):
        overworld = rules.allowlist_for('overworld')
        nether = rules.allowlist_for('nether')
        self.assertNotIn('nether_quartz_ore', overworld)
        self.assertIn('nether_quartz_ore', nether)
        self.assertIn('crafting_table', overworld)

    def test_soft_ground_is_not_poi_enabled(self):
        self.assertFalse(rules.poi_enabled(rules.F_GROUND, 'grass_block'))
        self.assertTrue(rules.poi_enabled(rules.F_GROUND, 'sand'))

    def test_label_vocabulary(self):
        self.assertEqual(rules.poi_label(rules.F_LOG, 'oak_log'), 'oak_log_cluster')
        self.assertEqual(rules.poi_label(rules.F_ORE, 'coal_ore'), 'ore_vein')
        self.assertEqual(rules.poi_label(rules.F_FLUID, 'water'), 'water_source')
        self.assertEqual(rules.poi_label(rules.F_CROP, 'wheat'), 'wheat_patch')
        self.assertEqual(rules.poi_label(rules.F_STATION, 'furnace'), 'furnace')


if __name__ == '__main__':
    unittest.main()
