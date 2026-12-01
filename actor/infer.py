"""Actor 推理壳：本地 Ollama Qwen2.5-7B → 方案 A JSON + 契约校验。

默认对接本机 Ollama OpenAI 兼容口：
  http://127.0.0.1:11434/v1  model=qwen2.5:7b
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

# 仓库根在 path 上，便于 import tripartite
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from tripartite.actor import ADMIN_BLOCKED, validate_actor_action
from tripartite.subgoal import ContractError
from tripartite.train_split import ACTOR_SYSTEM

DEFAULT_BASE_URL = 'http://127.0.0.1:11434/v1'
DEFAULT_MODEL = 'qwen2.5:7b'
FALLBACK_OBSERVE = {
    'reason': '契约校验失败，先观察再行动',
    'action': 'status',
    'args': {},
}


def build_messages(subgoal, scene, recent=None, *, system=ACTOR_SYSTEM):
    user = {
        'subgoal': subgoal or {},
        'scene': scene or {},
        'recent': list(recent or [])[-8:],
    }
    return [
        {'role': 'system', 'content': system},
        {'role': 'user', 'content': json.dumps(user, ensure_ascii=False, separators=(',', ':'))},
    ]


def parse_decision(text):
    text = (text or '').strip()
    fence = '```'
    if text.startswith(fence):
        parts = text.splitlines()
        if parts and parts[0].startswith(fence):
            parts = parts[1:]
        if parts and parts[-1].strip() == fence:
            parts = parts[:-1]
        text = '\n'.join(parts).strip()
    try:
        doc = json.loads(text)
    except json.JSONDecodeError:
        i = text.find('{')
        if i < 0:
            raise ValueError('model output is not JSON object')
        doc, _ = json.JSONDecoder().raw_decode(text[i:])
    if not isinstance(doc, dict):
        raise ValueError('model output must be a JSON object')
    return doc


def chat(base_url, api_key, model, messages, *, temperature=0.2, max_tokens=512, timeout=120):
    endpoint = base_url.rstrip('/')
    if not endpoint.endswith('/chat/completions'):
        endpoint = endpoint + '/chat/completions'
    payload = {
        'model': model,
        'temperature': temperature,
        'max_tokens': max_tokens,
        'messages': messages,
        # 尽量压成单对象 JSON（Ollama / 兼容服务会忽略未知字段）
        'response_format': {'type': 'json_object'},
    }
    req = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={
            'Authorization': f'Bearer {api_key or "EMPTY"}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    with urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode())
    content = raw['choices'][0]['message']['content']
    if isinstance(content, list):
        content = ''.join(x.get('text', '') for x in content if isinstance(x, dict))
    return content


def _repair_user(err):
    return {
        'role': 'user',
        'content': (
            '上一步输出未通过契约：' + str(err) + '。'
            '请只输出一个 JSON：{"reason":str,"action":str,"args":object}。'
            '若需要坐标，pos/entity_id 必须来自 scene.candidates；'
            '禁止 connect/disconnect/chat/stop。'
        ),
    }


def decide(
    subgoal,
    scene,
    recent=None,
    *,
    base_url=DEFAULT_BASE_URL,
    api_key='EMPTY',
    model=DEFAULT_MODEL,
    max_retries=2,
    fallback_on_fail=True,
    temperature=0.2,
):
    """调本地模型一步决策；校验失败可重试，仍失败则降级 status。"""
    messages = build_messages(subgoal, scene, recent)
    attempts = []
    last_err = None

    for attempt in range(max_retries + 1):
        raw = None
        try:
            raw = chat(base_url, api_key, model, messages, temperature=temperature)
            decision = parse_decision(raw)
            if decision.get('action') in ADMIN_BLOCKED:
                raise ContractError(f'administrative action not delegated to Actor: {decision.get("action")}')
            ok = validate_actor_action(decision, scene)
            attempts.append({'attempt': attempt, 'raw': raw, 'decision': ok, 'ok': True})
            return {
                'ok': True,
                'decision': ok,
                'attempts': attempts,
                'fallback': False,
            }
        except (ContractError, ValueError, KeyError, TypeError, HTTPError, URLError, OSError, json.JSONDecodeError) as exc:
            last_err = exc
            attempts.append({
                'attempt': attempt,
                'raw': raw,
                'error': str(exc),
                'ok': False,
            })
            if attempt < max_retries:
                messages = list(messages) + [
                    {'role': 'assistant', 'content': raw or ''},
                    _repair_user(exc),
                ]

    if fallback_on_fail:
        ok = validate_actor_action(FALLBACK_OBSERVE, scene)
        return {
            'ok': False,
            'decision': ok,
            'attempts': attempts,
            'fallback': True,
            'error': str(last_err),
        }
    raise ContractError(f'actor decide failed: {last_err}')


def _load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def run_fixtures(opts):
    root = _ROOT / 'tripartite' / 'examples' / 'fixtures'
    subgoal = _load_json(root / 'subgoal.obtain_table.json')
    scene = _load_json(root / 'scene.oak_tree.json')
    result = decide(
        subgoal, scene, [],
        base_url=opts.base_url,
        api_key=opts.api_key,
        model=opts.model,
        max_retries=opts.retries,
        fallback_on_fail=not opts.no_fallback,
        temperature=opts.temperature,
    )
    print(json.dumps({
        'fixture': 'obtain_table + oak_tree',
        'model': opts.model,
        'base_url': opts.base_url,
        'ok': result['ok'],
        'fallback': result.get('fallback', False),
        'decision': result['decision'],
        'attempts': len(result['attempts']),
        'error': result.get('error'),
    }, ensure_ascii=False, indent=2))
    return 0 if result['ok'] or result.get('fallback') else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local Actor inference shell (Ollama Qwen 7B)')
    parser.add_argument('--base-url', default=DEFAULT_BASE_URL)
    parser.add_argument('--api-key', default='EMPTY')
    parser.add_argument('--model', default=DEFAULT_MODEL,
                        help='Ollama 模型名，例如 qwen2.5:7b 或 qwen2.5-mc:7b')
    parser.add_argument('--retries', type=int, default=2)
    parser.add_argument('--temperature', type=float, default=0.2)
    parser.add_argument('--no-fallback', action='store_true')
    parser.add_argument('--fixtures', action='store_true',
                        help='用黄金 fixtures 跑一步验收')
    parser.add_argument('--subgoal', help='subgoal JSON 路径')
    parser.add_argument('--scene', help='scene JSON 路径')
    parser.add_argument('--recent', default=None, help='recent JSON 数组路径，可选')
    opts = parser.parse_args(argv)

    if opts.fixtures:
        return run_fixtures(opts)
    if not opts.subgoal or not opts.scene:
        parser.error('需要 --fixtures，或同时提供 --subgoal 与 --scene')

    subgoal = _load_json(opts.subgoal)
    scene = _load_json(opts.scene)
    recent = _load_json(opts.recent) if opts.recent else []
    result = decide(
        subgoal, scene, recent,
        base_url=opts.base_url,
        api_key=opts.api_key,
        model=opts.model,
        max_retries=opts.retries,
        fallback_on_fail=not opts.no_fallback,
        temperature=opts.temperature,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['ok'] or result.get('fallback') else 1


if __name__ == '__main__':
    raise SystemExit(main())
