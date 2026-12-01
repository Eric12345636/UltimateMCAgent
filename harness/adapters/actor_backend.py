"""Actor adapter: rules or OpenAI-compatible remote (W7900D serve_lora)."""
from __future__ import annotations

from harness._paths import ensure_path

ensure_path()

from actor.strategy.decide import decide_rules  # noqa: E402
from tripartite.actor import validate_action_shape  # noqa: E402


def make_actor(cfg):
    policy = cfg.get('policy') or 'rules'

    if policy == 'rules':
        def decide(subgoal, scene, recent=None):
            decision = decide_rules(subgoal, scene, recent)
            # 坐标 grounding 留给 loop（带 observe_allowlist）
            validate_action_shape(decision.get('action'), decision.get('args') or {})
            return {'ok': True, 'decision': decision, 'fallback': False, 'policy': 'rules'}

        return decide

    # model → HTTP chat completions (local Ollama or W7900D serve_lora)
    from actor.infer import decide as infer_decide

    base_url = cfg['actor_base_url']
    model = cfg['actor_model']
    api_key = cfg.get('actor_api_key') or 'EMPTY'

    def decide(subgoal, scene, recent=None):
        out = infer_decide(
            subgoal, scene, recent,
            base_url=base_url,
            api_key=api_key,
            model=model,
            fallback_on_fail=True,
        )
        out['policy'] = 'model'
        return out

    return decide
