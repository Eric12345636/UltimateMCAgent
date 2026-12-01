"""Split tripartite trajectory JSONL into Planner / Perceiver / Actor SFT sets."""
from __future__ import annotations

import argparse
import glob
import json
import random
from pathlib import Path

from .actor import (
    _entity_in_candidates,
    _pos_in_candidates,
    validate_actor_action,
)
from .scene import empty_scene
from .subgoal import ContractError, _pos3
from .trajectory import load_episode, scrub_sensitive

PLANNER_SYSTEM = (
    '你是 Minecraft Agent 的 Planner。输入为 progress 与上一条 subgoal_report，'
    '只输出一条合法 subgoal/v1 JSON。复杂目标必须拆成可检验小终点。'
)
PERCEIVER_SYSTEM = (
    '你是 Minecraft Agent 的 Perceiver。输入为原始观测块与触发器，'
    '输出 scene/v1 中的 pois（及可选 candidates）结构化结果。'
)
ACTOR_SYSTEM = (
    '你是 Minecraft Agent 的 Actor。输入为 subgoal、scene 与 recent，'
    '每次只输出一个 JSON：{"reason","action","args"}，坐标必须来自 scene.candidates。'
)


def _episode_complete(events):
    return any(e.get('type') == 'complete' for e in events)


def _episode_success(events):
    """只要成功通关的局；complete.ok=false 的失败局不进训练集。"""
    for e in events:
        if e.get('type') == 'complete':
            return e.get('ok') is True
    return False


# Actor 废步：成功局里也常见，学了会复现空转
_ACTOR_WASTE_REASON_PREFIXES = (
    '溺水回避',
    '出水停跳',
    '鱼骨卡住待命',
    '竖井上跳搭',
    '跳搭前',
    '踩水上浮',
)
_ACTOR_WASTE_ACTIONS = frozenset({'status', 'chat', 'disconnect', 'stop', 'connect'})


def _actor_step_keep(decision):
    if not isinstance(decision, dict) or not decision.get('action'):
        return False
    action = decision.get('action')
    if action in _ACTOR_WASTE_ACTIONS:
        return False
    reason = str(decision.get('reason') or '')
    if any(reason.startswith(p) for p in _ACTOR_WASTE_REASON_PREFIXES):
        return False
    return True


def _copy_scene_for_ground(scene):
    """Copy scene with independent candidates; fill missing scene/v1 fields."""
    base = empty_scene()
    if not isinstance(scene, dict):
        return base
    out = dict(base)
    for k, v in scene.items():
        if k == 'candidates':
            continue
        out[k] = v
    # 残缺 freshness/self/threat 时保留 base 默认，避免 validate_scene 炸
    if not isinstance(out.get('freshness'), dict) or 'stale' not in (out.get('freshness') or {}):
        out['freshness'] = dict(base['freshness'])
    if not isinstance(out.get('self'), dict):
        out['self'] = dict(base['self'])
    if not isinstance(out.get('threat'), dict) or out['threat'].get('level') not in {
        'safe', 'warn', 'danger',
    }:
        out['threat'] = dict(base['threat'])
    if not isinstance(out.get('inventory'), dict):
        out['inventory'] = {}
    if not isinstance(out.get('pois'), list):
        out['pois'] = []
    if not isinstance(out.get('memory'), dict):
        out['memory'] = dict(base['memory'])
    if out.get('schema') != 'scene/v1':
        out['schema'] = 'scene/v1'
    if not isinstance(out.get('rev'), int) or isinstance(out.get('rev'), bool):
        out['rev'] = 0
    if not out.get('updated_at'):
        out['updated_at'] = base['updated_at']
    raw = scene.get('candidates') if isinstance(scene.get('candidates'), dict) else {}
    out['candidates'] = {
        'blocks': [dict(b) for b in (raw.get('blocks') or []) if isinstance(b, dict)],
        'entities': [dict(e) for e in (raw.get('entities') or []) if isinstance(e, dict)],
        'recipes': list(raw.get('recipes') or []),
    }
    return out


def _inject_block_pos(scene, pos, *, name='waypoint'):
    blocks = scene['candidates']['blocks']
    if _pos_in_candidates(pos, blocks):
        return False
    blocks.append({
        'id': f'b_wp_{len(blocks)}',
        'name': name,
        'pos': [float(pos[0]), float(pos[1]), float(pos[2])],
        'dist': 0.0,
        'source': 'observe_allowlist',
    })
    return True


