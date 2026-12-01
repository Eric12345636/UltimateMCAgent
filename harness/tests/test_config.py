from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from harness.config import load_config


class ConfigTest(unittest.TestCase):
    def test_load_minimal(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'c.json'
            p.write_text(json.dumps({
                'api': 'http://127.0.0.1:18900/api/v1',
                'durationSeconds': 60,
                'model': {'policy': 'rules'},
            }), encoding='utf-8')
            cfg = load_config(p)
            self.assertEqual(cfg['api'], 'http://127.0.0.1:18900/api/v1')
            self.assertEqual(cfg['duration_s'], 60)
            self.assertEqual(cfg['policy'], 'rules')
            self.assertIsNone(cfg['start_ms'])


if __name__ == '__main__':
    unittest.main()
