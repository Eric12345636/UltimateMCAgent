"""Unit tests: scene/v1 assembly through the shared tripartite layer (read-only)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perceiver.assembly import assemble_scene, scene_digest
from perceiver.builder import build_scene_update
from perceiver.config import Settings
from perceiver.geom import pos3
from perceiver.scan import ObsBundle, normalize_blocks, normalize_entities
from tripartite.scene import validate_scene

SELF = [10.0, 64.0, 0.0]


def make_obs(blocks, *, entities=None, inventory=None):
    status = {'pos': SELF, 'dimension': 'overworld', 'health': 20, 'food': 18,
              'ready': True, 'held': {'name': 'oak_log', 'count': 1, 'slot': 36}}
    raw = [{'name': name, 'pos': list(pos)} for name, pos in blocks]
    return ObsBundle(
        status=status,
        inventory=inventory or {'oak_log': 1},
        inventory_raw={'items': [{'name': 'oak_log', 'count': 1}], 'empty_slots': 30},
        blocks=normalize_blocks({'blocks': raw}, pos3(SELF)),
        entities=normalize_entities({'entities': entities or []}, pos3(SELF)),
        discovered=sorted({name for name, _ in blocks}),
        dim='overworld',
        self_pos=pos3(SELF),
    )


class TestAssembly(unittest.TestCase):
    def _scene(self, blocks, **kwargs):
        obs = make_obs(blocks, **kwargs)
        settings = Settings()
        result = build_scene_update(obs, settings=settings)
        return assemble_scene(result, obs), result

    def test_scene_passes_shared_validation(self):
        scene, _ = self._scene([('oak_log', (18, 65, 2)), ('oak_log', (18, 66, 2))])
        validate_scene(scene)
        self.assertEqual(scene['schema'], 'scene/v1')
        self.assertGreater(scene['rev'], 0)
        self.assertFalse(scene['freshness']['stale'])
        self.assertIsNotNone(scene['freshness']['full_perceive_at'])
        self.assertEqual(scene['self']['pos'], [10.0, 64.0, 0.0])
        self.assertEqual(scene['self']['dim'], 'overworld')
        self.assertEqual(scene['self']['hand'], 'oak_log')
        self.assertEqual(scene['self']['empty_slots'], 30)
        self.assertEqual(scene['inventory'], {'oak_log': 1})

    def test_threat_is_ours_not_the_shared_helper(self):
        # A cow 1 block away: the shared helper would say danger, we say safe.
        scene, result = self._scene(
            [('oak_log', (18, 65, 2))],
            entities=[{'id': 3, 'type': 'animal', 'name': 'cow', 'pos': [10.5, 64.0, 1.0]}])
        self.assertEqual(result.threat['level'], 'safe')
        self.assertEqual(scene['threat'], {'level': 'safe', 'nearest': None})

    def test_pois_and_candidates_survive_round_trip(self):
        scene, result = self._scene([('oak_log', (18, 65, 2)), ('stone', (6, 60, 5))])
        self.assertEqual(len(scene['pois']), len(result.pois))
        self.assertEqual(len(scene['candidates']['blocks']), len(result.blocks))
        for poi in scene['pois']:
            self.assertTrue(poi['member_ids'])
            for block_id in poi['member_ids']:
                self.assertIn(block_id, {b['id'] for b in scene['candidates']['blocks']})
        for block in scene['candidates']['blocks']:
            self.assertIn(block['poi'], {p['id'] for p in scene['pois']})

    def test_memory_tracks_known_types_without_coordinates(self):
        scene, _ = self._scene([('oak_log', (18, 65, 2)), ('grass_block', (9, 64, 0))])
        self.assertEqual(scene['memory']['known_types'], ['grass_block', 'oak_log'])
        self.assertIn('last_scan', scene['memory'])

    def test_scene_is_json_serializable(self):
        scene, _ = self._scene([('oak_log', (18, 65, 2))])
        again = json.loads(json.dumps(scene))
        self.assertEqual(again, scene)

    def test_empty_observation_assembles(self):
        obs = make_obs([], inventory={})
        result = build_scene_update(obs)
        scene = assemble_scene(result, obs)
        validate_scene(scene)
        self.assertEqual(scene['pois'], [])
        self.assertEqual(scene['candidates']['blocks'], [])
        self.assertEqual(scene['candidates']['entities'], [])
        self.assertIsInstance(scene['candidates']['recipes'], list)

    def test_every_candidate_is_actor_grounded(self):
        from tripartite.actor import validate_actor_action
        scene, _ = self._scene(
            [('oak_log', (18, 65, 2)), ('stone', (6, 60, 5))],
            entities=[{'id': 11, 'type': 'hostile', 'name': 'zombie', 'pos': [14.0, 64.0, 4.0]}])
        for block in scene['candidates']['blocks']:
            validate_actor_action(
                {'reason': 'dig it', 'action': 'dig', 'args': {'pos': block['pos']}}, scene)
        for entity in scene['candidates']['entities']:
            validate_actor_action(
                {'reason': 'hit it', 'action': 'attack', 'args': {'entity_id': entity['entity_id']}},
                scene)

    def test_digest_is_compact(self):
        scene, _ = self._scene([('oak_log', (18, 65, 2)), ('oak_log', (18, 66, 2))])
        digest = scene_digest(scene)
        self.assertEqual(digest['pois'][0]['label'], 'oak_log_cluster')
        self.assertEqual(digest['candidates']['blocks'], 2)
        self.assertLess(len(json.dumps(digest)), len(json.dumps(scene)))


if __name__ == '__main__':
    unittest.main()
