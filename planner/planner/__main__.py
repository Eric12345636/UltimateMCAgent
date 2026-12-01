"""CLI: ``python -m planner`` / ``python -m planner synth`` / ``python -m planner miniloop``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def cmd_plan(args):
    from planner.rule_planner import RulePlanner

    planner = RulePlanner(args.graph)
    if args.progress and args.report:
        progress = json.loads(Path(args.progress).read_text(encoding='utf-8'))
        report = json.loads(Path(args.report).read_text(encoding='utf-8'))
        planner.progress = progress
        sg = planner.on_report(report)
    else:
        sg = planner.kickoff()
    print(json.dumps(sg, ensure_ascii=False, indent=2))


def cmd_synth(args):
    from planner.train.synth_data import main as synth_main
    synth_main([
        '--episodes', str(args.episodes),
        '--seed', str(args.seed),
        '--out', args.out,
    ] + (['--graph', args.graph] if args.graph else []))


def cmd_miniloop(args):
    from planner.harness.miniloop import main as loop_main
    argv = ['--snapshot', args.snapshot, '--backend', args.backend, '--out', args.out]
    if args.backend == 'qwen':
        argv += ['--model', args.model, '--base-url', args.base_url]
    loop_main(argv)


def main(argv=None):
    p = argparse.ArgumentParser(prog='planner', description='Minecraft tripartite Planner')
    sub = p.add_subparsers(dest='cmd', required=True)

    p_plan = sub.add_parser('plan', help='Emit one subgoal (rules)')
    p_plan.add_argument('--graph', default=None)
    p_plan.add_argument('--progress', default=None)
    p_plan.add_argument('--report', default=None)
    p_plan.set_defaults(func=cmd_plan)

    p_synth = sub.add_parser('synth', help='Synthesize Qwen SFT jsonl')
    p_synth.add_argument('--episodes', type=int, default=64)
    p_synth.add_argument('--seed', type=int, default=0)
    p_synth.add_argument('--out', default='planner/sft_data')
    p_synth.add_argument('--graph', default=None)
    p_synth.set_defaults(func=cmd_synth)

    p_loop = sub.add_parser('miniloop', help='Offline Planner→Perceiver wiring')
    p_loop.add_argument('--snapshot', default='perceiver/outputs/snapshot.json')
    p_loop.add_argument('--backend', choices=['rules', 'qwen'], default='rules')
    p_loop.add_argument('--model', default='Qwen/Qwen2.5-3B-Instruct')
    p_loop.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    p_loop.add_argument('--out', default='planner/outputs')
    p_loop.set_defaults(func=cmd_miniloop)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == '__main__':
    main()