def ground_scene_for_actor(scene, decision, observe_allowlist=None):
    """
    把 harness 的 observe_allowlist / decision 坐标并进 scene.candidates。

    采数时 move_to 等字面落点只写在 allowlist 里；SFT 的 Actor 输入只有
    subgoal+scene+recent，必须把坐标显式进 candidates，否则模型学到的是
    「输出 scene 里没有的 pos」。
    """
    out = _copy_scene_for_ground(scene)
    args = (decision or {}).get('args') or {}
    for a in observe_allowlist or []:
        if not isinstance(a, dict):
            continue
        if _pos3(a.get('pos')):
            _inject_block_pos(out, a['pos'])
        eid = a.get('entity_id')
        if isinstance(eid, int) and not _entity_in_candidates(eid, out['candidates']['entities']):
            ents = out['candidates']['entities']
            ents.append({
                'id': f'e_wp_{len(ents)}',
                'entity_id': eid,
                'name': 'allowlist',
                'dist': 0.0,
                'source': 'observe_allowlist',
            })
    # 兜底：成功步的 decision 坐标也应可见（旧轨迹缺 allowlist 时）
    if _pos3(args.get('pos')):
        _inject_block_pos(out, args['pos'])
    eid = args.get('entity_id')
    if isinstance(eid, int) and not _entity_in_candidates(eid, out['candidates']['entities']):
        ents = out['candidates']['entities']
        ents.append({
            'id': f'e_wp_{len(ents)}',
            'entity_id': eid,
            'name': 'allowlist',
            'dist': 0.0,
            'source': 'observe_allowlist',
        })
    return out


