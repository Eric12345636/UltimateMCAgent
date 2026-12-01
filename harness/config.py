"""Load competition / local harness JSON config."""
from __future__ import annotations

import json
import os
from pathlib import Path


ROUND_S = 8 * 60 * 60


def _parse_start(value):
    if value is None or value == '':
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # ms if too large for seconds
        n = int(value)
        return n if n > 10_000_000_000 else n * 1000
    text = str(value).strip()
    if text.isdigit():
        return _parse_start(int(text))
    # ISO 8601
    from datetime import datetime
    try:
        dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError as exc:
        raise ValueError(f'invalid start time: {value!r}') from exc
    return int(dt.timestamp() * 1000)


def load_config(path):
    path = Path(path)
    raw = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(raw, dict):
        raise ValueError('config must be a JSON object')

    base_dir = path.resolve().parent
    api = (
        raw.get('api')
        or os.environ.get('MC_AGENT_API')
        or 'http://127.0.0.1:18900/api/v1'
    )
    api = str(api).rstrip('/')

    duration = raw.get('durationSeconds')
    if duration is None:
        duration_s = ROUND_S
    else:
        duration_s = int(duration)
        if duration_s < 1 or duration_s > ROUND_S:
            raise ValueError('durationSeconds must be 1..28800')

    model = dict(raw.get('model') or {})
    policy = str(model.get('policy') or 'rules')
    if policy not in {'rules', 'model', 'rule'}:
        raise ValueError('model.policy must be rules|model')
    if policy == 'rule':
        policy = 'rules'

    rules = raw.get('rules')
    rules_path = None
    if rules:
        rules_path = Path(rules)
        if not rules_path.is_absolute():
            rules_path = (base_dir / rules_path).resolve()

    username = (
        raw.get('username')
        or os.environ.get('MC_AGENT_USER')
        or ''
    )
    password = (
        raw.get('password')
        or os.environ.get('MC_AGENT_PASSWORD')
        or ''
    )
    token = raw.get('token') or os.environ.get('MC_AGENT_TOKEN') or ''

    return {
        'path': str(path.resolve()),
        'base_dir': str(base_dir),
        'api': api,
        'start_ms': _parse_start(raw.get('start')),
        'duration_s': duration_s,
        'username': username,
        'password': password,
        'token': token,
        'rules_path': str(rules_path) if rules_path else None,
        'confirmed_advancements': list(raw.get('confirmedAdvancements') or []),
        'large_island': bool(raw.get('largeIsland')),
        'policy': policy,
        'actor_base_url': str(
            model.get('baseUrl')
            or os.environ.get('ACTOR_BASE_URL')
            or 'http://127.0.0.1:8000/v1'
        ).rstrip('/'),
        'actor_model': str(model.get('model') or os.environ.get('ACTOR_MODEL') or 'mc-14b'),
        'actor_api_key': str(
            model.get('apiKey')
            or os.environ.get('LLM_API_KEY')
            or 'EMPTY'
        ),
        'trace': model.get('trace') or '',
        'graph': raw.get('graph'),
        'max_steps': int(raw.get('maxSteps') or 0) or None,
        'out_dir': str(raw.get('outDir') or 'runs/harness'),
        'ready_timeout_s': float(raw.get('readyTimeoutS') or 180),
        'backend': str(raw.get('backend') or 'api'),  # api | mock
        'raw': raw,
    }
