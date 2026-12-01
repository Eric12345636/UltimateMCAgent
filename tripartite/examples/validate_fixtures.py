"""Validate shared golden fixtures against contract code. Run from repo root:

    python tripartite/examples/validate_fixtures.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.actor import validate_actor_action
from tripartite.progress import validate_progress
from tripartite.report import validate_report
from tripartite.scene import validate_scene
from tripartite.subgoal import validate_subgoal

FIX = Path(__file__).resolve().parent / 'fixtures'


def main():
    subgoal = json.loads((FIX / 'subgoal.obtain_table.json').read_text(encoding='utf-8'))
    report = json.loads((FIX / 'report.done.json').read_text(encoding='utf-8'))
    scene = json.loads((FIX / 'scene.oak_tree.json').read_text(encoding='utf-8'))
    progress = json.loads((FIX / 'progress.after_table.json').read_text(encoding='utf-8'))
    action = json.loads((FIX / 'actor.dig.json').read_text(encoding='utf-8'))

    validate_subgoal(subgoal)
    validate_report(report)
    validate_scene(scene)
    validate_progress(progress)
    validate_actor_action(action, scene)
    print('OK: all fixtures validate against tripartite contracts')


if __name__ == '__main__':
    main()
