"""Orchestration: live session, one full perception, offline replay."""
from __future__ import annotations

from dataclasses import dataclass, field

from .assembly import assemble_scene
from .builder import build_scene_update
from .config import Settings, resolve_credentials
from .mcapi import McApi
from .scan import bundle_from_snapshot, full_scan


@dataclass
class Perceive:
    scene: dict
    diag: dict
    bundle: object = None
    result: object = None
    extra: dict = field(default_factory=dict)


class Session:
    """Log in (which auto-connects the bot), optionally wait for ``ready``, log out."""

    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.api = None

    def __enter__(self):
        username, password = resolve_credentials()
        self.api = McApi(self.settings.base_url,
                         timeout_s=self.settings.timeout_s, retries=self.settings.retries)
        self.api.login(username, password)
        return self

    def __exit__(self, *exc_info):
        if self.api is not None:
            try:
                self.api.logout()
            except Exception:  # logout must never mask the real error
                pass
        return False

    def ready(self, timeout_s=30.0):
        return self.api.wait_ready(timeout_s=timeout_s)


def perceive_live(api, settings=None, *, prev_scene=None, wait_ready=True, ready_timeout_s=30.0):
    settings = settings or Settings()
    if wait_ready:
        api.wait_ready(timeout_s=ready_timeout_s)
    bundle = full_scan(api, settings)
    result = build_scene_update(bundle, prev_scene=prev_scene, settings=settings)
    scene = assemble_scene(result, bundle, prev_scene=prev_scene)
    diag = {
        'scan': bundle.diag,
        'build': result.diag,
        'calls': api.stats.as_dict() if hasattr(api, 'stats') else None,
    }
    return Perceive(scene=scene, diag=diag, bundle=bundle, result=result)


def perceive_offline(path, settings=None, *, prev_scene=None):
    settings = settings or Settings()
    bundle = bundle_from_snapshot(path, settings=settings)
    result = build_scene_update(bundle, prev_scene=prev_scene, settings=settings)
    scene = assemble_scene(result, bundle, prev_scene=prev_scene, trigger='offline_replay')
    return Perceive(scene=scene, diag={'scan': bundle.diag, 'build': result.diag},
                    bundle=bundle, result=result)
