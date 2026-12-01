# -*- coding: utf-8 -*-
"""兼容入口：策略已迁到 actor.strategy（API 1.3.23）。"""
from __future__ import annotations

from actor.strategy.constants import (  # noqa: F401
    LOG_TYPES, ORE_IRON, ORE_COAL, ORE_DIAMOND, ORE_ALL, STONE_LIKE,
    SAFE_SPAWN_R, FISHBONE_Y, DIAMOND_Y, ARMOR_SLOTS, IRON_CRAFTABLES,
)
from actor.strategy.decide import decide_rules  # noqa: F401
from actor.strategy.survive import survive_threats as _survive_threats  # noqa: F401
from actor.strategy.unstuck import decision_stall, force_unstuck_decision  # noqa: F401

__all__ = [
    'LOG_TYPES', 'ORE_IRON', 'ORE_COAL', 'ORE_DIAMOND', 'ORE_ALL', 'STONE_LIKE',
    'SAFE_SPAWN_R', 'FISHBONE_Y', 'DIAMOND_Y', 'ARMOR_SLOTS', 'IRON_CRAFTABLES',
    'decide_rules', '_survive_threats', 'decision_stall', 'force_unstuck_decision',
]
