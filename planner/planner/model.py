"""Unified Planner predict API: rules backend or local Qwen (OpenAI-compatible).

Training lives in ``planner/train/``; this module is inference / eval only.
"""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from tripartite.subgoal import ContractError, validate_subgoal
from tripartite.train_split import PLANNER_SYSTEM

from .rule_planner import RulePlanner, plan_next_subgoal, update_progress


def _parse_json_obj(text):
    text = (text or '').strip()
    fence = '```'
    if text.startswith(fence):
        parts = text.splitlines()
        if parts and parts[0].startswith(fence):
            parts = parts[1:]
        if parts and parts[-1].strip() == fence:
            parts = parts[:-1]
        text = '\n'.join(parts)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        i = text.find('{')
        if i < 0:
            raise ContractError('model output is not JSON') from None
        doc, _ = json.JSONDecoder().raw_decode(text[i:])
        return doc


def build_messages(progress, report):
    user = {'progress': progress or {}, 'report': report}
    return [
        {'role': 'system', 'content': PLANNER_SYSTEM},
        {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
    ]


class RulesBackend:
    name = 'rules'

    def __init__(self, graph_path=None):
        self.inner = RulePlanner(graph_path)

    def predict_subgoal(self, progress, report=None):
        if report is None:
            return plan_next_subgoal(progress, None, graph=self.inner.graph)
        # Assume progress already updated; if last_report mismatches, still plan.
        return plan_next_subgoal(progress, report, graph=self.inner.graph)


class QwenBackend:
    """Call a local OpenAI-compatible server serving Qwen (vLLM / Ollama / llama.cpp)."""

    name = 'qwen'

    def __init__(
        self,
        *,
        base_url='http://127.0.0.1:8000/v1',
        model='Qwen/Qwen2.5-3B-Instruct',
        api_key='EMPTY',
        timeout=90,
        fallback_rules=True,
        graph_path=None,
    ):
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.fallback = RulesBackend(graph_path) if fallback_rules else None

    def _chat(self, messages):
        endpoint = self.base_url
        if not endpoint.endswith('/chat/completions'):
            endpoint = endpoint + '/chat/completions'
        payload = {
            'model': self.model,
            'temperature': 0,
            'max_tokens': 1024,
            'messages': messages,
        }
        req = Request(
            endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode(),
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        with urlopen(req, timeout=self.timeout) as resp:
            raw = json.loads(resp.read().decode())
        content = raw['choices'][0]['message']['content']
        if isinstance(content, list):
            content = ''.join(x.get('text', '') for x in content if isinstance(x, dict))
        return content

    def predict_subgoal(self, progress, report=None):
        if report is None:
            # Kickoff: still need a synthetic null report for the chat format.
            report = {
                'schema': 'subgoal_report/v1',
                'subgoal_id': 'sg_kickoff',
                'rev': 0,
                'status': 'cancelled',
                'code': 'cancelled',
                'detail': {'note': 'episode start'},
            }
        messages = build_messages(progress, report)
        try:
            text = self._chat(messages)
            doc = _parse_json_obj(text)
            validate_subgoal(doc)
            return doc
        except (ContractError, ValueError, KeyError, IndexError, TypeError,
                HTTPError, URLError, OSError, json.JSONDecodeError):
            if self.fallback is None:
                raise
            return self.fallback.predict_subgoal(progress, report)


def make_backend(kind='rules', **kwargs):
    kind = (kind or 'rules').lower()
    if kind in {'rules', 'rule', 'v0'}:
        return RulesBackend(kwargs.get('graph_path'))
    if kind in {'qwen', 'llm', 'model'}:
        allowed = ('base_url', 'model', 'api_key', 'timeout', 'fallback_rules', 'graph_path')
        return QwenBackend(**{k: kwargs[k] for k in allowed if k in kwargs})
    raise ValueError(f'unknown planner backend: {kind!r}')


# Re-export helpers used by harness / train
__all__ = [
    'RulesBackend', 'QwenBackend', 'make_backend',
    'build_messages', 'plan_next_subgoal', 'update_progress',
]
