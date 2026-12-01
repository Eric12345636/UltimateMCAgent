"""Rule tables: block families, clustering linkage, POI vocabulary, caps, recipes, threat.

Everything the "pure algorithm" side needs to know about Minecraft lives here so it can be
tuned without touching code. The label vocabulary is owned by the Perceiver (per team
decision), so it is a closed set documented in :data:`POI_LABELS`.
"""
from __future__ import annotations

# --------------------------------------------------------------------------- families
F_LOG = 'log'
F_FOLIAGE = 'foliage'
F_ORE = 'ore'
F_STONE = 'stone'
F_GROUND = 'ground'
F_FLUID = 'fluid'
F_HAZARD = 'hazard'
F_CROP = 'crop'
F_STATION = 'station'
F_BED = 'bed'
F_UTILITY = 'utility'
F_PLANT = 'plant'
F_OTHER = 'other'

ALL_FAMILIES = (
    F_LOG, F_FOLIAGE, F_ORE, F_STONE, F_GROUND, F_FLUID, F_HAZARD,
    F_CROP, F_STATION, F_BED, F_UTILITY, F_PLANT, F_OTHER,
)

STATIONS = frozenset({
    'crafting_table', 'furnace', 'chest', 'trapped_chest', 'barrel', 'blast_furnace',
    'smoker', 'anvil', 'chipped_anvil', 'damaged_anvil', 'brewing_stand',
    'enchanting_table', 'stonecutter', 'loom', 'grindstone', 'smithing_table',
    'composter', 'beacon', 'lectern', 'cartography_table', 'fletching_table',
    'cauldron', 'water_cauldron', 'respawn_anchor', 'lodestone', 'jukebox',
})

CROPS = frozenset({
    'wheat', 'carrots', 'potatoes', 'beetroots', 'pumpkin', 'attached_pumpkin_stem',
    'melon', 'attached_melon_stem', 'melon_stem', 'pumpkin_stem', 'sugar_cane',
    'bamboo', 'cocoa', 'nether_wart', 'farmland', 'sweet_berry_bush', 'torchflower_crop',
    'pitcher_crop',
})

STONE_LIKE = frozenset({
    'stone', 'cobblestone', 'mossy_cobblestone', 'deepslate', 'cobbled_deepslate',
    'granite', 'polished_granite', 'diorite', 'polished_diorite', 'andesite',
    'polished_andesite', 'tuff', 'calcite', 'dripstone_block', 'blackstone',
    'basalt', 'smooth_basalt', 'obsidian', 'netherrack', 'end_stone', 'sandstone',
    'red_sandstone', 'smooth_stone', 'stone_bricks', 'bricks', 'terracotta',
    'mud_bricks', 'pointed_dripstone',
})

GROUND = frozenset({
    'dirt', 'grass_block', 'coarse_dirt', 'rooted_dirt', 'podzol', 'mycelium', 'mud',
    'clay', 'gravel', 'sand', 'red_sand', 'suspicious_sand', 'suspicious_gravel',
    'snow', 'snow_block', 'ice', 'packed_ice', 'blue_ice', 'frosted_ice',
    'moss_block', 'soul_sand', 'soul_soil', 'crimson_nylium', 'warped_nylium',
})

FLUIDS = frozenset({'water', 'flowing_water'})

HAZARDS = frozenset({'lava', 'flowing_lava', 'fire', 'soul_fire', 'magma_block', 'powder_snow', 'tnt'})

UTILITY = frozenset({
    'torch', 'wall_torch', 'soul_torch', 'soul_wall_torch', 'lantern', 'soul_lantern',
    'ladder', 'scaffolding', 'bee_nest', 'beehive', 'campfire', 'soul_campfire',
    'end_rod', 'sea_lantern', 'glowstone', 'shroomlight', 'redstone_lamp', 'chain',
})

PLANTS = frozenset({
    'short_grass', 'tall_grass', 'fern', 'large_fern', 'dead_bush', 'vine', 'bush',
    'leaf_litter', 'dandelion', 'poppy', 'blue_orchid', 'allium', 'azure_bluet',
    'oxeye_daisy', 'cornflower', 'lily_of_the_valley', 'wither_rose', 'sunflower',
    'lilac', 'rose_bush', 'peony', 'pink_petals', 'brown_mushroom', 'red_mushroom',
    'crimson_roots', 'warped_roots', 'nether_sprouts', 'lily_pad', 'seagrass',
    'tall_seagrass', 'kelp', 'kelp_plant', 'cactus',
    'big_dripleaf', 'small_dripleaf', 'spore_blossom', 'glow_lichen', 'moss_carpet',
    'hanging_roots', 'azalea', 'flowering_azalea', 'wheat_seeds', 'pumpkin_seeds',
})

