"""CLI: ``python -m perceiver`` (live) or ``python -m perceiver --offline SNAPSHOT.json``."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .config import Settings
from .mcapi import ApiError
from .runner import Session, perceive_live, perceive_offline


def _fmt_pos(pos):
    if not pos:
        return '?'
    return '[' + ','.join(f'{v:g}' if isinstance(v, float) else str(v) for v in pos) + ']'


def _print_report(perceive, settings, path, *, verbose=False):
    scene = perceive.scene
    scan = perceive.diag.get('scan') or {}
    build = perceive.diag.get('build') or {}
    calls = perceive.diag.get('calls') or {}
    self_ = scene.get('self') or {}
    threat = scene.get('threat') or {}

    print('== Perceiver ==')
    print(f"bot     : pos={_fmt_pos(self_.get('pos'))} dim={self_.get('dim')} "
          f"health={self_.get('health')} food={self_.get('food')} ready={self_.get('ready')}")
    print(f"scan    : radius={scan.get('radius')} types={scan.get('types_requested')} "
          f"blocks={scan.get('blocks_observed')} entities={scan.get('entities')} "
          f"api_calls={calls.get('calls')} api_ms={calls.get('ms')}")
    if scan.get('errors'):
        for err in scan['errors'][:5]:
            print(f"  ! {err.get('type')}: {err.get('code')} {err.get('message')}")
    print(f"build   : {build.get('blocks_used')}/{build.get('blocks_observed')} blocks used, "
          f"{build.get('components')} components, {build.get('pois_available')} POIs available, "
          f"{build.get('build_ms')} ms")
    print(f"threat  : {threat.get('level')} {threat.get('nearest') or ''}".rstrip())
    print(f"pois    : {build.get('pois_selected')} selected "
          f"(truncated {build.get('pois_truncated')})")

    pois = scene.get('pois') or []
    if pois:
        width = max(len(str(p.get('label'))) for p in pois)
        for poi in pois:
            members = len(poi.get('member_ids') or [])
            print(f"  {poi.get('id'):<7} {str(poi.get('label')):<{width}}  {poi.get('kind'):<17} "
                  f"n={poi.get('count'):<5} d={poi.get('dist'):<5} anchor={_fmt_pos(poi.get('anchor'))} "
                  f"cands={members}")
    else:
        print('  (none)')

    cand = scene.get('candidates') or {}
    feasible = [r['item'] for r in cand.get('recipes') or [] if r.get('feasible')]
    print(f"cands   : blocks={len(cand.get('blocks') or [])} entities={len(cand.get('entities') or [])} "
          f"recipes={len(cand.get('recipes') or [])} feasible={feasible[:8]}")
    print(f"scene   : rev={scene.get('rev')} stale={(scene.get('freshness') or {}).get('stale')} "
          f"known_types={len((scene.get('memory') or {}).get('known_types') or [])}")
    print(f"wrote   : {path}")
    if verbose:
        print(json.dumps({'scan': scan, 'build': build}, ensure_ascii=False, indent=2))


def _write_scene(scene, out):
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(scene, ensure_ascii=False, indent=1), encoding='utf-8')
    return path


def _settings_from_args(args):
    overrides = {'radius': args.radius, 'discover_radius': args.discover_radius,
                 'include_allowlist': not args.no_allowlist,
                 'cap_pois': args.cap_pois, 'cap_blocks': args.cap_blocks,
                 'cap_per_poi': args.cap_per_poi}
    if args.base_url:
        overrides['base_url'] = args.base_url
    return Settings(**overrides)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='python -m perceiver',
        description='Rule-based Perceiver: full observation scan -> scene/v1 (pois + candidates).')
    parser.add_argument('--offline', metavar='BUNDLE_JSON',
                        help='build the scene from a captured snapshot/bundle instead of the live API')
    parser.add_argument('--radius', type=int, default=32, help='scan radius in blocks (default 32)')
    parser.add_argument('--discover-radius', type=int, default=24,
                        help='summary-census radius used to enumerate block names (default 24)')
    parser.add_argument('--no-allowlist', action='store_true',
                        help='only probe types found by the census (faster, may miss rare ores)')
    parser.add_argument('--cap-pois', type=int, default=12)
    parser.add_argument('--cap-blocks', type=int, default=96)
    parser.add_argument('--cap-per-poi', type=int, default=24)
    parser.add_argument('--out', help='scene JSON path (default: perceiver/outputs/scene_<ts>.json)')
    parser.add_argument('--print-scene', action='store_true', help='dump the scene JSON to stdout')
    parser.add_argument('--verbose', action='store_true', help='also dump scan/build diagnostics')
    parser.add_argument('--watch', type=float, default=0.0,
                        help='repeat every N seconds (0 = one shot)')
    parser.add_argument('--ready-timeout', type=float, default=30.0)
    parser.add_argument('--base-url', help='API base URL (default: $MC_API_BASE or localhost:18900)')
    args = parser.parse_args(argv)

    settings = _settings_from_args(args)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    started = time.time()

    try:
        if args.offline:
            perceive = perceive_offline(args.offline, settings)
            out = args.out or f'{settings.output_dir}/scene_offline_{stamp}.json'
            path = _write_scene(perceive.scene, out)
            _print_report(perceive, settings, path, verbose=args.verbose)
            if args.print_scene:
                print(json.dumps(perceive.scene, ensure_ascii=False, indent=1))
            return 0

        with Session(settings) as session:
            session.ready(timeout_s=args.ready_timeout)
            prev_scene = None
            while True:
                perceive = perceive_live(session.api, settings, prev_scene=prev_scene,
                                         wait_ready=False)
                prev_scene = perceive.scene
                out = args.out or f'{settings.output_dir}/scene_{time.strftime("%Y%m%d-%H%M%S")}.json'
                path = _write_scene(perceive.scene, out)
                print(json.dumps({'elapsed_s': round(time.time() - started, 2)}, ensure_ascii=False))
                _print_report(perceive, settings, path, verbose=args.verbose)
                if args.print_scene:
                    print(json.dumps(perceive.scene, ensure_ascii=False, indent=1))
                if args.watch <= 0:
                    break
                time.sleep(args.watch)
        return 0
    except ApiError as exc:
        print(f'api error: {exc.code}: {exc.message}', file=sys.stderr)
        if exc.extra:
            print(json.dumps(exc.extra, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
