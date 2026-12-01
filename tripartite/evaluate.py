"""Offline eval entry points for the three roles (format + field match)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .actor import validate_actor_action
from .subgoal import ContractError, validate_subgoal


def _chat(base_url, api_key, model, messages, *, timeout=90):
    endpoint = base_url.rstrip('/')
    if not endpoint.endswith('/chat/completions'):
        endpoint = endpoint + '/chat/completions'
    payload = {
        'model': model,
        'temperature': 0,
        'max_tokens': 1024,
        'messages': messages,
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


def _parse_json_obj(text):
    text = text.strip()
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
            raise
        doc, _ = json.JSONDecoder().raw_decode(text[i:])
        return doc


def _load_jsonl(path):
    rows = []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def eval_actor_offline(rows, predict_fn):
    """predict_fn(messages) -> text. Returns metrics dict."""
    n = len(rows)
    ok_json = ok_action = ok_args = ok_contract = 0
    preds = []
    for row in rows:
        gold = json.loads(row['messages'][-1]['content'])
        try:
            text = predict_fn(row['messages'][:-1])
            pred = _parse_json_obj(text)
            ok_json += 1
            validate_actor_action(pred, scene=None, require_scene_for_grounded=False)
            ok_contract += 1
            if pred.get('action') == gold.get('action'):
                ok_action += 1
                if pred.get('args') == gold.get('args'):
                    ok_args += 1
        except (ContractError, ValueError, KeyError, IndexError, TypeError, HTTPError, URLError, OSError) as exc:
            pred = {'error': str(exc)}
        preds.append({'gold': gold, 'pred': pred})
    return {
        'role': 'actor',
        'n': n,
        'json_valid_rate': ok_json / n if n else 0,
        'contract_valid_rate': ok_contract / n if n else 0,
        'action_name_accuracy': ok_action / n if n else 0,
        'exact_args_accuracy': ok_args / n if n else 0,
        'predictions': preds,
    }


def eval_planner_offline(rows, predict_fn):
    n = len(rows)
    ok_json = ok_contract = 0
    preds = []
    for row in rows:
        gold = json.loads(row['messages'][-1]['content'])
        try:
            text = predict_fn(row['messages'][:-1])
            pred = _parse_json_obj(text)
            ok_json += 1
            validate_subgoal(pred)
            ok_contract += 1
        except (ContractError, ValueError, KeyError, IndexError, TypeError, HTTPError, URLError, OSError) as exc:
            pred = {'error': str(exc)}
        preds.append({'gold': gold, 'pred': pred})
    return {
        'role': 'planner',
        'n': n,
        'json_valid_rate': ok_json / n if n else 0,
        'contract_valid_rate': ok_contract / n if n else 0,
        'predictions': preds,
    }


def eval_perceiver_offline(rows, predict_fn):
    n = len(rows)
    ok_json = ok_pois = 0
    preds = []
    for row in rows:
        gold = json.loads(row['messages'][-1]['content'])
        try:
            text = predict_fn(row['messages'][:-1])
            pred = _parse_json_obj(text)
            ok_json += 1
            if isinstance(pred.get('pois'), list):
                ok_pois += 1
        except (ValueError, KeyError, IndexError, TypeError, HTTPError, URLError, OSError) as exc:
            pred = {'error': str(exc)}
        preds.append({'gold': gold, 'pred': pred})
    return {
        'role': 'perceiver',
        'n': n,
        'json_valid_rate': ok_json / n if n else 0,
        'pois_list_rate': ok_pois / n if n else 0,
        'predictions': preds,
    }


ONLINE_TASKS = (
    'craft_table',
    'stone_pickaxe',
    'furnace',
    'iron_pickaxe',
)


def online_eval_template():
    """Documented checklist for fixed-Harness online comparison (no live calls)."""
    return {
        'harness': 'fixed version required',
        'compare': ['base_actor', 'lora_actor'],
        'planner': 'rules v0',
        'perceiver': 'rules v0',
        'tasks': list(ONLINE_TASKS),
        'metrics': [
            'task_success_rate',
            'median_wall_clock_s',
            'api_calls',
            'death_count',
            'advancement_raw_score',
        ],
        'note': 'Offline JSON metrics do not replace online Minecraft results.',
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description='Offline / online-eval entry for tripartite roles')
    parser.add_argument('--role', choices=['actor', 'planner', 'perceiver', 'online-template'], required=True)
    parser.add_argument('--data', help='jsonl with messages[]')
    parser.add_argument('--base-url', default='http://127.0.0.1:8000/v1')
    parser.add_argument('--api-key', default='EMPTY')
    parser.add_argument('--model', default='mc-agent-model')
    parser.add_argument('--output', default=None)
    parser.add_argument('--limit', type=int, default=0)
    opts = parser.parse_args(argv)

    if opts.role == 'online-template':
        doc = online_eval_template()
        print(json.dumps(doc, ensure_ascii=False, indent=2))
        return

    if not opts.data:
        parser.error('--data required for offline roles')
    rows = _load_jsonl(opts.data)
    if opts.limit:
        rows = rows[:opts.limit]

    def predict(messages):
        return _chat(opts.base_url, opts.api_key, opts.model, messages)

    if opts.role == 'actor':
        metrics = eval_actor_offline(rows, predict)
    elif opts.role == 'planner':
        metrics = eval_planner_offline(rows, predict)
    else:
        metrics = eval_perceiver_offline(rows, predict)

    out = {k: v for k, v in metrics.items() if k != 'predictions'}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if opts.output:
        Path(opts.output).write_text(
            json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
