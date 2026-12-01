"""Competition / local test shell: wait start → login → ready+survival → loop → score."""
from __future__ import annotations

import json
import signal
import time
from pathlib import Path

from harness._paths import ensure_path
from harness.config import load_config
from harness.loop import run_episode
from harness.rules import completed_advancements, load_scoring_table
from harness.world import connect_api_world, wait_ready_survival

ensure_path()

from actor.api_world import ApiError  # noqa: E402
from actor.mock_world import MockWorld  # noqa: E402


def _log(event):
    print(json.dumps(event, ensure_ascii=False), flush=True)


def _wait_until(start_ms):
    if start_ms is None:
        return
    now = int(time.time() * 1000)
    if now >= start_ms:
        return
    delay = (start_ms - now) / 1000.0
    _log({'event': 'wait_start', 'sleep_s': round(delay, 1)})
    time.sleep(delay)


def run_from_config(path, *, require_gamemode='survival'):
    cfg = load_config(path)
    stop = {'flag': False}

    def _cancel(*_a):
        stop['flag'] = True

    signal.signal(signal.SIGINT, _cancel)
    try:
        signal.signal(signal.SIGTERM, _cancel)
    except (AttributeError, ValueError):
        pass

    _wait_until(cfg['start_ms'])

    if cfg.get('backend') == 'mock':
        world = MockWorld(seed=0, scenario='table')
        t0 = int(time.time() * 1000)
    else:
        world = connect_api_world(cfg)
        _log({'event': 'login_ok', 'api': cfg['api'], 'user': cfg.get('username')})
        st = wait_ready_survival(
            world,
            timeout_s=cfg['ready_timeout_s'],
            require_gamemode=require_gamemode,
        )
        t0 = cfg['start_ms'] if cfg['start_ms'] is not None else int(time.time() * 1000)
        _log({
            'event': 'ready',
            'gamemode': st.get('gamemode') or st.get('gameMode'),
            'ready': st.get('ready'),
            'pos': st.get('pos'),
        })

    stop_at = t0 + int(cfg['duration_s']) * 1000
    out_dir = Path(cfg['out_dir'])
    if not out_dir.is_absolute():
        out_dir = Path(cfg['base_dir']) / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"traj_{int(time.time())}.jsonl"

    def log_and_stop(ev):
        _log(ev)
        if stop['flag']:
            raise KeyboardInterrupt

    try:
        summary = run_episode(
            world, cfg, out_path=out_path, stop_at_ms=stop_at, log=log_and_stop,
        )
    except KeyboardInterrupt:
        _log({'event': 'interrupted'})
        summary = {'ok': False, 'path': str(out_path), 'interrupted': True}
        try:
            world.execute('stop', {})
        except Exception:  # noqa: BLE001
            pass

    # scoring (best-effort)
    score = None
    if cfg.get('rules_path') and cfg.get('backend') != 'mock':
        try:
            table = load_scoring_table(
                cfg['rules_path'],
                cfg.get('confirmed_advancements'),
                large_island=cfg.get('large_island'),
            )
            adv = world._raw('advancements', {})
            items = adv.get('advancements') if isinstance(adv, dict) else adv
            score = completed_advancements(
                items or [], table, t0, int(time.time() * 1000),
            )
            score = {
                'points': score['points'],
                'scored': sorted(score['scored']),
                'completed_n': len(score['completed']),
            }
        except Exception as exc:  # noqa: BLE001
            score = {'error': str(exc)}

    # logout when we logged in with password
    if cfg.get('backend') != 'mock' and not cfg.get('token'):
        try:
            world._raw('auth/logout', {})
        except Exception:  # noqa: BLE001
            pass

    result = {'summary': summary, 'score': score, 'api': cfg['api'], 't0_ms': t0}
    _log({'event': 'complete', **result})
    return result
