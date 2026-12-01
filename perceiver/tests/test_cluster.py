"""Unit tests: connected-component clustering."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perceiver import rules
from perceiver.cluster import cluster_blocks, poi_candidates


def block(name, pos, dist=None):
    return {'name': name, 'pos': tuple(float(v) for v in pos),
            'dist': 1.0 if dist is None else dist}


class TestCluster(unittest.TestCase):
    def test_vertical_trunk_is_one_component(self):
        blocks = [block('oak_log', (0, y, 0)) for y in (64, 65, 66, 67)]
        comps = cluster_blocks(blocks)
        self.assertEqual(len(comps), 1)
        self.assertEqual(len(comps[0]), 4)

    def test_separate_trees_stay_separate(self):
        blocks = [block('oak_log', (0, y, 0)) for y in (64, 65)]
        blocks += [block('oak_log', (10, y, 10)) for y in (64, 65)]
        comps = cluster_blocks(blocks)
        self.assertEqual(len(comps), 2)

    def test_adjacent_columns_merge(self):
        # A 2x2 trunk: blocks one apart horizontally belong together.
        blocks = [block('oak_log', (0, 64, 0)), block('oak_log', (1, 64, 0))]
        self.assertEqual(len(cluster_blocks(blocks)), 1)

    def test_vertical_gap_beyond_link_radius_splits(self):
        blocks = [block('oak_log', (0, 64, 0)), block('oak_log', (0, 70, 0))]
        self.assertEqual(len(cluster_blocks(blocks)), 2)

    def test_ore_neighbourhood_links_diagonally(self):
        blocks = [block('coal_ore', (0, 40, 0)), block('coal_ore', (1, 41, 1))]
        self.assertEqual(len(cluster_blocks(blocks)), 1)

    def test_far_ore_blocks_split(self):
        blocks = [block('coal_ore', (0, 40, 0)), block('coal_ore', (3, 40, 0))]
        self.assertEqual(len(cluster_blocks(blocks)), 2)

    def test_names_never_mix(self):
        blocks = [block('oak_log', (0, 64, 0)), block('birch_log', (0, 65, 0))]
        comps = cluster_blocks(blocks)
        self.assertEqual(len(comps), 2)
        self.assertEqual({c.name for c in comps}, {'oak_log', 'birch_log'})

    def test_deterministic_regardless_of_input_order(self):
        blocks = [block('oak_log', (0, y, 0), dist=float(y - 60)) for y in (64, 65, 66)]
        blocks += [block('birch_log', (5, 64, 5), dist=9.0)]
        forward = cluster_blocks(list(blocks))
        backward = cluster_blocks(list(reversed(blocks)))
        self.assertEqual(
            [[(b['name'], b['pos']) for b in c.blocks] for c in forward],
            [[(b['name'], b['pos']) for b in c.blocks] for c in backward],
        )

    def test_poi_candidates_drop_soft_ground_and_plants(self):
        blocks = [block('grass_block', (0, y, 0)) for y in (64, 65)]
        blocks += [block('oak_log', (3, 64, 0)), block('oak_log', (3, 65, 0))]
        blocks += [block('oak_leaves', (4, 66, 0))]
        kept = poi_candidates(cluster_blocks(blocks))
        self.assertEqual([c.name for c in kept], ['oak_log'])

    def test_ground_patch_needs_minimum_size(self):
        small = [block('sand', (0, 64, 0)), block('sand', (1, 64, 0))]
        self.assertEqual(poi_candidates(cluster_blocks(small)), [])
        bigger = small + [block('sand', (2, 64, 0))]
        self.assertEqual(len(poi_candidates(cluster_blocks(bigger))), 1)

    def test_link_radius_table_is_used(self):
        # crops link across a 4-block row, logs do not
        crops = [block('wheat', (0, 64, 0)), block('wheat', (4, 64, 0))]
        self.assertEqual(len(cluster_blocks(crops)), 1)
        logs = [block('oak_log', (0, 64, 0)), block('oak_log', (4, 64, 0))]
        self.assertEqual(len(cluster_blocks(logs)), 2)

    def test_every_block_ends_in_exactly_one_component(self):
        blocks = [block('stone', (x, 40, z)) for x in range(4) for z in range(4)]
        comps = cluster_blocks(blocks)
        seen = [b['pos'] for c in comps for b in c.blocks]
        self.assertEqual(len(seen), len(blocks))
        self.assertEqual(len(set(seen)), len(blocks))

    def test_family_table_covers_common_blocks(self):
        self.assertEqual(rules.family_of('oak_log'), rules.F_LOG)
        self.assertEqual(rules.family_of('birch_leaves'), rules.F_FOLIAGE)
        self.assertEqual(rules.family_of('deepslate_iron_ore'), rules.F_ORE)
        self.assertEqual(rules.family_of('crafting_table'), rules.F_STATION)
        self.assertEqual(rules.family_of('red_bed'), rules.F_BED)
        self.assertEqual(rules.family_of('water'), rules.F_FLUID)
        self.assertEqual(rules.family_of('lava'), rules.F_HAZARD)
        self.assertEqual(rules.family_of('wheat'), rules.F_CROP)
        self.assertEqual(rules.family_of('short_grass'), rules.F_PLANT)
        self.assertEqual(rules.family_of('mystery_block'), rules.F_OTHER)


if __name__ == '__main__':
    unittest.main()
