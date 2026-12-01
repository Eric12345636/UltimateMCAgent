"""Settings for the Perceiver: API endpoint, credentials, scan and scene caps.

Credentials are read, in order, from:
  1. ``MC_USER`` / ``MC_PASS`` environment variables
  2. ``LOGIN_DATA`` inside the repo-root ``requests.py`` prototype (parsed, not imported,
     so we never shadow the PyPI ``requests`` package)
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

DEFAULT_BASE_URL = 'http://127.0.0.1:18900/api/v1/'
PUBLIC_BASE_URL = 'https://mc-api.windywindie.top/api/v1/'


def _credentials_from_harness_requests():
    path = REPO_ROOT / 'requests.py'
    if not path.is_file():
        return None
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return None
    user = re.search(r'"username"\s*:\s*"([^"]+)"', text)
    pwd = re.search(r'"password"\s*:\s*"([^"]+)"', text)
    if user and pwd:
        return user.group(1), pwd.group(1)
    return None


def resolve_credentials():
    user = os.environ.get('MC_USER')
    pwd = os.environ.get('MC_PASS')
    if user and pwd:
        return user, pwd
    found = _credentials_from_harness_requests()
    if found:
        return found
    raise RuntimeError(
        'no credentials: set MC_USER/MC_PASS, or keep LOGIN_DATA in the repo-root requests.py'
    )


@dataclass
class Settings:
    base_url: str = field(default_factory=lambda: os.environ.get('MC_API_BASE', DEFAULT_BASE_URL))
    # --- scanning ---
    radius: int = 32
    discover_radius: int = 24          # summary census is only complete below ~24 (cap 4000 scanned)
    include_allowlist: bool = True     # also probe rare structure blocks that the census may miss
    entity_radius: int | None = None   # None -> same as radius
    block_limit: int = 1_000_000       # the API has no upper bound
    # --- scene caps ---
    cap_pois: int = 12
    cap_blocks: int = 96
    cap_per_poi: int = 24
    cap_entities: int = 16
    cap_recipes: int = 12
    # --- io ---
    timeout_s: float = 60.0
    retries: int = 2
    output_dir: str = 'perceiver/outputs'

    def entity_scan_radius(self) -> int:
        return self.entity_radius or self.radius


def default_settings(**overrides) -> Settings:
    return Settings(**overrides)
