"""JSONL trajectory log format for tripartite harness runs."""
from __future__ import annotations

import json
from pathlib import Path

from .actor import validate_actor_action
from .progress import validate_progress
from .report import validate_report
from .scene import validate_scene
from .subgoal import ContractError, validate_subgoal

EVENT_TYPES = frozenset({'meta', 'subgoal', 'scene', 'trace', 'report', 'complete'})
SENSITIVE = ('password', 'token', 'secret', 'apikey', 'api_key', 'authorization', 'cookie')


def scrub_sensitive(x):
    if isinstance(x, dict):
        return {
            k: scrub_sensitive(v) for k, v in x.items()
            if not any(s in str(k).lower() for s in SENSITIVE)
        }
    if isinstance(x, list):
        return [scrub_sensitive(v) for v in x]
    if isinstance(x, str):
        return x[:8000]
    return x


class TrajectoryWriter:
    def __init__(self, path, *, validate=True):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.validate = validate
        self._fh = self.path.open('a', encoding='utf-8')

    def close(self):
        self._fh.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _write(self, event):
        if event.get('type') not in EVENT_TYPES:
            raise ContractError(f'invalid event type: {event.get("type")!r}')
        self._fh.write(json.dumps(scrub_sensitive(event), ensure_ascii=False) + '\n')
        self._fh.flush()

    def meta(self, **fields):
        self._write({'type': 'meta', **fields})

    def subgoal(self, subgoal):
        if self.validate:
            validate_subgoal(subgoal)
        self._write({'type': 'subgoal', 'subgoal': subgoal})

    def scene(self, scene, *, trigger='action_result'):
        if self.validate:
            validate_scene(scene)
        self._write({'type': 'scene', 'scene': scene, 'trigger': trigger})

    def trace(self, *, observation, decision, result=None, error=None, scene=None):
        if self.validate:
            validate_actor_action(
                decision,
                scene,
                observe_allowlist=(observation or {}).get('observe_allowlist'),
                require_scene_for_grounded=scene is not None,
            )
        self._write({
            'type': 'trace',
            'observation': scrub_sensitive(observation or {}),
            'decision': decision,
            'result': result,
            'error': error,
        })

    def report(self, report, progress=None):
        if self.validate:
            validate_report(report)
            if progress is not None:
                validate_progress(progress)
        ev = {'type': 'report', 'report': report}
        if progress is not None:
            ev['progress'] = progress
        self._write(ev)

    def complete(self, **fields):
        self._write({'type': 'complete', **fields})


def load_episode(path):
    """Load JSONL events; return list of dicts."""
    rows = []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        rows.append(json.loads(line))
    return rows