def extract_planner_examples(events):
    """(progress_before-ish, report) -> next subgoal. Uses report then following subgoal."""
    examples = []
    last_progress = None
    pending_report = None
    for ev in events:
        t = ev.get('type')
        if t == 'report':
            pending_report = ev.get('report')
            if ev.get('progress') is not None:
                last_progress = ev['progress']
        elif t == 'subgoal' and pending_report is not None:
            user = {
                'progress': scrub_sensitive(last_progress or {}),
                'report': scrub_sensitive(pending_report),
            }
            examples.append({
                'messages': [
                    {'role': 'system', 'content': PLANNER_SYSTEM},
                    {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
                    {'role': 'assistant', 'content': json.dumps(
                        scrub_sensitive(ev['subgoal']), ensure_ascii=False, separators=(',', ':'))},
                ],
                'split_role': 'planner',
            })
            pending_report = None
    return examples


def extract_perceiver_examples(events):
    """scene events with trigger != action_result (full/dirty) as targets."""
    examples = []
    raw_bundle = None
    for ev in events:
        t = ev.get('type')
        if t == 'trace':
            obs = ev.get('observation') or {}
            if 'raw_obs' in obs:
                raw_bundle = obs['raw_obs']
            elif 'status' in obs or 'known_blocks' in obs:
                raw_bundle = {
                    k: obs[k] for k in ('status', 'inventory', 'known_blocks', 'entities')
                    if k in obs
                }
        elif t == 'scene':
            trigger = ev.get('trigger') or 'action_result'
            if trigger == 'action_result':
                continue
            scene = ev.get('scene') or {}
            target = {
                'pois': scene.get('pois', []),
                'candidates': scene.get('candidates', {}),
            }
            user = {
                'trigger': trigger,
                'raw_obs': scrub_sensitive(raw_bundle or {}),
            }
            examples.append({
                'messages': [
                    {'role': 'system', 'content': PERCEIVER_SYSTEM},
                    {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
                    {'role': 'assistant', 'content': json.dumps(
                        scrub_sensitive(target), ensure_ascii=False, separators=(',', ':'))},
                ],
                'split_role': 'perceiver',
            })
    return examples


def extract_actor_examples(events, stats_out=None):
    examples = []
    current_subgoal = None
    current_scene = None
    recent = []
    last_sig = None
    ungrounded = 0
    grounded_injected = 0
    for ev in events:
        t = ev.get('type')
        if t == 'subgoal':
            current_subgoal = ev.get('subgoal')
            recent = []
            last_sig = None
        elif t == 'scene':
            current_scene = ev.get('scene')
        elif t == 'trace':
            if ev.get('error') is not None:
                continue
            decision = ev.get('decision')
            if not _actor_step_keep(decision):
                continue
            sig = (
                decision.get('action'),
                json.dumps(decision.get('args') or {}, ensure_ascii=False, sort_keys=True),
                str(decision.get('reason') or '')[:80],
            )
            if sig == last_sig:
                continue  # 连续同决策只留 1 条，去掉刷屏
            last_sig = sig
            obs = scrub_sensitive(ev.get('observation') or {})
            # 优先用本步 observation.scene（与 allowlist 同一快照）
            scene_raw = obs.get('scene') or current_scene or {}
            allow = obs.get('observe_allowlist') or []
            scene_user = ground_scene_for_actor(scene_raw, decision, allow)
            try:
                validate_actor_action(decision, scene_user)
            except ContractError:
                ungrounded += 1
                continue
            # 统计：是否往 candidates 塞了 waypoint
            args = decision.get('args') or {}
            if _pos3(args.get('pos')):
                raw_blocks = ((scene_raw.get('candidates') or {}).get('blocks')
                              if isinstance(scene_raw, dict) else None)
                if not _pos_in_candidates(args['pos'], raw_blocks or []):
                    grounded_injected += 1
            user = {
                'subgoal': scrub_sensitive(current_subgoal or obs.get('subgoal') or {}),
                'scene': scrub_sensitive(scene_user),
                'recent': list(recent[-8:]),
            }
            examples.append({
                'messages': [
                    {'role': 'system', 'content': ACTOR_SYSTEM},
                    {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
                    {'role': 'assistant', 'content': json.dumps(
                        {
                            'reason': str(decision.get('reason', ''))[:400],
                            'action': decision['action'],
                            'args': scrub_sensitive(decision.get('args') or {}),
                        },
                        ensure_ascii=False, separators=(',', ':'),
                    )},
                ],
                'split_role': 'actor',
            })
            recent.append({
                'action': decision['action'],
                'ok': ev.get('error') is None,
                'error': None,
            })
    if stats_out is not None:
        stats_out['ungrounded'] = stats_out.get('ungrounded', 0) + ungrounded
        stats_out['grounded_injected'] = stats_out.get('grounded_injected', 0) + grounded_injected
    return examples


def extract_all(events, stats_out=None):
    return {
        'planner': extract_planner_examples(events),
        'perceiver': extract_perceiver_examples(events),
        'actor': extract_actor_examples(events, stats_out=stats_out),
    }


def build(
    paths, outdir, *, seed=42, val_fraction=0.2,
    completed_only=True, success_only=True, roles=None,
):
    roles = set(roles or ('planner', 'perceiver', 'actor'))
    paths = list(dict.fromkeys(str(Path(p)) for p in paths))
    episodes = []
    skipped = {
        'incomplete': 0, 'failed': 0, 'empty_actor': 0,
        'ungrounded': 0, 'grounded_injected': 0,
    }
    for path in paths:
        events = load_episode(path)
        if completed_only and not _episode_complete(events):
            skipped['incomplete'] += 1
            continue
        if success_only and not _episode_success(events):
            skipped['failed'] += 1
            continue
        step_stats = {}
        bags = extract_all(events, stats_out=step_stats)
        skipped['ungrounded'] += step_stats.get('ungrounded', 0)
        skipped['grounded_injected'] += step_stats.get('grounded_injected', 0)
        if 'actor' in roles and not bags.get('actor'):
            skipped['empty_actor'] += 1
            continue
        episodes.append({'path': path, 'bags': bags})
    if not episodes:
        raise ValueError('no eligible episodes')

    random.Random(seed).shuffle(episodes)
    valid_n = max(1, round(len(episodes) * val_fraction)) if len(episodes) >= 2 else 0
    valid_eps = episodes[:valid_n]
    train_eps = episodes[valid_n:]

    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    stats = {
        'seed': seed,
        'completed_only': completed_only,
        'success_only': success_only,
        'roles': sorted(roles),
        'sources': [ep['path'] for ep in episodes],
        'skipped': skipped,
    }

    for role in sorted(roles):
        role_dir = out / role
        role_dir.mkdir(parents=True, exist_ok=True)
        role_stats = {}
        for split, groups in (('train', train_eps), ('valid', valid_eps)):
            rows = [row for ep in groups for row in ep['bags'].get(role, [])]
            dest = role_dir / f'{split}.jsonl'
            with dest.open('w', encoding='utf-8') as f:
                for row in rows:
                    f.write(json.dumps(row, ensure_ascii=False) + '\n')
            role_stats[split] = {'episodes': len(groups), 'examples': len(rows)}
        stats[role] = role_stats

    (out / 'dataset_manifest.json').write_text(
        json.dumps(stats, indent=2, ensure_ascii=False), encoding='utf-8')
    return stats


def main(argv=None):
    parser = argparse.ArgumentParser(description='Split tripartite trajectories into role datasets')
    parser.add_argument('--traces', required=True, nargs='+', help='JSONL paths or globs')
    parser.add_argument('--out', default='tripartite/sft_data')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--valid-fraction', type=float, default=0.2)
    parser.add_argument('--include-incomplete', action='store_true')
    parser.add_argument(
        '--include-failed', action='store_true',
        help='保留 complete.ok=false 的失败局（默认丢掉）',
    )
    parser.add_argument(
        '--roles', nargs='+', choices=['planner', 'perceiver', 'actor'],
        default=['planner', 'perceiver', 'actor'],
    )
    opts = parser.parse_args(argv)
    if not 0 <= opts.valid_fraction <= 0.5:
        parser.error('--valid-fraction must be in [0,0.5]')
    paths = [f for pat in opts.traces for f in sorted(glob.glob(pat))]
    if not paths:
        # allow literal paths that are not globs
        paths = [p for pat in opts.traces for p in [pat] if Path(p).is_file()]
    stats = build(
        paths, opts.out,
        seed=opts.seed,
        val_fraction=opts.valid_fraction,
        completed_only=not opts.include_incomplete,
        success_only=not opts.include_failed,
        roles=opts.roles,
    )
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
