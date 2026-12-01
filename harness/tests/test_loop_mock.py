from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from harness.compete import run_from_config


class LoopMockTest(unittest.TestCase):
    def test_mock_short_run(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / 'mock.json'
            out = Path(td) / 'out'
            cfg.write_text(json.dumps({
                'backend': 'mock',
                'durationSeconds': 30,
                'maxSteps': 25,
                'outDir': str(out),
                'model': {'policy': 'rules'},
                'api': 'http://127.0.0.1:18900/api/v1',
            }), encoding='utf-8')
            result = run_from_config(cfg, require_gamemode=None)
            self.assertIn('summary', result)
            self.assertTrue(Path(result['summary']['path']).exists())


if __name__ == '__main__':
    unittest.main()
