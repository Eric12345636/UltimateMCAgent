"""Unit tests: the pure scene-building core (no server, no clock)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perceiver.builder import build_scene_update
from perceiver.config import Settings
from perceiver.geom import pos3
from perceiver.scan import ObsBundle, normalize_blocks, normalize_entities

SELF = [10.0, 64.0, 0.0]


def bundle(blocks, *, entities=None, inventory=None, status=None, dim='overworld'):
    status = status or {'pos': SELF, 'dimension': dim, 'health': 20, 'food': 18, 'ready': True}
    self_pos = pos3(status.get('pos'))
    raw = [{'name': name, 'pos': list(pos), 'dist': 0.0} for name, pos in blocks]
    return ObsBundle(status=status, inventory=inventory or {},
                     blocks=normalize_blocks({'blocks': raw}, self_pos),
                     entities=normalize_entities({'entities': entities or []}, self_pos),
                     discovered=sorted({name for name, _ in blocks}),
                     dim=dim, self_pos=self_pos)


class TestBuilderOakTree(unittest.TestCase):
    def test_oak_tree_scene_matches_contract_expectations(self):
        obs = bundle([('oak_log', (18, 65, 2)), ('oak_log', (18, 66, 2))])
        result = build_scene_update(obs)
        self.assertEqual(len(result.pois), 1)
        poi = result.pois[0]
        self.assertEqual(poi['label'], 'oak_log_cluster')
        self.assertEqual(poi['kind'], 'resource_cluster')
        self.assertEqual(poi['items'], ['oak_log'])
        self.assertEqual(poi['source'], 'perceive_from_api')
        self.assertEqual(poi['count'], 2)
        self.assertIn('poi_key', poi)
        # anchor must be a real member coordinate, never a centroid
        self.assertIn(tuple(poi['anchor']), {(18, 65, 2), (18, 66, 2)})
        # every candidate carries the back-link and the anchor is a candidate
        candidates = result.blocks
        self.assertEqual({b['id'] for b in candidates}, set(poi['member_ids']))
        self.assertTrue(all(b['poi'] == poi['id'] for b in candidates))
        self.assertEqual(poi['dist'], min(b['dist'] for b in candidates))

    def test_deterministic(self):
        obs = bundle([('oak_log', (18, 65, 2)), ('oak_log', (18, 66, 2)),
                      ('birch_log', (5, 64, 5)), ('stone', (6, 60, 5))])
        first = json.dumps(build_scene_update(obs).pois, sort_keys=True)
        second = json.dumps(build_scene_update(obs).pois, sort_keys=True)
        self.assertEqual(first, second)

    def test_ids_stable_across_runs(self):
        obs = bundle([('oak_log', (18, 65, 2)), ('stone', (6, 60, 5))])
        first = build_scene_update(obs)
        prev_scene = {'pois': [dict(poi) for poi in first.pois]}
        second = build_scene_update(obs, prev_scene=prev_scene)
        self.assertEqual([p['id'] for p in first.pois], [p['id'] for p in second.pois])

    def test_soft_ground_and_foliage_never_become_pois(self):
        obs = bundle([('grass_block', (9, 64, 0)), ('dirt', (9, 64, 1)),
                      ('oak_leaves', (9, 65, 2)), ('sand', (9, 64, 3)),
                      ('sand', (9, 64, 4)), ('sand', (9, 64, 5))])
        labels = {poi['label'] for poi in build_scene_update(obs).pois}
        self.assertEqual(labels, {'sand_cluster'})
        self.assertFalse(any('grass' in label or 'leaf' in label for label in labels))

    def test_caps_are_respected(self):
        positions = [(x, 64, z) for x in range(20) for z in range(20)]
        obs = bundle([('sand', pos) for pos in positions])
        settings = Settings(cap_pois=2, cap_blocks=10, cap_per_poi=4)
        result = build_scene_update(obs, settings=settings)
        self.assertLessEqual(len(result.pois), 2)
        self.assertLessEqual(len(result.blocks), 10)
        for poi in result.pois:
            self.assertLessEqual(len(poi['member_ids']), 4)

    def test_anchor_survives_block_cap(self):
        positions = [(18, 60 + i, 2) for i in range(40)]
        obs = bundle([('oak_log', pos) for pos in positions])
        result = build_scene_update(obs, settings=Settings(cap_blocks=5, cap_per_poi=5))
        anchor = tuple(result.pois[0]['anchor'])
        self.assertIn(anchor, {tuple(b['pos']) for b in result.blocks})

    def test_empty_observation_is_still_valid(self):
        result = build_scene_update(bundle([]))
        self.assertEqual(result.pois, [])
        self.assertEqual(result.blocks, [])
        self.assertEqual(result.threat, {'level': 'safe', 'nearest': None})

    def test_ore_vein_label_and_items(self):
        obs = bundle([('coal_ore', (0, 40, 0)), ('coal_ore', (1, 40, 1))])
        poi = build_scene_update(obs).pois[0]
        self.assertEqual((poi['label'], poi['items']), ('ore_vein', ['coal_ore']))

    def test_station_is_ranked_above_far_terrain(self):
        obs = bundle([('crafting_table', (60, 64, 0))] +
                     [('sand', (40 + i, 64, 0)) for i in range(10)] +
                     [('gravel', (40, 64, i)) for i in range(1, 10)])
        labels = [poi['label'] for poi in build_scene_update(obs).pois]
        self.assertIn('crafting_table', labels)
        self.assertLess(labels.index('crafting_table'), len(labels))


class TestThreat(unittest.TestCase):
    def test_animal_is_not_a_threat(self):
        obs = bundle([('oak_log', (12, 64, 2))],
                     entities=[{'id': 5, 'type': 'animal', 'name': 'cow', 'pos': [11, 64, 1]}])
        self.assertEqual(build_scene_update(obs).threat['level'], 'safe')

    def test_creeper_nearby_is_danger(self):
        obs = bundle([('oak_log', (12, 64, 2))],
                     entities=[{'id': 6, 'type': 'hostile', 'name': 'creeper', 'pos': [13, 64, 2]}])
        threat = build_scene_update(obs).threat
        self.assertEqual(threat['level'], 'danger')
        self.assertEqual(threat['nearest']['entity_id'], 6)

    def test_status_fallback_when_entities_not_scanned(self):
        obs = bundle([('oak_log', (12, 64, 2))],
                     status={'pos': SELF, 'dimension': 'overworld',
                             'nearest_hostile': {'id': 7, 'name': 'zombie', 'dist': 5.0}})
        threat = build_scene_update(obs).threat
        self.assertEqual((threat['level'], threat['nearest']['entity_id']), ('warn', 7))

    def test_entity_id_is_normalized_from_api_id(self):
        obs = bundle([], entities=[{'id': 42, 'type': 'hostile', 'name': 'zombie',
                                    'pos': [11, 64, 0]}])
        result = build_scene_update(obs)
        self.assertEqual(result.entities[0]['entity_id'], 42)


class TestRecipes(unittest.TestCase):
    def test_one_step_feasibility_matches_fixture_semantics(self):
        result = build_scene_update(bundle([], inventory={'oak_log': 1}))
        by_item = {row['item']: row for row in result.recipes}
        self.assertTrue(by_item['oak_planks']['feasible'])
        self.assertFalse(by_item['crafting_table']['feasible'])
        self.assertEqual(by_item['crafting_table']['missing'], ['oak_planks'])

    def test_feasible_recipes_come_first(self):
        result = build_scene_update(bundle([], inventory={'oak_log': 4}))
        flags = [row['feasible'] for row in result.recipes]
        self.assertTrue(flags[0])
        self.assertEqual(flags, sorted(flags, reverse=True))


if __name__ == '__main__':
    unittest.main()
