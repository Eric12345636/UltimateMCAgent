"""Perceiver adapter: full scan via teammate package, or light patch."""
from __future__ import annotations

from harness._paths import ensure_path

ensure_path()

from tripartite.scene import (  # noqa: E402
    empty_scene,
    patch_scene,
    should_full_perceive,
)


def _status_for_patch(world):
    st = world.snapshot_status()
    return {
        'pos': list(st.get('pos') or [0, 64, 0]),
        'dimension': st.get('dim') or st.get('dimension') or 'overworld',
        'health': st.get('health', 20),
        'food': st.get('food', 20),
        'oxygen': st.get('oxygen', 20),
        'ready': bool(st.get('ready', True)),
        'hand': st.get('hand'),
        'empty_slots': st.get('empty_slots', 0),
        'nearest_hostile': st.get('nearest_hostile'),
    }


def patch_only(world, scene):
    inv = world.snapshot_inventory()
    return patch_scene(scene or empty_scene(), status=_status_for_patch(world), inventory=inv)


def _is_mock_world(world):
    return world.__class__.__name__ == 'MockWorld' or not getattr(world, 'base_url', None)


def full_perceive_live(world, scene, *, trigger='new_subgoal', settings=None):
    """Run teammate perceiver scan using shared token; fall back to light patch on error."""
    if _is_mock_world(world):
        # Offline mock: use actor rules_perceiver (no HTTP)
        try:
            from actor.rules_perceiver import full_perceive
            out = full_perceive(world)
            fresh = dict(out.get('freshness') or {})
            fresh['stale'] = False
            fresh['trigger'] = trigger
            out['freshness'] = fresh
            return out, {'ok': True, 'mock': True}
        except Exception as exc:  # noqa: BLE001
            scene2 = patch_only(world, scene)
            return scene2, {'ok': False, 'error': str(exc), 'mock': True}

    from harness.world import make_perceiver_api
    from perceiver.config import default_settings
    from perceiver.runner import perceive_live

    settings = settings or default_settings()
    if getattr(settings, 'radius', 32) > 24:
        settings.radius = 24
    api = make_perceiver_api(world)
    try:
        result = perceive_live(api, settings, prev_scene=scene, wait_ready=False)
        out = result.scene
        out = patch_scene(out, status=_status_for_patch(world), inventory=world.snapshot_inventory())
        fresh = dict(out.get('freshness') or {})
        fresh['stale'] = False
        fresh['trigger'] = trigger
        out['freshness'] = fresh
        return out, {'ok': True, 'diag': result.diag}
    except Exception as exc:  # noqa: BLE001 — harness must stay up
        scene2 = patch_only(world, scene)
        scene2.setdefault('freshness', {})['stale'] = True
        return scene2, {'ok': False, 'error': str(exc)}


def maybe_perceive(world, scene, trigger, *, force=False):
    if scene is None:
        scene = empty_scene()
    if should_full_perceive(trigger, scene, force=force) or force:
        return full_perceive_live(world, scene, trigger=trigger)
    return patch_only(world, scene), {'ok': True, 'patched': True, 'trigger': trigger}
