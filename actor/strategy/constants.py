# -*- coding: utf-8 -*-
"""铁镐线常量（与 planner / 旧 rules 对齐）。"""

LOG_TYPES = [
    'oak_log', 'birch_log', 'spruce_log', 'jungle_log',
    'acacia_log', 'dark_oak_log', 'cherry_log', 'mangrove_log',
]
ORE_IRON = ['iron_ore', 'deepslate_iron_ore']
ORE_COAL = ['coal_ore', 'deepslate_coal_ore']
ORE_DIAMOND = ['diamond_ore', 'deepslate_diamond_ore']
ORE_ALL = ORE_IRON + ORE_COAL + ORE_DIAMOND
STONE_LIKE = ['stone', 'cobblestone', 'cobbled_deepslate', 'deepslate']
AIRISH = frozenset({'air', 'cave_air', 'void_air'})
HAZARD = frozenset({'lava', 'fire', 'magma_block', 'cactus'})
DIGGABLE_SOFT = frozenset({
    'dirt', 'grass_block', 'sand', 'gravel', 'snow_block', 'clay',
    'coarse_dirt', 'podzol', 'mud', 'soul_sand', 'soul_soil',
    'stone', 'andesite', 'diorite', 'granite', 'cobblestone',
    'deepslate', 'tuff',
})
FILL_PREF = (
    'cobblestone', 'dirt', 'cobbled_deepslate', 'andesite', 'diorite', 'granite',
    'netherrack', 'gravel', 'stone', 'deepslate',
)
ARMOR_SLOTS = {
    'iron_helmet': 'head',
    'iron_chestplate': 'torso',
    'iron_leggings': 'legs',
    'iron_boots': 'feet',
}
IRON_CRAFTABLES = frozenset({
    'iron_pickaxe', 'iron_sword', 'iron_shovel', 'iron_axe',
    'iron_helmet', 'iron_chestplate', 'iron_leggings', 'iron_boots',
    'bucket',
})
JUNK_DROP = (
    'cobblestone', 'cobbled_deepslate', 'dirt', 'granite', 'andesite', 'diorite',
    'tuff', 'netherrack', 'gravel', 'sand', 'red_sand', 'flint', 'stone',
    'deepslate', 'calcite', 'smooth_basalt',
)
JUNK_KEEP_MIN = {
    'cobblestone': 16,
    'cobbled_deepslate': 8,
}
SAFE_SPAWN_R = 180
FISHBONE_Y = 16
DIAMOND_Y = -58
SURFACE_Y = 62.0
# 开局木头储备：约 16 原木 / 32 木板当量（够台+镐+棍+夜间躲矿余粮）
WOOD_STOCK_LOGS = 16
WOOD_STOCK_PLANKS = 32
# 夜间可下矿躲避：原木当量（logs*4+planks）达到此值，或已有镐
NIGHT_MINE_WOOD_EQ = 24
REACH = 4.8
