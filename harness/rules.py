"""Parse RULES.md scoring table (aligned with mc-agent-api competition/rules.js)."""
from __future__ import annotations

import re
from pathlib import Path

POINTS = (0, 5, 15, 30, 60, 100)
ROW = re.compile(
    r'^\|\s*`(minecraft:[a-z_]+/[a-z0-9_]+)`\s*\|[^|]+\|\s*([1-5])\s*\|\s*(\d+|—)\s*\|([^|]+)\|'
)


def scoring_table(markdown, confirmed=None, *, large_island=False):
    confirmed = set(confirmed or [])
    selected = set(confirmed)
    allowed = {}
    rows = set()
    for line in markdown.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        adv_id, difficulty, points, note = m.group(1), m.group(2), m.group(3), m.group(4)
        if adv_id in rows:
            raise ValueError(f'duplicate advancement {adv_id}')
        rows.add(adv_id)
        if points == '—':
            continue
        if int(points) != POINTS[int(difficulty)]:
            raise ValueError(f'points mismatch for {adv_id}')
        note = note.strip()
        if note == '计分' or adv_id in selected or (large_island and '岛上有' in note):
            allowed[adv_id] = int(points)
            selected.discard(adv_id)
    if not allowed:
        raise ValueError('no scoring advancements found in rules')
    if selected:
        raise ValueError(f'unknown confirmed advancements: {", ".join(sorted(selected))}')
    return allowed


def load_scoring_table(path, confirmed=None, *, large_island=False):
    text = Path(path).read_text(encoding='utf-8')
    return scoring_table(text, confirmed, large_island=large_island)


def completed_advancements(advancements, table, start_ms, end_ms):
    completed = set()
    scored = {}
    for a in advancements or []:
        if not isinstance(a, dict) or a.get('status') != 'completed':
            continue
        adv_id = a.get('id')
        if not adv_id:
            continue
        completed.add(adv_id)
        t = a.get('completed_at')
        if t is None or adv_id not in table:
            continue
        try:
            time_ms = int(t)
        except (TypeError, ValueError):
            continue
        if start_ms <= time_ms < end_ms:
            prev = scored.get(adv_id)
            if prev is None or time_ms < prev:
                scored[adv_id] = time_ms
    points = sum(table[i] for i in scored)
    return {'completed': completed, 'scored': scored, 'points': points}
