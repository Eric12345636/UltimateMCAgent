"""Minimal offline harness: Planner → new_subgoal → Perceiver → Scene.

Does not talk to Minecraft. Uses Perceiver's offline snapshot so you can verify
the Subgoal/Scene handoff and ``structure.label`` alignment without a server.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tripartite.scene import should_full_perceive, validate_scene
from tripartite.subgoal import validate_subgoal

from planner.labels import is_valid_structure_label
from planner.model import make_backend
from planner.rule_planner import RulePlanner


def _perceive_offline(snapshot_path, *, trigger='new_subgoal', subgoal=None):
    from perceiver.config import default_settings
    from perceiver.runner import perceive_offline

    del trigger, subgoal  # v0 Perceiver ignores goal conditioning; reserved for harness traces
    result = perceive_offline(Path(snapshot_path), settings=default_settings())
    validate_scene(result.scene)
    return result.scene


def _check_structure_alignment(subgoal, scene):
    target = subgoal.get('target') or {}
    if target.get('kind') != 'structure':
        return {'ok': True, 'skipped': True}
    label = target.get('label')
    if not is_valid_structure_label(label):
        return {'ok': False, 'error': f'label not in vocabulary: {label!r}'}
    pois = scene.get('pois') or []
    hit = [p for p in pois if p.get('label') == label]
    return {
        'ok': True,
        'label': label,
        'poi_hits': len(hit),
        'anchors': [p.get('anchor') for p in hit[:3]],
        'note': '0 hits is OK offline if snapshot lacks that POI; vocabulary check passed',
    }


def run_once(*, snapshot, backend='rules', model='Qwen/Qwen2.5-3B-Instruct',
             base_url='http://127.0.0.1:8000/v1', out_dir='planner/outputs'):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    planner = RulePlanner()
    if backend == 'rules':
        subgoal = planner.kickoff()
    else:
        be = make_backend('qwen', model=model, base_url=base_url, fallback_rules=True)
        subgoal = be.predict_subgoal(planner.progress, None)
    validate_subgoal(subgoal)

    # Dirty trigger table: new_subgoal may require full perceive.
    # Offline we always have a fresh scene from snapshot.
    dummy_scene = {'freshness': {'stale': True, 'full_perceive_at': None}}
    do_full = should_full_perceive('new_subgoal', dummy_scene)
    scene = None
    if do_full:
        scene = _perceive_offline(snapshot, trigger='new_subgoal', subgoal=subgoal)

    align = _check_structure_alignment(subgoal, scene or {'pois': []})
    digest = {
        'backend': backend,
        'subgoal': {
            'subgoal_id': subgoal['subgoal_id'],
            'intent': subgoal['intent'],
            'target': subgoal['target'],
            'done_when': subgoal['done_when'],
            'context': subgoal.get('context'),
        },
        'trigger': 'new_subgoal',
        'full_perceive': bool(do_full),
        'scene_pois': [
            {'id': p.get('id'), 'label': p.get('label'), 'anchor': p.get('anchor')}
            for p in (scene or {}).get('pois', [])[:12]
        ],
        'structure_alignment': align,
        'progress_rev': planner.progress.get('rev'),
        'resource_hints': planner.progress.get('resource_hints'),
    }
    path = out / 'miniloop_latest.json'
    path.write_text(json.dumps(digest, ensure_ascii=False, indent=2), encoding='utf-8')
    if scene is not None:
        (out / 'miniloop_scene.json').write_text(
            json.dumps(scene, ensure_ascii=False, indent=2), encoding='utf-8')
    return digest


def main(argv=None):
    p = argparse.ArgumentParser(description='Offline Planner↔Perceiver miniloop')
    p.add_argument('--snapshot', default='perceiver/outputs/snapshot.json')
    p.add_argument('--backend', choices=['rules', 'qwen'], default='rules')
    p.add_argument('--model', default='Qwen/Qwen2.5-3B-Instruct')
    p.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    p.add_argument('--out', default='planner/outputs')
    args = p.parse_args(argv)
    digest = run_once(
        snapshot=args.snapshot, backend=args.backend,
        model=args.model, base_url=args.base_url, out_dir=args.out,
    )
    print(json.dumps(digest, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