ORE_NAMES = frozenset({
    'coal_ore', 'deepslate_coal_ore', 'iron_ore', 'deepslate_iron_ore',
    'copper_ore', 'deepslate_copper_ore', 'gold_ore', 'deepslate_gold_ore',
    'redstone_ore', 'deepslate_redstone_ore', 'lapis_ore', 'deepslate_lapis_ore',
    'diamond_ore', 'deepslate_diamond_ore', 'emerald_ore', 'deepslate_emerald_ore',
    'nether_quartz_ore', 'nether_gold_ore', 'ancient_debris',
})

_LOG_SUFFIXES = ('_log', '_wood', '_stem', '_hyphae')
_LEAF_SUFFIXES = ('_leaves',)


def family_of(name):
    """Classify a block name into a perception family (unknown names -> ``other``)."""
    if not isinstance(name, str) or not name:
        return F_OTHER
    if name in FLUIDS:
        return F_FLUID
    if name in HAZARDS:
        return F_HAZARD
    if name in ORE_NAMES or name.endswith('_ore'):
        return F_ORE
    if name in STATIONS:
        return F_STATION
    if name.endswith('_bed'):
        return F_BED
    if name in CROPS:
        return F_CROP
    if name in UTILITY:
        return F_UTILITY
    if name in STONE_LIKE:
        return F_STONE
    if name in GROUND:
        return F_GROUND
    if name.endswith(_LEAF_SUFFIXES):
        return F_FOLIAGE
    if name.endswith(_LOG_SUFFIXES):
        return F_LOG
    if name in PLANTS:
        return F_PLANT
    return F_OTHER


# --------------------------------------------------------------------------- linkage
# (max |dx|,|dz|, max upward dy) — block coordinates only, so no float tolerance needed.
LINK_RADIUS = {
    F_LOG: (1, 3),
    F_ORE: (2, 2),
    F_STONE: (2, 2),
    F_GROUND: (3, 2),
    F_FLUID: (2, 2),
    F_HAZARD: (1, 1),
    F_CROP: (4, 1),
    F_STATION: (1, 1),
    F_BED: (1, 1),
    F_UTILITY: (1, 1),
}
DEFAULT_LINK = (1, 1)


def link_radius(family):
    return LINK_RADIUS.get(family, DEFAULT_LINK)


# --------------------------------------------------------------------------- POI spec
# kind -> whether this family produces POIs at all.
POI_ENABLED = frozenset({
    F_LOG, F_ORE, F_STONE, F_GROUND, F_FLUID, F_HAZARD, F_CROP, F_STATION, F_BED, F_UTILITY,
})

# POI kinds: ``POI_KIND`` maps family -> kind written into the scene.
POI_KIND = {
    F_LOG: 'resource_cluster',
    F_ORE: 'resource_cluster',
    F_STONE: 'resource_cluster',
    F_GROUND: 'resource_cluster',
    F_FLUID: 'water_source',
    F_HAZARD: 'hazard',
    F_CROP: 'crop_patch',
    F_STATION: 'station',
    F_BED: 'bed',
    F_UTILITY: 'utility',
}

# Soft ground cover is walkable terrain, not structure: it stays observable but never takes
# a POI slot (it would otherwise outrank trees simply by being everywhere underfoot).
SOFT_GROUND = frozenset({
    'dirt', 'grass_block', 'coarse_dirt', 'rooted_dirt', 'podzol', 'mycelium', 'mud',
    'moss_block', 'snow', 'frosted_ice', 'ice', 'packed_ice', 'blue_ice',
})

# Minimum member count before a family is allowed to become a POI.
FAMILY_MIN_COUNT = {
    F_GROUND: 3,
    F_STONE: 2,
}

# Closed label vocabulary (what the Planner may reference as ``structure.label``).
POI_LABELS = (
    '<block>_cluster',   # logs, stone-likes, ground patches
    '<block>_patch',     # crops
    '<block>',           # stations, beds, utilities, hazards
    'ore_vein',          # any ore
    'water_source',      # water
)

