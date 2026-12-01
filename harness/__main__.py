"""CLI: ``python -m harness path/to/config.json``."""
from __future__ import annotations

import argparse
import json
import sys

from harness._paths import ensure_path

ensure_path()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Tripartite competition harness')
    parser.add_argument('config', help='competition / local JSON config')
    parser.add_argument(
        '--allow-any-gamemode',
        action='store_true',
        help='测试服用：不要求 gamemode=survival（仅 ready）',
    )
    parser.add_argument(
        '--dry-config',
        action='store_true',
        help='只解析配置并打印，不登录',
    )
    opts = parser.parse_args(argv)

    from harness.config import load_config
    from harness.compete import run_from_config

    if opts.dry_config:
        cfg = load_config(opts.config)
        safe = {k: v for k, v in cfg.items() if k not in {'password', 'token', 'raw'}}
        print(json.dumps(safe, ensure_ascii=False, indent=2))
        return 0

    require = None if opts.allow_any_gamemode else 'survival'
    try:
        run_from_config(opts.config, require_gamemode=require)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({'event': 'fatal', 'error': str(exc)}, ensure_ascii=False), flush=True)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
