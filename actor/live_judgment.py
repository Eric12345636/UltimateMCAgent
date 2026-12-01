# -*- coding: utf-8 -*-
"""真服采数局判定（死亡掉落开、昼夜/天气推进、敌对生物）。

进 clean 的条件（iron）：
  - complete.ok == True
  - 最终背包达到铁器线（铁镐或钻石），与 task_complete 一致
  - deaths < 2（局内可死 1 次并重开链；2 次判负）
  - 若 flags 含 died，最终仍须持有铁镐或钻石（空包暴毙不算成功）

观察指标（不单独否决，写入 complete.judgment）：
  - fled_hostile / night_ops：生存反应是否触发
  - is_day / raining：收束时环境
"""
from __future__ import annotations

from pathlib import Path
import json


def load_complete(path: Path):
    complete = None
    meta = None
    n_flee = n_night = n_trace = 0
    for line in Path(path).read_text(encoding='utf-8', errors='ignore').splitlines():
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if obj.get('type') == 'meta':
            meta = obj
        if obj.get('type') == 'trace':
            n_trace += 1
            reason = str((obj.get('decision') or {}).get('reason') or '')
            if reason.startswith('回避怪物'):
                n_flee += 1
            if reason.startswith('夜间'):
                n_night += 1
        if obj.get('type') == 'complete' or (
            isinstance(obj.get('ok'), bool) and 'final_inventory' in obj
        ):
            complete = obj
    return complete, meta, {'flee': n_flee, 'night': n_night, 'traces': n_trace}


def judge_iron_episode(path: Path) -> dict:
    complete, meta, counts = load_complete(path)
    if not complete:
        return {
            'path': str(path),
            'verdict': 'reject',
            'reason': 'incomplete',
            'ok': False,
        }
    inv = complete.get('final_inventory') or complete.get('inventory') or {}
    flags = set(complete.get('flags') or [])
    judgment = dict(complete.get('judgment') or {})
    deaths = int(judgment.get('deaths') or (1 if 'died' in flags else 0))
    ok_flag = bool(complete.get('ok'))
    has_goal = inv.get('iron_pickaxe', 0) >= 1 or inv.get('diamond', 0) >= 1

    reason = None
    verdict = 'accept'
    if not ok_flag:
        verdict = 'reject'
        reason = 'complete.ok=false'
    elif not has_goal:
        verdict = 'reject'
        reason = 'no_iron_pickaxe_or_diamond'
    elif deaths >= 2:
        verdict = 'reject'
        reason = f'deaths={deaths}'
    elif 'died' in flags and not has_goal:
        verdict = 'reject'
        reason = 'died_without_goal_items'

    env = (meta or {}).get('env') or {}
    return {
        'path': str(path),
        'verdict': verdict,
        'reason': reason,
        'ok': verdict == 'accept',
        'deaths': deaths,
        'fled_hostile': judgment.get('fled_hostile', counts['flee']),
        'night_ops': judgment.get('night_ops', counts['night']),
        'traces': counts['traces'],
        'flags': sorted(flags),
        'iron_pickaxe': inv.get('iron_pickaxe', 0),
        'diamond': inv.get('diamond', 0),
        'env': env,
    }
