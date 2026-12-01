"""Small geometry / coordinate helpers shared by scan, cluster and builder."""
from __future__ import annotations

import math

Num = (int, float)


def pos3(value):
    """Return ``(x, y, z)`` floats, or ``None`` when the value is not a 3-coordinate list."""
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    out = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, Num):
            return None
        if not math.isfinite(item):
            return None
        out.append(float(item))
    return tuple(out)


def dist3(a, b):
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def cheb_xz(a, b):
    """Chebyshev distance on the horizontal plane (how block clusters link)."""
    return max(abs(a[0] - b[0]), abs(a[2] - b[2]))


def round1(value):
    return round(float(value) + 0.0, 1)


def pos_out(pos):
    """JSON-friendly position: keep integers integral, keep halves as floats."""
    out = []
    for value in pos:
        if float(value).is_integer():
            out.append(int(value))
        else:
            out.append(round1(value))
    return out


def pos_key(pos):
    """Canonical block key (block coordinates are integers in the API)."""
    return (int(round(pos[0])), int(round(pos[1])), int(round(pos[2])))
