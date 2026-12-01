"""Opt-in live smoke test: ``MC_LIVE=1 python -m unittest perceiver.tests.test_live``.

Hits the real API from ``/free-search-engine``-style local endpoint (default
``http://127.0.0.1:18900/api/v1/``), so it is skipped unless explicitly enabled.
"""
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from perceiver.config import Settings
from perceiver.runner import Session, perceive_live
from tripartite.scene import validate_scene


@unittest.skipUnless(os.environ.get('MC_LIVE') == '1', 'set MC_LIVE=1 to run against the live API')
class TestLive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = Settings(radius=16, discover_radius=16, include_allowlist=False,
                                cap_pois=5, cap_blocks=20)
        cls.session = Session(cls.settings)
        cls.session.__enter__()
        cls.session.ready(timeout_s=60.0)

    @classmethod
    def tearDownClass(cls):
        cls.session.__exit__(None, None, None)

    def test_end_to_end_scene(self):
        perceive = perceive_live(self.session.api, self.settings, wait_ready=False)
        scene = perceive.scene
        validate_scene(scene)
        self.assertEqual(scene['schema'], 'scene/v1')
        self.assertTrue(scene['self']['pos'])
        self.assertLessEqual(len(scene['pois']), 5)
        self.assertLessEqual(len(scene['candidates']['blocks']), 20)
        self.assertIn(scene['threat']['level'], {'safe', 'warn', 'danger'})
        # every POI anchor must be traceable to an observed block coordinate
        observed = {tuple(b['pos']) for b in perceive.bundle.blocks}
        for poi in scene['pois']:
            self.assertIn(tuple(poi['anchor']), observed)
        scan = perceive.diag['scan']
        self.assertGreater(scan['blocks_observed'], 0)
        self.assertGreater(perceive.diag['calls']['calls'], 0)

    def test_observation_calls_do_not_take_the_action_lock(self):
        # find_blocks is an observation endpoint; it must work while the bot is idle.
        status = self.session.api.status()
        self.assertIsNone(status.get('busy'))


if __name__ == '__main__':
    unittest.main()
