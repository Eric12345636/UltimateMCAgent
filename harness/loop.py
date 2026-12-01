"""Tripartite episode loop: Planner → Perceiver → Actor → Report → Progress."""
from __future__ import annotations

import time
import uuid
from pathlib import Path

from harness import HARNESS_VERSION
from harness._paths import ensure_path
from harness.adapters.actor_backend import make_actor
from harness.adapters.perceiver_backend import maybe_perceive, patch_only
from harness.adapters.planner_backend import make_planner
from harness.flags import update_flags

ensure_path()

from actor.api_world import ApiError  # noqa: E402
from tripartite.actor import validate_actor_action  # noqa: E402
from tripartite.report import validate_report  # noqa: E402
from tripartite.scene import empty_scene  # noqa: E402
from tripartite.subgoal import evaluate_done_when  # noqa: E402
from tripartite.trajectory import TrajectoryWriter  # noqa: E402


def _now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def _build_allowlist(decision, scene):
    allow = []
    dargs = decision.get('args') or {}
    dpos = dargs.get('pos')
    action = decision.get('action')
    if action in {'move_to', 'get_block', 'place', 'dig'} and isinstance(dpos, list):
        allow.append({'pos': list(dpos)})
    if action == 'look' and all(k in dargs for k in ('x', 'y', 'z')):
        allow.append({'pos': [dargs['x'], dargs['y'], dargs['z']]})
    if action == 'look' and isinstance(dpos, list):
        allow.append({'pos': list(dpos)})
    if action in {'attack', 'shoot', 'look'} and 'entity_id' in dargs:
        allow.append({'entity_id': dargs['entity_id']})
    try:
        sp = (scene.get('self') or {}).get('pos') or [0, 64, 0]
        sx, sy, sz = int(sp[0]), int(sp[1]), int(sp[2])
        for ox, oy, oz in (
            (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1),
            (1, 1, 0), (1, -1, 0), (-1, 1, 0), (0, 1, 1),
        ):
            allow.append({'pos': [sx + ox, sy + oy, sz + oz]})
    except (TypeError, ValueError, IndexError):
        pass
    return allow


def _inventory_delta(before, after):
    keys = set(before) | set(after)
    out = {}
    for k in keys:
        d = int(after.get(k, 0) or 0) - int(before.get(k, 0) or 0)
        if d:
            out[k] = d
    return out


