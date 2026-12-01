from __future__ import annotations

import unittest

from harness.flags import update_flags


class FlagsTest(unittest.TestCase):
    def test_poi_sets_log_cluster(self):
        scene = {
            'pois': [{'label': 'oak_log_cluster', 'anchor': [1, 2, 3]}],
            'candidates': {'blocks': [{'name': 'oak_log', 'pos': [1, 2, 3]}]},
        }
        flags = update_flags(set(), scene=scene)
        self.assertIn('found_oak_log_cluster', flags)

    def test_place_table(self):
        recent = [{'action': 'place', 'ok': True, 'item': 'crafting_table'}]
        flags = update_flags(set(), recent=recent)
        self.assertIn('used_world_crafting_table', flags)


if __name__ == '__main__':
    unittest.main()
