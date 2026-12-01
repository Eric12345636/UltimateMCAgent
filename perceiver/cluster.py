"""Connected-component clustering of observed blocks, one pass per block family.

The API only returns *exposed* blocks, so a component is a shell-shaped patch of one block
name. Linkage is family-specific (see :mod:`perceiver.rules`): a trunk links vertically in
a narrow column, an ore vein links in a 26-neighbourhood, a crop row links along the ground.

Complexity is O(n * k) with k = (2r+1)^2 neighbour columns, i.e. linear in practice and
fully deterministic (no dependence on API result ordering).
"""
from __future__ import annotations

from collections import defaultdict

from . import rules
from .geom import pos_key


class _DSU:
    __slots__ = ('parent',)

    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, a):
        parent = self.parent
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


class Component:
    """One connected group of same-name blocks plus its derived family."""

    __slots__ = ('name', 'family', 'blocks')

    def __init__(self, name, family, blocks):
        self.name = name
        self.family = family
        self.blocks = blocks

    def __len__(self):
        return len(self.blocks)

    @property
    def nearest(self):
        return min(self.blocks, key=lambda b: (b['dist'], b['pos'][1], b['pos'][0], b['pos'][2]))

    @property
    def min_dist(self):
        return min(b['dist'] for b in self.blocks)

    def __repr__(self):  # pragma: no cover - debug helper
        return f'<Component {self.name} n={len(self.blocks)} d={self.min_dist:.1f}>'


def _link_one_name(name, blocks, r_xz, r_up):
    n = len(blocks)
    if n == 1:
        return [blocks]
    dsu = _DSU(n)
    grid = defaultdict(list)
    for index, block in enumerate(blocks):
        key = pos_key(block['pos'])
        grid[(key[0], key[2])].append(index)

    offsets = [(dx, dz) for dx in range(-r_xz, r_xz + 1) for dz in range(-r_xz, r_xz + 1)]
    for index, block in enumerate(blocks):
        key = pos_key(block['pos'])
        y = key[1]
        for dx, dz in offsets:
            for other in grid.get((key[0] + dx, key[2] + dz), ()):
                if other <= index:
                    continue
                if abs(pos_key(blocks[other]['pos'])[1] - y) <= r_up:
                    dsu.union(index, other)

    groups = defaultdict(list)
    for index in range(n):
        groups[dsu.find(index)].append(index)

    out = []
    for members in groups.values():
        sorted_blocks = sorted((blocks[i] for i in members),
                               key=lambda b: (b['dist'], b['pos'][1], b['pos'][0], b['pos'][2]))
        out.append(sorted_blocks)
    return out


def cluster_blocks(blocks, *, radius_overrides=None):
    """Group blocks into components. ``blocks`` items need ``name``, ``pos``, ``dist``."""
    overrides = radius_overrides or {}
    by_name = defaultdict(list)
    for block in blocks:
        by_name[block['name']].append(block)

    components = []
    for name in sorted(by_name):
        family = rules.family_of(name)
        r_xz, r_up = overrides.get(name) or overrides.get(family) or rules.link_radius(family)
        for group in _link_one_name(name, by_name[name], r_xz, r_up):
            components.append(Component(name, family, group))

    components.sort(key=lambda c: (c.min_dist, c.name, pos_key(c.nearest['pos'])))
    return components


def poi_candidates(components):
    """Keep only components that are allowed to become a POI (family + soft-ground + size)."""
    return [c for c in components
            if rules.poi_enabled(c.family, c.name) and len(c) >= rules.poi_min_count(c.family)]
