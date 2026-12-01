"""Synthesize Planner SFT samples from the rule dependency graph.

Produces the same chat format as ``tripartite.train_split.extract_planner_examples``
so Qwen LoRA training and ``tripartite.evaluate --role planner`` both work.
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from tripartite.train_split import PLANNER_SYSTEM

from planner.rule_planner import (
    bootstrap_progress,
    compute_deps_flags,
    load_dep_graph,
    plan_next_subgoal,
    update_progress,
)


def _fake_done_report(subgoal, *, elapsed=20.0, actions=8):
    target = subgoal.get('target') or {}
    delta = {}
    if target.get('kind') == 'item':
        delta[target['name']] = int(target.get('count') or 1)
    elif target.get('kind') == 'recipe':
        delta[target['name']] = int(target.get('count') or 1)
    return {
        'schema': 'subgoal_report/v1',
        'subgoal_id': subgoal['subgoal_id'],
        'rev': subgoal['rev'],
        'status': 'done',
        'code': None,
        'detail': {
            'elapsed_s': elapsed,
            'actions': actions,
            'final_inventory_delta': delta,
        },
        'snapshot': {'health': 20, 'food': 18, 'pos': [0.0, 64.0, 0.0], 'dim': 'overworld'},
    }


def _fake_fail_report(subgoal, code='no_progress'):
    return {
        'schema': 'subgoal_report/v1',
        'subgoal_id': subgoal['subgoal_id'],
        'rev': subgoal['rev'],
        'status': 'blocked' if code in {'unreachable', 'missing_precondition',
                                        'missing_tool', 'missing_ingredients'} else 'failed',
        'code': code,
        'detail': {'elapsed_s': 45.0, 'actions': 12},
        'snapshot': {'health': 16, 'food': 12, 'pos': [2.0, 64.0, 1.0], 'dim': 'overworld'},
    }


def _apply_success_inventory(inv, subgoal, graph):
    """Bump inventory to satisfy the milestone that produced this subgoal."""
    inv = dict(inv)
    target = subgoal.get('target') or {}
    if target.get('kind') == 'item':
        name = target['name']
        need = int(target.get('count') or 1)
        inv[name] = max(inv.get(name, 0), need)
    elif target.get('kind') == 'recipe':
        name = target['name']
        inv[name] = max(inv.get(name, 0), int(target.get('count') or 1))
    elif target.get('kind') == 'block':
        # Mining stone-like → cobblestone
        inv['cobblestone'] = max(inv.get('cobblestone', 0), 8)
    elif target.get('kind') == 'procedure' and target.get('name') == 'smelt_in_furnace':
        inv['iron_ingot'] = max(inv.get('iron_ingot', 0), 3)
        inv['raw_iron'] = max(0, inv.get('raw_iron', 3) - 3)
    elif target.get('kind') == 'advancement':
        pass
    # Also satisfy any inventory_need on matching milestone by intent/target name
    for ms in graph['milestones']:
        need = ms.get('inventory_need') or {}
        if need and all(inv.get(k, 0) >= v for k, v in need.items()):
            continue
        sg = ms.get('subgoal') or {}
        if sg.get('intent') == subgoal.get('intent') and sg.get('target') == target:
            for k, v in need.items():
                inv[k] = max(inv.get(k, 0), int(v))
    return inv


def _example(progress, report, subgoal):
    user = {'progress': progress, 'report': report}
    return {
        'messages': [
            {'role': 'system', 'content': PLANNER_SYSTEM},
            {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
            {'role': 'assistant', 'content': json.dumps(subgoal, ensure_ascii=False, separators=(',', ':'))},
        ],
        'split_role': 'planner',
        'source': 'synth_deps',
    }


def synthesize_episode(graph, *, rng, fail_prob=0.25):
    """Walk the full chain; inject occasional failures to teach branching."""
    examples = []
    progress = bootstrap_progress(graph)
    # Kickoff: cancelled bootstrap report → first subgoal
    kick_report = {
        'schema': 'subgoal_report/v1',
        'subgoal_id': 'sg_boot',
        'rev': 0,
        'status': 'cancelled',
        'code': 'cancelled',
    }
    sg = plan_next_subgoal(progress, kick_report, graph=graph, rev=0)
    examples.append(_example(progress, kick_report, sg))

    steps = 0
    max_steps = len(graph['milestones']) * 4
    while steps < max_steps:
        steps += 1
        # Decide success vs fail
        do_fail = rng.random() < fail_prob and steps < max_steps - 1
        if do_fail:
            code = rng.choice(['no_progress', 'timeout', 'unreachable', 'missing_precondition'])
            report = _fake_fail_report(sg, code=code)
            inv = dict(progress.get('inventory_key') or {})
            progress = update_progress(progress, report, graph=graph, inventory_key=inv)
        else:
            report = _fake_done_report(sg)
            inv = _apply_success_inventory(progress.get('inventory_key') or {}, sg, graph)
            # Mark advancement if needed
            adv = list(progress.get('completed_advancements') or [])
            if sg.get('target', {}).get('kind') == 'advancement':
                aid = sg['target']['id']
                if aid not in adv:
                    adv.append(aid)
            progress = update_progress(
                progress, report, graph=graph,
                inventory_key=inv, completed_advancements=adv,
            )

        # Stop if all deps done
        flags = compute_deps_flags(graph, progress.get('inventory_key') or {},
                                   progress.get('completed_advancements'))
        if all(flags.get(ms['id']) for ms in graph['milestones']):
            break

        sg = plan_next_subgoal(progress, report, graph=graph, rev=progress['rev'])
        examples.append(_example(progress, report, sg))

        if sg.get('target', {}).get('kind') == 'advancement' and not do_fail:
            # Final success path
            report = _fake_done_report(sg)
            adv = list(progress.get('completed_advancements') or [])
            aid = sg['target']['id']
            if aid not in adv:
                adv.append(aid)
            progress = update_progress(
                progress, report, graph=graph,
                inventory_key=progress.get('inventory_key'),
                completed_advancements=adv,
            )
            break
    return examples


def synthesize(n_episodes=64, seed=0, fail_prob=0.25, graph_path=None):
    graph = load_dep_graph(graph_path)
    rng = random.Random(seed)
    all_ex = []
    for i in range(n_episodes):
        all_ex.extend(synthesize_episode(graph, rng=random.Random(seed + i), fail_prob=fail_prob))
    return all_ex


def write_split(examples, out_dir, *, valid_ratio=0.15, seed=0):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    shuffled = list(examples)
    rng.shuffle(shuffled)
    n_valid = max(1, int(len(shuffled) * valid_ratio)) if shuffled else 0
    valid = shuffled[:n_valid]
    train = shuffled[n_valid:]
    for name, rows in (('train.jsonl', train), ('valid.jsonl', valid)):
        path = out / name
        with path.open('w', encoding='utf-8') as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + '\n')
    meta = {
        'n_total': len(shuffled),
        'n_train': len(train),
        'n_valid': len(valid),
        'format': 'tripartite.train_split planner chat',
    }
    (out / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')
    return meta


def main(argv=None):
    p = argparse.ArgumentParser(description='Synthesize Planner SFT data for Qwen')
    p.add_argument('--episodes', type=int, default=64)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--fail-prob', type=float, default=0.25)
    p.add_argument('--graph', default=None)
    p.add_argument('--out', default='planner/sft_data')
    args = p.parse_args(argv)
    examples = synthesize(args.episodes, seed=args.seed, fail_prob=args.fail_prob,
                          graph_path=args.graph)
    meta = write_split(examples, args.out, seed=args.seed)
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()
