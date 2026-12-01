# -*- coding: utf-8 -*-
from __future__ import annotations

from .constants import JUNK_DROP, JUNK_KEEP_MIN
from . import primitives as P


def inventory_pressure(recent, *, empty_slots=99):
    if any(
        r.get('error') == 'inventory_full' or r.get('inventory_full')
        for r in (recent or [])[-8:]
    ):
        return True
    try:
        return int(empty_slots) <= 2
    except (TypeError, ValueError):
        return False


def relieve_inventory(inv, recent=None, *, empty_slots=99):
    if not inventory_pressure(recent, empty_slots=empty_slots):
        return None
    if sum(1 for r in (recent or [])[-4:] if r.get('action') == 'drop') >= 2:
        return None
    hard = any(
        r.get('error') == 'inventory_full' or r.get('inventory_full')
        for r in (recent or [])[-4:]
    )
    inv = inv or {}
    for name in JUNK_DROP:
        have = int(inv.get(name, 0) or 0)
        keep = JUNK_KEEP_MIN.get(name, 0)
        if have > keep:
            n = have - keep if hard else min(16, have - keep)
            if n >= 1:
                return P.drop(f'满包丢 {name}', name, n)
    return None
