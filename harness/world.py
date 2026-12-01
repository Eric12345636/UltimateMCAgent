"""World session helpers: ApiWorld + shared McApi token for Perceiver."""
from __future__ import annotations

import time

from harness._paths import ensure_path

ensure_path()

from actor.api_world import ApiError, ApiWorld  # noqa: E402


def connect_api_world(cfg):
    world = ApiWorld(
        base_url=cfg['api'],
        username=cfg.get('username') or 'Agent_1',
        password=cfg.get('password') if cfg.get('password') != '' else None,
    )
    if cfg.get('token'):
        world.token = cfg['token']
    else:
        if not cfg.get('username'):
            raise ApiError('auth', 'missing MC_AGENT_USER / config.username')
        world.login()
    return world


def wait_ready_survival(world, *, timeout_s=180, poll=2.0, require_gamemode='survival'):
    """Poll /status until ready (+ optional gamemode). Returns last status dict."""
    deadline = time.monotonic() + float(timeout_s)
    last = None
    while time.monotonic() < deadline:
        try:
            st = world._raw('status', method='GET')
            world._ingest_status(st)
            last = st
            ready = bool(st.get('ready')) and bool(st.get('alive', True))
            mode = st.get('gamemode') or st.get('gameMode')
            world.gamemode = mode
            if ready and (require_gamemode is None or mode == require_gamemode):
                try:
                    world.refresh_inventory()
                except ApiError:
                    pass
                return st
        except ApiError as exc:
            last = {'code': exc.code, 'message': str(exc)}
            if exc.code not in {
                'not_connected', 'wrong_server', 'not_ready', 'dead', 'busy',
            }:
                # keep waiting on transient; re-raise hard auth errors
                if exc.code in {'invalid_credentials', 'no_profile', 'forbidden'}:
                    raise
        time.sleep(poll)
    raise ApiError(
        'not_ready',
        f'bot not ready/survival within {timeout_s}s',
        last or {},
    )


def make_perceiver_api(world):
    """Reuse ApiWorld bearer token for perceiver.McApi (no second login)."""
    from perceiver.mcapi import McApi

    base = world.base_url.rstrip('/') + '/'
    api = McApi(base)
    api.token = world.token or ''
    api.username = getattr(world, 'username', '') or ''
    return api