def run_episode(world, cfg, *, out_path, stop_at_ms=None, log=print):
    """Run until planner returns None, max_steps, or stop_at_ms wall clock."""
    planner = make_planner(cfg)
    decide_fn = make_actor(cfg)
    max_steps = int(cfg.get('max_steps') or 500)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    inv0 = world.snapshot_inventory()
    planner.progress['inventory_key'] = dict(inv0)
    flags = set()
    scene = empty_scene()
    report = None
    steps = 0
    run_id = f"harness-{uuid.uuid4().hex[:10]}"
    t0 = time.time()
    ok_task = False

    with TrajectoryWriter(out_path, validate=True) as w:
        w.meta(
            run_id=run_id,
            started_at=_now_iso(),
            harness_version=HARNESS_VERSION,
            policy=cfg.get('policy'),
            model=cfg.get('actor_model') if cfg.get('policy') == 'model' else 'rules_actor',
            backend=cfg.get('backend') or 'api',
            api=cfg.get('api'),
        )

        while steps < max_steps:
            if stop_at_ms is not None and int(time.time() * 1000) >= stop_at_ms:
                log({'event': 'round_end', 'reason': 'duration'})
                break

            inv = world.snapshot_inventory()
            scene = patch_only(world, scene)
            flags = update_flags(flags, scene=scene, inventory=inv)

            if report is None and steps == 0:
                subgoal = planner.kickoff()
            else:
                subgoal = planner.on_report(
                    report,
                    inventory_key=inv,
                    elapsed_s=time.time() - t0,
                )
            if subgoal is None:
                ok_task = True
                break

            w.subgoal(subgoal)
            scene, pinfo = maybe_perceive(world, scene, 'new_subgoal', force=True)
            flags = update_flags(flags, scene=scene, inventory=world.snapshot_inventory())
            w.scene(scene, trigger='new_subgoal')
            log({'event': 'subgoal', 'id': subgoal.get('subgoal_id'), 'perceive': pinfo})

            baseline = dict(world.snapshot_inventory())
            recent = []
            sub_actions = 0
            sub_t0 = time.time()
            status = 'running'
            code = None
            budget = subgoal.get('budget') or {}

            while steps < max_steps:
                if stop_at_ms is not None and int(time.time() * 1000) >= stop_at_ms:
                    status = 'cancelled'
                    code = 'cancelled'
                    break

                steps += 1
                sub_actions += 1
                inv = world.snapshot_inventory()
                st = world.snapshot_status()
                flags = update_flags(flags, scene=scene, recent=recent, inventory=inv)

                state = {
                    'inventory': inv,
                    'inventory_baseline': baseline,
                    'health': st.get('health', 20),
                    'food': st.get('food', 20),
                    'dim': st.get('dim') or 'overworld',
                    'pos': list(st.get('pos') or [0, 64, 0]),
                    'entities': [],
                    'blocks': {},
                    'flags': flags,
                    'advancements': [],
                }
                if evaluate_done_when(subgoal['done_when'], state):
                    status, code = 'done', None
                    break
                if sub_actions > int(budget.get('max_actions') or 80):
                    status, code = 'failed', 'max_actions'
                    break
                if time.time() - sub_t0 > float(budget.get('timeout_s') or 300):
                    status, code = 'failed', 'timeout'
                    break
                if not st.get('alive', True):
                    status, code = 'failed', 'dead'
                    break

                # procedure targets: Harness-owned (stub → blocked)
                target = subgoal.get('target') or {}
                if target.get('kind') == 'procedure':
                    status, code = 'blocked', 'missing_precondition'
                    log({'event': 'procedure_stub', 'name': target.get('name')})
                    break

                outcome = decide_fn(subgoal, scene, recent)
                decision = outcome['decision']
                allow = _build_allowlist(decision, scene)
                try:
                    decision = validate_actor_action(
                        decision, scene, observe_allowlist=allow,
                    )
                except Exception as exc:  # noqa: BLE001
                    recent.append({
                        'action': decision.get('action'),
                        'ok': False,
                        'error': str(exc),
                        'reason': decision.get('reason'),
                    })
                    w.trace(
                        observation={'subgoal': subgoal, 'scene': scene, 'recent': recent[-8:]},
                        decision=decision,
                        result=None,
                        error={'code': 'ungrounded', 'message': str(exc)},
                    )
                    continue

                err = None
                result = None
                try:
                    if getattr(world, 'busy', False) and decision['action'] not in {
                        'status', 'inventory', 'events', 'stop', 'posture', 'look', 'wait',
                    }:
                        try:
                            world.execute('stop', {})
                        except (ApiError, OSError, RuntimeError):
                            pass
                    result = world.execute(decision['action'], decision.get('args') or {})
                except ApiError as exc:
                    err = {'code': exc.code, 'message': str(exc)}
                    if exc.code == 'dead':
                        status, code = 'failed', 'dead'
                except Exception as exc:  # noqa: BLE001
                    err = {'code': 'api_error', 'message': str(exc)}

                scene = patch_only(world, scene)
                rec = {
                    'action': decision.get('action'),
                    'ok': err is None,
                    'error': (err or {}).get('code') if err else None,
                    'reason': decision.get('reason'),
                    'item': (decision.get('args') or {}).get('item'),
                    'pos': (decision.get('args') or {}).get('pos'),
                }
                recent.append(rec)
                recent = recent[-64:]
                w.trace(
                    observation={
                        'subgoal': subgoal,
                        'scene': scene,
                        'recent': recent[-8:],
                        'observe_allowlist': allow,
                    },
                    decision=decision,
                    result=result,
                    error=err,
                )
                log({
                    'event': 'step',
                    'n': steps,
                    'action': decision.get('action'),
                    'ok': err is None,
                    'error': (err or {}).get('code'),
                })

                if status != 'running':
                    break
                # optional mid-subgoal full perceive on no_progress / path_not_found
                if err and err.get('code') in {'path_not_found', 'no_progress'}:
                    scene, _ = maybe_perceive(world, scene, err['code'], force=False)

            final_inv = world.snapshot_inventory()
            report = {
                'schema': 'subgoal_report/v1',
                'subgoal_id': subgoal['subgoal_id'],
                'rev': subgoal.get('rev', 0),
                'status': status if status != 'running' else 'failed',
                'code': code if status != 'done' else None,
                'detail': {
                    'elapsed_s': round(time.time() - sub_t0, 2),
                    'actions': sub_actions,
                    'final_inventory_delta': _inventory_delta(baseline, final_inv),
                },
                'snapshot': {
                    'health': getattr(world, 'health', 20),
                    'food': getattr(world, 'food', 20),
                    'pos': list(getattr(world, 'pos', [0, 64, 0])),
                    'dim': getattr(world, 'dim', 'overworld'),
                },
            }
            if report['status'] == 'running':
                report['status'] = 'failed'
                report['code'] = report['code'] or 'timeout'
            if report['status'] == 'done':
                report['code'] = None
            elif report['status'] in {'failed', 'blocked'} and not report.get('code'):
                report['code'] = 'missing_precondition' if report['status'] == 'blocked' else 'timeout'
            validate_report(report)
            w.report(report, progress=planner.progress)
            log({'event': 'report', 'status': report['status'], 'code': report.get('code')})

            if report['status'] == 'cancelled':
                break

        w.complete(ok=ok_task, task='iron_tools', steps=steps, elapsed_s=round(time.time() - t0, 2))

    return {
        'run_id': run_id,
        'ok': ok_task,
        'steps': steps,
        'path': str(out_path),
        'inventory': world.snapshot_inventory(),
        'flags': sorted(flags),
    }
