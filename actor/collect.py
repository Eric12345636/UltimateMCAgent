"""最小采数环：规则 P/V +（规则/Ollama）Actor → TrajectoryWriter。

支持任务：
  table — 原木→木板→工作台
  mine  — 木镐→挖石→石镐→下矿→挖煤/铁→地底探索

示例：
  python -m actor.collect --task mine --episodes 20 --backend mock
  python -m actor.collect --task mine --episodes 3 --backend api
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tripartite.progress import apply_report_to_progress, empty_progress
from tripartite.subgoal import evaluate_done_when
from tripartite.trajectory import TrajectoryWriter

from .api_world import ApiError, ApiWorld
from .mock_world import MockWorld
from .rules_actor import LOG_TYPES, decide_rules, decision_stall, force_unstuck_decision
from .rules_perceiver import build_candidates, full_perceive, patch_after_action
from .rules_planner import (
    TASK_IRON, TASK_MINE, TASK_OBSIDIAN, TASK_PORTAL, TASK_STORY, TASK_TABLE,
    next_subgoal, task_complete,
)


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _deps_from_inv(inv, prev=None, *, sticky_tools=True):
    """背包推导 deps；默认镐/工作台粘住（镐用坏不退链）。

    死亡掉落开启时必须 sticky_tools=False，否则空包仍被当成「已有石镐」。
    """
    inv = inv or {}
    prev = prev or {} if sticky_tools else {}

    def _stick(have_now, key):
        return bool(have_now) or (bool(prev.get(key)) if sticky_tools else False)

    return {
        'have_oak_log': _stick(inv.get('oak_log', 0) >= 1, 'have_oak_log'),
        'have_planks': _stick(inv.get('oak_planks', 0) >= 4, 'have_planks'),
        'have_crafting_table': _stick(
            inv.get('crafting_table', 0) >= 1, 'have_crafting_table'),
        'have_wooden_pickaxe': _stick(
            inv.get('wooden_pickaxe', 0) >= 1, 'have_wooden_pickaxe'),
        'have_stone_pickaxe': _stick(
            inv.get('stone_pickaxe', 0) >= 1, 'have_stone_pickaxe'),
        'have_cobble': _stick(inv.get('cobblestone', 0) >= 3, 'have_cobble'),
        'have_ore': _stick(
            inv.get('coal', 0) >= 1
            or inv.get('raw_iron', 0) >= 1
            or inv.get('iron_ore', 0) >= 1,
            'have_ore',
        ),
    }


def _merge_find_blocks(scene, world, result):
    from .rules_perceiver import _fetch_hostiles
    blocks = result.get('blocks') or []
    inv = world.snapshot_inventory()
    pois, cands, recipes = build_candidates(blocks, inv)
    from tripartite.scene import apply_full_perceive, patch_scene
    status = world.snapshot_status()
    scene = patch_scene(scene, status=status, inventory=inv)
    entities = _fetch_hostiles(world, radius=28)
    return apply_full_perceive(
        scene, pois=pois, blocks=cands, entities=entities, recipes=recipes,
    )


def _policy_fn(policy, model, base_url):
    if policy == 'rules':
        def _fn(subgoal, scene, recent):
            decision = decide_rules(subgoal, scene, recent)
            if not isinstance(decision, dict) or not decision.get('action'):
                # dig_or_approach 等可能返回 None；禁止把 None 传进执行环
                decision = force_unstuck_decision(scene, recent) or {
                    'reason': '空决策兜底 wait',
                    'action': 'wait',
                    'args': {'seconds': 1},
                }
            return {'ok': True, 'decision': decision, 'fallback': False}
        return _fn

    from .infer import decide

    def _fn(subgoal, scene, recent):
        return decide(
            subgoal, scene, recent,
            base_url=base_url, model=model,
            max_retries=1, fallback_on_fail=True, temperature=0.1,
        )
    return _fn


RESET_ITEMS = (
    'crafting_table', 'furnace', 'oak_planks', 'birch_planks', 'spruce_planks',
    'oak_log', 'birch_log', 'spruce_log', 'jungle_log', 'stick',
    'wooden_pickaxe', 'stone_pickaxe', 'iron_pickaxe', 'cobblestone',
    'coal', 'charcoal', 'raw_iron', 'iron_ore', 'iron_ingot',
    'iron_sword', 'iron_shovel', 'iron_axe',
    'iron_boots', 'iron_helmet', 'iron_leggings', 'iron_chestplate',
    'diamond', 'lapis_lazuli', 'granite', 'andesite', 'diorite',
    'cobbled_deepslate', 'tuff',
    'bucket', 'water_bucket', 'lava_bucket', 'obsidian',
    'flint', 'flint_and_steel', 'gravel',
    # 保留 dirt：真服垫高/脱困用
)


def _reset_inventory(world):
    inv = world.snapshot_inventory()
    for item in RESET_ITEMS:
        n = int(inv.get(item, 0) or 0)
        if n <= 0:
            continue
        try:
            world.execute('drop', {'item': item, 'count': n})
        except (ApiError, RuntimeError, OSError):
            pass


def _detach_coe(world):
    """兼容旧本地 CoE：有则卸掉；源站无 controller/* 时（404 等）静默跳过。"""
    try:
        world._raw('controller/detach', {})
    except (ApiError, RuntimeError, OSError, AttributeError):
        pass


def _make_world(backend, *, seed, api_url, username, task, reset_inventory=False):
    if backend == 'mock':
        mine_tasks = {TASK_MINE, TASK_IRON, TASK_OBSIDIAN, TASK_PORTAL, TASK_STORY}
        return MockWorld(seed=seed, scenario='mine' if task in mine_tasks else 'table')
    world = ApiWorld(base_url=api_url, username=username)
    world.login()
    world.wait_ready(timeout=180)
    _detach_coe(world)
    if reset_inventory:
        _reset_inventory(world)
    return world


# reset_inventory 默认：api 开局清空；可用 --no-reset 续跑


def _bootstrap_leave_spawn(world, *, tries=10, safe_r=220):
    """真服开局：相对世界原点的保护区外再采。

    新出生点若已远离原点（如 ±3000），只做就近找树，不再往 (0,0) 附近的绝对坐标跑。
    """
    try:
        st = world.snapshot_status()
        pos = st.get('pos') or [0, 64, 0]
        y = int(round(float(pos[1])))
        y_up = y + 2
        r0 = math.hypot(float(pos[0]), float(pos[2]))
        # 已在远区：跳过「撤向固定坐标」，那些点靠近旧出生保护圈
        if r0 >= safe_r:
            far_dests = ()
        else:
            # 1) 纯移动远撤（保护区内 dig 会 protected_region）
            far_dests = (
                [280, y_up, 180], [320, y_up, -140], [-260, y_up, 160], [240, y_up, -260],
                [-300, y, -120], [340, y_up, 60], [-220, y_up, 240], [200, y, 300],
                [360, y_up, -80], [-320, y_up, 40], [180, y_up, -320], [-180, y_up, -280],
            )
        move_kw = {'range': 10, 'allow_partial': True, 'timeout': 12000}
        for dest in far_dests[:tries]:
            if math.hypot(float(pos[0]), float(pos[2])) >= safe_r:
                break
            before = list(pos)
            try:
                world.execute('move_to', {'pos': dest, **move_kw})
            except (ApiError, RuntimeError, OSError):
                pass
            pos = world.snapshot_status().get('pos') or before
            # 径向大步推进，y 略抬帮助爬出坑
            if math.hypot(float(pos[0]), float(pos[2])) < safe_r:
                sx, sy, sz = float(pos[0]), float(pos[1]), float(pos[2])
                mag = math.hypot(sx, sz) or 1.0
                step = [
                    int(sx + 28 * sx / mag),
                    int(round(sy + 1)),
                    int(sz + 28 * sz / mag),
                ]
                try:
                    world.execute('move_to', {
                        'pos': step, 'range': 4, 'allow_partial': True, 'timeout': 10000,
                    })
                except (ApiError, RuntimeError, OSError):
                    pass
                pos = world.snapshot_status().get('pos') or pos

        # 2) 够远后再找树；靠近时带目标高度
        if math.hypot(float(pos[0]), float(pos[2])) >= safe_r * 0.6:
            try:
                result = world.execute(
                    'find_blocks',
                    {'types': list(LOG_TYPES), 'radius': 64, 'limit': 8},
                )
                logs = result.get('blocks') or []
            except (ApiError, RuntimeError, OSError):
                logs = []
            if logs:
                logs = sorted(
                    logs,
                    key=lambda b: (
                        abs(float(b['pos'][1]) - float(pos[1])),
                        float(b.get('dist') or 99),
                    ),
                )
                t = logs[0]['pos']
                # 朝树走：y 取自身与树之间的步进，而不是压成同层
                ty = int(round(float(pos[1])))
                if float(t[1]) > float(pos[1]) + 0.8:
                    ty = int(round(float(pos[1]) + 2))
                elif float(t[1]) < float(pos[1]) - 0.8:
                    ty = int(round(float(pos[1]) - 2))
                try:
                    world.execute(
                        'move_to',
                        {
                            'pos': [int(t[0]), ty, int(t[2])],
                            'range': 3,
                            'allow_partial': True,
                            'timeout': 15000,
                        },
                    )
                except (ApiError, RuntimeError, OSError):
                    pass
                pos = world.snapshot_status().get('pos') or pos
                if math.dist(
                    [float(pos[0]), float(pos[1]), float(pos[2])],
                    [float(t[0]), float(t[1]), float(t[2])],
                ) <= 5.2:
                    try:
                        world.execute('dig', {'pos': list(t), 'collect': True})
                    except (ApiError, RuntimeError, OSError):
                        pass

        inv = world.snapshot_inventory()
        pos = world.snapshot_status().get('pos') or pos
        r = math.hypot(float(pos[0]), float(pos[2]))
        ok = r >= safe_r * 0.6 or any(inv.get(k, 0) >= 1 for k in LOG_TYPES)
        print(json.dumps({
            'bootstrap': 'leave_spawn',
            'ok': ok,
            'r': round(r, 1),
            'safe_r': safe_r,
            'pos': [round(float(pos[0]), 1), round(float(pos[1]), 1), round(float(pos[2]), 1)],
            'logs': {k: inv.get(k, 0) for k in LOG_TYPES if inv.get(k, 0)},
        }, ensure_ascii=False), flush=True)
        return ok
    except (ApiError, RuntimeError, OSError, Exception):
        return False


def _update_flags(flags, world, recent, subgoal):
    flags = set(flags or [])
    st = world.snapshot_status()
    y = float((st.get('pos') or [0, 64, 0])[1])
    # 以高度为准；背包有矿不能当 underground（死后重生地表仍带着 raw_iron）
    if y <= 56:
        flags.add('underground')
    if y <= -50:
        flags.add('diamond_layer')
    if 12 <= y <= 22:
        flags.add('fishbone_layer')
    try:
        inv = world.snapshot_inventory()
    except Exception:
        inv = {}
    # 仅在已较深时，用摸到矿作为补充确认
    if y <= 60 and (
        inv.get('raw_iron', 0) >= 1 or inv.get('coal', 0) >= 1 or inv.get('iron_ore', 0) >= 1
        or inv.get('diamond', 0) >= 1
    ):
        flags.add('underground')
    # 重生回地表：清掉陈旧 underground / 钻石层
    if y >= 62:
        flags.discard('underground')
        flags.discard('diamond_layer')
        flags.discard('fishbone_layer')
    if y > -40:
        flags.discard('diamond_layer')
    if y < 8 or y > 28:
        flags.discard('fishbone_layer')
    if 'underground' in flags and (subgoal or {}).get('subgoal_id') == 'sg_cave_explore':
        explores = sum(
            1 for r in (recent or [])
            if r.get('action') in {'find_blocks', 'move_to', 'dig'} and r.get('ok')
        )
        if explores >= 2:
            flags.add('explored_cave')
    for r in recent or []:
        if r.get('action') == 'place' and r.get('ok'):
            item = (r.get('item') or '')
            if item == 'crafting_table':
                flags.add('table_placed')
            if item == 'furnace':
                flags.add('furnace_placed')
    # 岩浆桶 / 黑曜石：一旦达成就粘住（放下岩浆后背包不再有 lava_bucket）
    if inv.get('lava_bucket', 0) >= 1:
        flags.add('got_lava_bucket')
    if inv.get('obsidian', 0) >= 1:
        flags.add('formed_obsidian')
    try:
        blocks = world.list_blocks(name=['obsidian', 'lava', 'water', 'nether_portal'], radius=48)
    except TypeError:
        blocks = []
    except Exception:
        blocks = []
    if any((b.get('name') or '') == 'obsidian' for b in (blocks or [])):
        flags.add('formed_obsidian')
    if any((b.get('name') or '') == 'nether_portal' for b in (blocks or [])):
        flags.add('lit_nether_portal')
    for r in recent or []:
        if r.get('action') == 'interact' and r.get('ok'):
            # mock/api 浇筑成功后 recent 可能带不成 formed；靠方块扫描兜底
            if r.get('reason') and '黑曜石' in str(r.get('reason')):
                flags.add('formed_obsidian')
            if r.get('reason') and '地狱门' in str(r.get('reason')):
                flags.add('lit_nether_portal')
    # 门框浇筑进度（仅 mock 有 portal_* API）
    try:
        if getattr(world, 'portal_frame_ready', None) and world.portal_frame_ready():
            flags.add('portal_frame_ready')
        else:
            flags.discard('portal_frame_ready')
        waiting = False
        for pos in (getattr(world, 'portal_frame_positions', lambda: [])() or []):
            _, b = world._find_block(pos) if hasattr(world, '_find_block') else (None, None)
            if b and b.get('name') == 'lava':
                waiting = True
                break
        if waiting:
            flags.add('portal_lava_waiting')
        else:
            flags.discard('portal_lava_waiting')
    except Exception:
        pass
    return flags


def run_episode(
    *,
    out_path,
    seed=0,
    max_steps=40,
    policy='rules',
    model='qwen2.5:7b',
    base_url='http://127.0.0.1:11434/v1',
    backend='mock',
    api_url='http://127.0.0.1:18900/api/v1',
    username='Eyjafjalla',
    reset_inventory=None,
    task=TASK_TABLE,
):
    do_reset = (backend == 'api') if reset_inventory is None else bool(reset_inventory)
    world = _make_world(
        backend, seed=seed, api_url=api_url, username=username, task=task,
        reset_inventory=do_reset,
    )
    if backend == 'api':
        _bootstrap_leave_spawn(world)
    progress = empty_progress(focus_type='advancement', focus_id='story/iron_tools')
    progress['inventory_key'] = dict(world.snapshot_inventory())
    progress['deps'] = _deps_from_inv(progress['inventory_key'])
    progress['resource_hints'] = ['oak_log', 'stone', 'coal_ore', 'iron_ore']
    progress['flags'] = []
    flags = set()

    decide_fn = _policy_fn(policy, model, base_url)
    run_id = f'{backend}-{task}-{seed}-{uuid.uuid4().hex[:8]}'
    started = time.time()
    steps = 0
    deaths = 0
    fled_hostile = 0
    night_ops = 0
    ok_task = False
    # 真服：死亡掉落开、昼夜/天气推进（与 mock 静止环境不同）
    live_env = {
        'keep_inventory': False,
        'time_progresses': True,
        'weather_progresses': True,
        'hostile_mobs': True,
    } if backend == 'api' else {
        'keep_inventory': True,
        'time_progresses': False,
        'weather_progresses': False,
        'hostile_mobs': False,
    }
    task_name = {
        TASK_TABLE: 'oak_log->planks->crafting_table',
        TASK_MINE: 'pickaxe->stone->descend->ore->explore',
        TASK_IRON: 'wood->stone->iron_pickaxe->gear->diamond',
        TASK_OBSIDIAN: 'iron_pickaxe->bucket->lava_bucket->obsidian',
        TASK_PORTAL: 'iron_pickaxe->obsidian->cast_portal->flint_and_steel',
        TASK_STORY: 'wood->iron_gear->diamond->lava_bucket->obsidian->nether_portal',
    }.get(task, task)

    with TrajectoryWriter(out_path, validate=True) as w:
        w.meta(
            run_id=run_id,
            started_at=_now(),
            harness_version='actor-min-collect/0.4',
            policy=policy,
            model=model if policy == 'ollama' else 'rules_actor',
            seed=seed,
            backend=backend,
            task=task_name,
            env=live_env,
        )

        report = None
        while steps < max_steps:
            flags = _update_flags(flags, world, [], None)
            progress = dict(progress)
            progress['flags'] = sorted(flags)
            progress['deps'] = {
                **_deps_from_inv(world.snapshot_inventory(), progress.get('deps')),
                **({'mine_chain_done': True} if 'explored_cave' in flags else {}),
            }

            subgoal = next_subgoal(progress, report, task=task)
            if subgoal is None:
                ok_task = True
                break
            if backend == 'api':
                subgoal = dict(subgoal)
                subgoal['budget'] = {
                    **dict(subgoal.get('budget') or {}),
                    'timeout_s': max(int((subgoal.get('budget') or {}).get('timeout_s') or 180), 480),
                    'no_progress_s': 120,
                    'max_actions': max(int((subgoal.get('budget') or {}).get('max_actions') or 30), 200),
                }

            w.subgoal(subgoal)
            scene = full_perceive(world)
            w.scene(scene, trigger='new_subgoal')

            baseline_inv = dict(world.snapshot_inventory())
            recent = []
            sub_actions = 0
            sub_t0 = time.time()
            status = 'running'
            code = None

            while steps < max_steps:
                steps += 1
                sub_actions += 1
                flags = _update_flags(flags, world, recent, subgoal)
                inv = world.snapshot_inventory()
                state = {
                    'inventory': inv,
                    'baseline_inventory': baseline_inv,
                    'health': getattr(world, 'health', 20),
                    'food': getattr(world, 'food', 20),
                    'dim': getattr(world, 'dim', 'overworld'),
                    'pos': list(world.snapshot_status().get('pos') or [0, 64, 0]),
                    'entities': [],
                    'flags': flags,
                }
                if evaluate_done_when(subgoal['done_when'], state):
                    status = 'done'
                    code = None
                    break
                if sub_actions > int(subgoal['budget'].get('max_actions') or 40):
                    status = 'failed'
                    code = 'max_actions'
                    break

                # 连续同失败决策：强制解卡，避免「看着不动」
                if decision_stall(recent, n=4):
                    decision = force_unstuck_decision(scene, recent)
                    outcome = {'ok': True, 'decision': decision, 'fallback': 'unstuck'}
                    print(json.dumps({
                        'unstuck': True,
                        'reason': decision.get('reason'),
                        'action': decision.get('action'),
                        'args': decision.get('args'),
                    }, ensure_ascii=False), flush=True)
                else:
                    outcome = decide_fn(subgoal, scene, recent)
                    decision = outcome['decision']
                # move_to / get_block / place / dig / look：坐标放行；邻格探路也放行
                allow = []
                dargs = decision.get('args') or {}
                dpos = dargs.get('pos')
                if decision.get('action') in {'move_to', 'get_block', 'place', 'dig'} and isinstance(dpos, list):
                    allow.append({'pos': list(dpos)})
                if decision.get('action') == 'look' and all(k in dargs for k in ('x', 'y', 'z')):
                    allow.append({'pos': [dargs['x'], dargs['y'], dargs['z']]})
                if decision.get('action') == 'look' and isinstance(dpos, list):
                    allow.append({'pos': list(dpos)})
                if decision.get('action') in {'attack', 'shoot', 'look'} and 'entity_id' in dargs:
                    allow.append({'entity_id': dargs['entity_id']})
                # 平巷/阶梯探格：脚周 6 向放进 allowlist，避免只能看见 find_blocks 的矿
                try:
                    sp = (scene.get('self') or {}).get('pos') or [0, 64, 0]
                    sx, sy, sz = int(sp[0]), int(sp[1]), int(sp[2])
                    for ox, oy, oz in (
                        (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1),
                        (1, 1, 0), (1, -1, 0), (0, 1, 1), (0, -1, 1),
                        (-1, 1, 0), (0, 1, -1), (1, 0, 1), (-1, 0, -1),
                    ):
                        allow.append({'pos': [sx + ox, sy + oy, sz + oz]})
                except (TypeError, ValueError, IndexError):
                    pass

                obs = {
                    'subgoal': subgoal,
                    'scene': scene,
                    'recent': list(recent[-64:]),
                    'observe_allowlist': allow,
                }
                err = None
                result = None
                removed = None
                scene_for_decision = scene
                pos_before = list((scene.get('self') or {}).get('pos') or [0, 64, 0])
                try:
                    # busy：先 stop 再执行（1.3.23 动作锁）
                    st_busy = getattr(world, 'busy', False)
                    if st_busy and decision['action'] not in {
                        'status', 'inventory', 'events', 'stop', 'posture', 'look', 'chat', 'wait',
                    }:
                        try:
                            world.execute('stop', {})
                        except (ApiError, RuntimeError, OSError):
                            pass
                    result = world.execute(decision['action'], decision.get('args') or {})
                    if decision['action'] == 'dig' and isinstance(result, dict):
                        removed = result.get('pos')
                    if decision['action'] == 'find_blocks':
                        scene = _merge_find_blocks(scene, world, result)
                        w.scene(scene, trigger='find_blocks')
                    elif decision['action'] == 'get_block' and isinstance(result, dict):
                        name = result.get('name')
                        pos = result.get('pos') or (decision.get('args') or {}).get('pos')
                        if name and name != 'air' and pos:
                            scene = patch_after_action(
                                scene, world,
                                extra_blocks=[{'name': name, 'pos': list(pos)}],
                            )
                        else:
                            scene = patch_after_action(scene, world)
                    elif decision['action'] == 'place' and isinstance(result, dict):
                        placed = result.get('placed') or (decision.get('args') or {}).get('item')
                        pos = result.get('pos') or (decision.get('args') or {}).get('pos')
                        extra = [{'name': placed, 'pos': list(pos)}] if placed and pos else None
                        scene = patch_after_action(scene, world, extra_blocks=extra)
                    elif decision['action'] in {'window/view', 'window/act'} and isinstance(result, dict):
                        scene = patch_after_action(scene, world)
                    elif decision['action'] in {'control', 'look', 'posture', 'stop'}:
                        scene = patch_after_action(scene, world)
                    else:
                        scene = patch_after_action(scene, world, removed_pos=removed)
                    # move_to / control 成功但几乎没动 → no_progress（避免短冲空刷）
                    if decision['action'] in {'move_to', 'control'} and err is None:
                        pos_after = list((scene.get('self') or {}).get('pos') or pos_before)
                        if isinstance(result, dict) and result.get('pos'):
                            pos_after = list(result['pos'])
                        moved = math.sqrt(sum(
                            (float(pos_after[i]) - float(pos_before[i])) ** 2 for i in range(3)
                        ))
                        if moved < 0.35:
                            err = {
                                'code': 'no_progress',
                                'message': f'{decision["action"]} no displacement',
                            }
                except (ApiError, RuntimeError, OSError) as exc:
                    code_e = getattr(exc, 'code', None)
                    if not code_e and isinstance(exc, RuntimeError):
                        code_e = str(exc).split(':', 1)[0].strip() or 'api_error'
                    code_e = code_e or 'api_error'
                    err = {'code': str(code_e), 'message': str(exc)}
                    if getattr(exc, 'details', None):
                        err['details'] = {
                            k: v for k, v in exc.details.items()
                            if k not in {'password', 'token'}
                        }
                        # dig_unconfirmed 细节留给策略（eye_dist / on_ground）
                        for k in ('eye_dist', 'on_ground', 'ping_ms', 'pos'):
                            if k in exc.details and k not in err:
                                err[k] = exc.details[k]
                    dig_pos = (decision.get('args') or {}).get('pos')
                    if decision['action'] == 'dig' and dig_pos and str(code_e) in {
                        'protected_region', 'dig_unconfirmed', 'too_far', 'block_absent', 'missing_tool',
                        'out_of_reach',
                    }:
                        # dig_unconfirmed：方块还在，不要从场景删掉
                        if str(code_e) != 'dig_unconfirmed':
                            scene = patch_after_action(scene, world, removed_pos=list(dig_pos))
                    if str(code_e) == 'busy':
                        try:
                            world.execute('stop', {})
                        except (ApiError, RuntimeError, OSError):
                            pass

                w.trace(
                    observation=obs,
                    decision=decision,
                    result=result,
                    error=err,
                    scene=scene_for_decision,
                )
                recent_row = {
                    'action': decision['action'],
                    'ok': err is None,
                    'error': None if err is None else err.get('code'),
                    'reason': decision.get('reason'),
                }
                if isinstance((decision.get('args') or {}).get('pos'), list):
                    recent_row['pos'] = list(decision['args']['pos'])
                if decision['action'] == 'get_block' and isinstance(result, dict):
                    recent_row['block_name'] = result.get('name')
                if decision['action'] == 'dig' and isinstance(result, dict):
                    recent_row['block_name'] = result.get('name') or result.get('dug')
                if decision['action'] in {'place', 'equip', 'craft'}:
                    recent_row['item'] = (decision.get('args') or {}).get('item')
                if decision['action'] in {'window/view', 'window/act'} and isinstance(result, dict):
                    recent_row['sections'] = result.get('sections') or (result.get('window') or {}).get('sections')
                    recent_row['info'] = result.get('info') or (result.get('window') or {}).get('info')
                # 1.3.10+：部分 take/craft 成功但仍带 inventory_full
                if isinstance(result, dict) and result.get('inventory_full'):
                    recent_row['inventory_full'] = True
                    if recent_row.get('error') is None:
                        recent_row['error'] = 'inventory_full'
                reason = str(decision.get('reason') or '')
                if reason.startswith('回避怪物'):
                    fled_hostile += 1
                if reason.startswith('夜间'):
                    night_ops += 1
                if err and err.get('code') == 'interrupted':
                    # 挨打打断：记 hurt，迫使 Actor 走回避枝
                    cause = None
                    if isinstance(err.get('details'), dict):
                        cause = err['details'].get('cause')
                    if cause == 'hurt' or 'hurt' in str(err.get('message') or ''):
                        recent_row['error'] = 'hurt'
                recent.append(recent_row)
                if err and err.get('code') == 'dead':
                    # 死亡掉落开：重生后必须按真实背包回退进度，不能 sticky 旧镐
                    deaths += 1
                    flags.add('died')
                    try:
                        world.wait_ready(timeout=90)
                        inv_after = world.snapshot_inventory()
                        progress = dict(progress)
                        progress['inventory_key'] = dict(inv_after)
                        progress['deps'] = _deps_from_inv(inv_after, sticky_tools=False)
                        # failures 由后面 apply_report_to_progress 写入（需 node/code/count）
                        if inv_after.get('crafting_table', 0) < 1:
                            flags.discard('table_placed')
                        if inv_after.get('furnace', 0) < 1:
                            flags.discard('furnace_placed')
                        if inv_after.get('lava_bucket', 0) < 1:
                            flags.discard('got_lava_bucket')
                        if inv_after.get('obsidian', 0) < 1:
                            flags.discard('formed_obsidian')
                        scene = full_perceive(world)
                        w.scene(scene, trigger='respawn')
                    except (ApiError, RuntimeError, OSError):
                        status = 'failed'
                        code = 'dead'
                        break
                    # report code 只能用 dead；deaths<2 时下面 continue 换子目标重开链
                    status = 'failed'
                    code = 'dead'
                    break
                if err and err.get('code') == 'not_ready':
                    if sum(1 for r in recent[-6:] if r.get('error') == 'not_ready') >= 3:
                        status = 'failed'
                        code = 'not_ready'
                        break
                    try:
                        world.wait_ready(timeout=60)
                        scene = full_perceive(world)
                        continue
                    except (ApiError, RuntimeError, OSError):
                        status = 'failed'
                        code = 'not_ready'
                        break
                if err and err.get('code') in {'not_connected', 'wrong_server'}:
                    # 切服/断线：短等恢复，避免空烧整局
                    try:
                        world.wait_ready(timeout=60)
                        scene = full_perceive(world)
                        continue
                    except (ApiError, RuntimeError, OSError):
                        status = 'failed'
                        code = err.get('code')
                        break

            inv = world.snapshot_inventory()
            flags = _update_flags(flags, world, recent, subgoal)
            detail = {
                'elapsed_s': round(time.time() - sub_t0, 3),
                'actions': sub_actions,
                'final_inventory_delta': {
                    k: inv.get(k, 0) - baseline_inv.get(k, 0)
                    for k in set(inv) | set(baseline_inv)
                    if inv.get(k, 0) != baseline_inv.get(k, 0)
                },
            }
            if status == 'running':
                state = {
                    'inventory': inv,
                    'baseline_inventory': baseline_inv,
                    'health': getattr(world, 'health', 20),
                    'food': getattr(world, 'food', 20),
                    'dim': getattr(world, 'dim', 'overworld'),
                    'pos': list(world.snapshot_status().get('pos') or [0, 64, 0]),
                    'flags': flags,
                }
                if evaluate_done_when(subgoal['done_when'], state):
                    status = 'done'
                else:
                    status = 'failed'
                    code = code or 'timeout'

            report = {
                'schema': 'subgoal_report/v1',
                'subgoal_id': subgoal['subgoal_id'],
                'rev': subgoal['rev'],
                'status': status,
                'code': code,
                'detail': detail,
                'snapshot': {
                    'health': getattr(world, 'health', 20),
                    'food': getattr(world, 'food', 20),
                    'pos': list(world.snapshot_status().get('pos') or [0, 64, 0]),
                    'dim': getattr(world, 'dim', 'overworld'),
                },
            }
            progress = apply_report_to_progress(
                progress,
                report,
                inventory_key=inv,
                deps={
                    **_deps_from_inv(inv, progress.get('deps')),
                    **({'mine_chain_done': True} if 'explored_cave' in flags else {}),
                },
                resource_hints=['oak_log', 'stone', 'coal_ore', 'iron_ore'],
                elapsed_s=round(time.time() - started, 3),
                failure_node=subgoal['subgoal_id'] if status != 'done' else None,
            )
            progress['flags'] = sorted(flags)
            w.report(report, progress)

            if status == 'done':
                continue
            # 死亡掉落：已回退 deps，未满 2 死则换下一子目标重开链
            if code == 'dead' and deaths < 2:
                report = None
                continue
            # 下矿/挖矿步数用尽但已有进展：标 underground 后换下一子目标，不整局退出
            sid = subgoal.get('subgoal_id') or ''
            if code == 'max_actions' and sid in {
                'sg_descend', 'sg_mine_iron_ore', 'sg_mine_ore', 'sg_mine_coal_fuel',
                'sg_obtain_log_repair', 'sg_craft_planks_repair', 'sg_craft_table_repair',
                'sg_recraft_stone_pickaxe', 'sg_mine_stone_repair',
            }:
                flags = _update_flags(flags, world, recent, subgoal)
                if (
                    'underground' in flags
                    or inv.get('raw_iron', 0)
                    or inv.get('cobblestone', 0) >= 8
                    or inv.get('diamond', 0)
                    or sid.startswith('sg_obtain_log')
                    or 'repair' in sid
                ):
                    report = None
                    continue
            break

        final_inv = world.snapshot_inventory()
        ok_task = ok_task or task_complete(progress, final_inv, flags, task=task)
        # 掉落开：死过且最终仍无铁镐/钻 → 不记成功
        if backend == 'api' and 'died' in flags and task == TASK_IRON:
            if final_inv.get('iron_pickaxe', 0) < 1 and final_inv.get('diamond', 0) < 1:
                ok_task = False
        st_end = world.snapshot_status()
        judgment = {
            'deaths': deaths,
            'fled_hostile': fled_hostile,
            'night_ops': night_ops,
            'died': 'died' in flags,
            'is_day': st_end.get('is_day'),
            'time_of_day': st_end.get('time_of_day'),
            'raining': st_end.get('raining'),
            'keep_inventory': live_env.get('keep_inventory'),
        }
        w.complete(
            ok=ok_task,
            task=task_name,
            steps=steps,
            elapsed_s=round(time.time() - started, 3),
            final_inventory=final_inv,
            flags=sorted(flags),
            judgment=judgment,
        )

    return {
        'path': str(out_path),
        'run_id': run_id,
        'ok': ok_task,
        'steps': steps,
        'inventory': world.snapshot_inventory(),
        'flags': sorted(flags),
        'task': task,
        'judgment': judgment if 'judgment' in locals() else {
            'deaths': deaths, 'fled_hostile': fled_hostile, 'night_ops': night_ops,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Minimal tripartite data collection')
    parser.add_argument('--episodes', type=int, default=5)
    parser.add_argument('--out-dir', default='runs/actor_min')
    parser.add_argument('--policy', choices=['rules', 'ollama'], default='rules')
    parser.add_argument('--model', default='qwen2.5:7b')
    parser.add_argument('--base-url', default='http://127.0.0.1:11434/v1')
    parser.add_argument('--backend', choices=['mock', 'api'], default='mock')
    parser.add_argument('--api-url', default='http://127.0.0.1:18900/api/v1')
    parser.add_argument('--username', default='Eyjafjalla')
    parser.add_argument(
        '--task',
        choices=[TASK_TABLE, TASK_MINE, TASK_IRON, TASK_OBSIDIAN, TASK_PORTAL, TASK_STORY],
        default=TASK_TABLE,
    )
    parser.add_argument('--max-steps', type=int, default=0)
    parser.add_argument('--seed0', type=int, default=0)
    parser.add_argument('--no-reset', action='store_true', help='真服不丢背包，便于卡点后续跑')
    opts = parser.parse_args(argv)

    if opts.max_steps <= 0:
        opts.max_steps = {
            'table': 40, 'mine': 120, 'iron': 900, 'obsidian': 900,
            'portal': 1400, 'story': 1600,
        }.get(opts.task, 80)
        if opts.backend == 'api':
            opts.max_steps = max(
                opts.max_steps,
                160 if opts.task not in {TASK_IRON, TASK_OBSIDIAN, TASK_PORTAL, TASK_STORY} else 600,
            )

    out_dir = Path(opts.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summaries = []
    # 真服铁器：失败再试 2 次（查 recent 失败码后保留背包续跑）；成功则清包并远撤
    retries = 2 if (opts.backend == 'api' and opts.task == TASK_IRON) else 0
    i = 0
    while i < opts.episodes:
        seed = opts.seed0 + i
        prefix = f'{opts.backend}_{opts.task}'
        attempt = 0
        summary = None
        while attempt <= retries:
            suffix = '' if attempt == 0 else f'_r{attempt}'
            path = out_dir / f'{prefix}_{seed:03d}{suffix}.jsonl'
            if path.exists():
                path.unlink()
            # 首局可 --no-reset 续跑；失败重试保留背包；成功后的新局清包
            if attempt > 0:
                keep_bag = True
            elif i == 0:
                keep_bag = bool(opts.no_reset)
            else:
                keep_bag = False
            summary = run_episode(
                out_path=path,
                seed=seed,
                max_steps=opts.max_steps,
                policy=opts.policy,
                model=opts.model,
                base_url=opts.base_url,
                backend=opts.backend,
                api_url=opts.api_url,
                username=opts.username,
                task=opts.task,
                reset_inventory=False if keep_bag else True,
            )
            summary['attempt'] = attempt
            print(json.dumps(summary, ensure_ascii=False), flush=True)
            if summary.get('ok'):
                break
            attempt += 1
        summaries.append(summary)
        # 成功：再清一次包并远撤，方便下一局从干净状态采数
        if summary and summary.get('ok') and opts.backend == 'api' and i + 1 < opts.episodes:
            try:
                world = _make_world(
                    'api', seed=seed + 1000, api_url=opts.api_url,
                    username=opts.username, task=opts.task, reset_inventory=True,
                )
                _bootstrap_leave_spawn(world, tries=14, safe_r=220)
                print(json.dumps({
                    'post_success': 'cleared_and_relocated',
                    'pos': (world.snapshot_status() or {}).get('pos'),
                }, ensure_ascii=False), flush=True)
            except Exception as exc:
                print(json.dumps({
                    'post_success': 'relocate_failed',
                    'error': str(exc),
                }, ensure_ascii=False), flush=True)
        i += 1

    ok_n = sum(1 for s in summaries if s and s.get('ok'))
    print(json.dumps({
        'episodes': len(summaries),
        'ok': ok_n,
        'out_dir': str(out_dir),
        'policy': opts.policy,
        'backend': opts.backend,
        'task': opts.task,
    }, ensure_ascii=False, indent=2), flush=True)
    return 0 if ok_n == len(summaries) else 1


if __name__ == '__main__':
    raise SystemExit(main())