# Ranking is ``dist - bonus`` so distance dominates but structures outrank plain terrain.
FAMILY_BONUS = {
    F_STATION: 34.0,
    F_BED: 34.0,
    F_CROP: 15.0,
    F_UTILITY: 3.0,
    F_ORE: 10.0,
    F_LOG: 8.0,
    F_STONE: 4.0,
    F_FLUID: 2.0,
    F_HAZARD: 2.0,
    F_GROUND: 0.0,
}

# Diversity guard: at most N POIs per family even when everything nearby is one family.
FAMILY_MAX_POIS = {
    F_LOG: 3,
    F_ORE: 3,
    F_STATION: 3,
    F_BED: 1,
    F_CROP: 2,
    F_UTILITY: 1,
    F_STONE: 2,
    F_GROUND: 2,
    F_FLUID: 1,
    F_HAZARD: 2,
}
DEFAULT_MAX_POIS = 2


def poi_enabled(family, name):
    """Whether a component of this family/name may become a POI at all."""
    if family not in POI_ENABLED:
        return False
    if family == F_GROUND and name in SOFT_GROUND:
        return False
    return True


def poi_min_count(family):
    return FAMILY_MIN_COUNT.get(family, 1)


def poi_label(family, name):
    if family == F_ORE:
        return 'ore_vein'
    if family == F_FLUID:
        return 'water_source'
    if family in (F_LOG, F_STONE, F_GROUND):
        return f'{name}_cluster'
    if family == F_CROP:
        return f'{name}_patch'
    return name


def poi_kind(family):
    return POI_KIND.get(family, 'resource_cluster')


# --------------------------------------------------------------------------- scan targets
# Types probed on top of the summary census, so rare structure blocks are not missed just
# because the census stops after 4000 exposed blocks.
ALLOWLIST = tuple(sorted(
    {
        # ores that matter above y=0 in the overworld (deepslate variants are picked up by
        # the census when we are actually underground)
        'coal_ore', 'iron_ore', 'copper_ore', 'gold_ore', 'redstone_ore',
        'lapis_ore', 'diamond_ore', 'emerald_ore',
        'nether_quartz_ore', 'ancient_debris',
    }
    | {
        'crafting_table', 'furnace', 'chest', 'barrel', 'smithing_table',
        'enchanting_table', 'brewing_stand',
    }
    | {'wheat', 'carrots', 'potatoes', 'beetroots'}
    | {'water', 'lava'}
    | {'ladder', 'bee_nest', 'campfire'}
))

ENTITY_CATEGORIES = ('hostile', 'animal', 'player', 'item')

# Types that only exist in the nether: skip probing them from the overworld (saves calls).
NETHER_ONLY = frozenset({'nether_quartz_ore', 'ancient_debris'})


def allowlist_for(dim):
    if dim == 'nether':
        return ALLOWLIST
    return tuple(name for name in ALLOWLIST if name not in NETHER_ONLY)

# --------------------------------------------------------------------------- recipes
# One-step feasibility against the current inventory (no transitive closure), matching the
# golden fixture semantics: 1 oak_log -> planks feasible, crafting_table missing planks.
RECIPES = (
    ('oak_planks', {'oak_log': 1}),
    ('stick', {'oak_planks': 2}),
    ('crafting_table', {'oak_planks': 4}),
    ('chest', {'oak_planks': 8}),
    ('furnace', {'cobblestone': 8}),
    ('torch', {'coal': 1, 'stick': 1}),
    ('wooden_pickaxe', {'oak_planks': 3, 'stick': 2}),
    ('wooden_sword', {'oak_planks': 2, 'stick': 1}),
    ('wooden_axe', {'oak_planks': 3, 'stick': 2}),
    ('stone_pickaxe', {'cobblestone': 3, 'stick': 2}),
    ('stone_sword', {'cobblestone': 2, 'stick': 1}),
    ('stone_axe', {'cobblestone': 3, 'stick': 2}),
    ('iron_pickaxe', {'iron_ingot': 3, 'stick': 2}),
    ('bucket', {'iron_ingot': 3}),
    ('ladder', {'stick': 7}),
    ('bread', {'wheat': 3}),
)

# --------------------------------------------------------------------------- threat
EXPLOSIVE = frozenset({'creeper', 'tnt', 'end_crystal', 'wither', 'bed'})
DANGEROUS = frozenset({'witch', 'wither_skeleton', 'enderman', 'ravager', 'piglin_brute',
                       'zoglin', 'vex', 'illusioner', 'evoker', 'warden'})
RADIUS_DANGER = 3.0
RADIUS_WARN = 8.0
EXPLOSIVE_WARN = 12.0
