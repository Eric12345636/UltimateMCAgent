from __future__ import annotations

import unittest
from pathlib import Path

from harness.rules import completed_advancements, scoring_table

ROOT = Path(__file__).resolve().parents[2]


class RulesTest(unittest.TestCase):
    def test_parse_rules_md(self):
        text = (ROOT / 'RULES.md').read_text(encoding='utf-8')
        table = scoring_table(text, large_island=True)
        self.assertTrue(table)
        self.assertTrue(all(isinstance(v, int) for v in table.values()))

    def test_score_window(self):
        table = {'minecraft:story/mine_stone': 5}
        adv = [
            {'id': 'minecraft:story/mine_stone', 'status': 'completed', 'completed_at': 1500},
            {'id': 'minecraft:story/mine_stone', 'status': 'completed', 'completed_at': 500},
        ]
        out = completed_advancements(adv, table, 1000, 2000)
        self.assertEqual(out['points'], 5)
        self.assertEqual(out['scored']['minecraft:story/mine_stone'], 1500)


if __name__ == '__main__':
    unittest.main()
