"""python -m tripartite.<module> helpers — dispatch train_split / evaluate."""
from __future__ import annotations

import sys


def main():
    if len(sys.argv) < 2 or sys.argv[1] in {'-h', '--help'}:
        print('Usage: python -m tripartite.train_split | python -m tripartite.evaluate')
        return
    print('Use: python -m tripartite.train_split ... or python -m tripartite.evaluate ...', file=sys.stderr)
    sys.exit(2)


if __name__ == '__main__':
    main()
