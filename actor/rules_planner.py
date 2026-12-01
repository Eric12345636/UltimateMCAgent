"""规则 Planner：table / mine / iron / obsidian / story（整条早期硬线）。"""
from __future__ import annotations

TASK_TABLE = 'table'
TASK_MINE = 'mine'
TASK_IRON = 'iron'
TASK_OBSIDIAN = 'obsidian'
TASK_PORTAL = 'portal'
TASK_STORY = 'story'
TASKS = (TASK_TABLE, TASK_MINE, TASK_IRON, TASK_OBSIDIAN, TASK_PORTAL, TASK_STORY)

# 铁镐之后：先便宜后贵；完成条件见 task_complete
IRON_GEAR_QUEUE = (
    ('iron_sword', 2, 1),   # 2 锭 + 1 棍
    ('iron_shovel', 1, 2),
    ('iron_axe', 3, 2),
    ('iron_boots', 4, 0),
    ('iron_helmet', 5, 0),
    ('iron_leggings', 7, 0),
    ('iron_chestplate', 8, 0),
)
IRON_GEAR_REQUIRED = frozenset({'iron_sword', 'iron_boots', 'iron_helmet'})


def _sg(subgoal_id, rev, intent, target, done_when, *, reason, prefer=None, parent_id='story/iron_tools',
        max_actions=40, timeout_s=180):
    return {
        'schema': 'subgoal/v1',
        'subgoal_id': subgoal_id,
        'rev': rev,
        'parent': {'type': 'advancement', 'id': parent_id},
        'intent': intent,
        'target': target,
        'done_when': done_when,
        'fail_when': ['dead', 'timeout', 'no_progress', 'max_actions'],
        'budget': {'timeout_s': timeout_s, 'no_progress_s': 90, 'max_actions': max_actions},
        'hints': {
            'allowed_actions': [
                'status', 'inventory', 'find_blocks', 'get_block', 'move_to', 'dig',
                'craft', 'place', 'interact', 'wait', 'equip', 'posture',
                'window/view', 'window/act', 'control', 'look',
            ],
            'prefer': prefer or [],
            'avoid': ['attack'],
        },
        'context': {'reason': reason},
    }


def next_subgoal_table(progress, report=None):
    inv = dict(progress.get('inventory_key') or {})
    deps = dict(progress.get('deps') or {})
    rev = int(progress.get('rev') or 0)
    if inv.get('crafting_table', 0) >= 1 or deps.get('have_crafting_table'):
        return None
    if inv.get('oak_planks', 0) >= 4:
        return _sg('sg_craft_table', rev, 'obtain',
                   {'kind': 'item', 'name': 'crafting_table', 'count': 1},
                   {'inventory_gte': {'crafting_table': 1}},
                   reason='已有木板，合成工作台', prefer=['craft'])
    if inv.get('oak_log', 0) >= 1:
        return _sg('sg_craft_planks', rev, 'obtain',
                   {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                   {'inventory_gte': {'oak_planks': 4}},
                   reason='已有原木，合成木板', prefer=['craft'])
    return _sg('sg_obtain_log', rev, 'obtain',
               {'kind': 'item', 'name': 'oak_log', 'count': 1},
               {'any': [
                   {'inventory_gte': {'oak_log': 1}},
                   {'inventory_gte': {'birch_log': 1}},
                   {'inventory_gte': {'spruce_log': 1}},
               ]},
               reason='空背包：先挖原木', prefer=['find_blocks', 'move_to', 'dig'],
               max_actions=60)


def _wood_planks(inv):
    return (
        inv.get('oak_planks', 0)
        + inv.get('birch_planks', 0)
        + inv.get('spruce_planks', 0)
        + inv.get('jungle_planks', 0)
        + inv.get('acacia_planks', 0)
        + inv.get('dark_oak_planks', 0)
        + inv.get('cherry_planks', 0)
        + inv.get('mangrove_planks', 0)
    )


def _wood_logs(inv):
    return sum(inv.get(k, 0) for k in (
        'oak_log', 'birch_log', 'spruce_log', 'jungle_log',
        'acacia_log', 'dark_oak_log', 'cherry_log', 'mangrove_log',
    ))


def _sg_ensure_table(inv, flags, rev, *, reason):
    if inv.get('crafting_table', 0) >= 1 or flags.intersection({'table_placed'}):
        return None
    if _wood_planks(inv) < 4 and _wood_logs(inv) >= 1:
        return _sg('sg_craft_planks_gear', rev, 'obtain',
                   {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                   {'any': [
                       {'inventory_gte': {'oak_planks': 4}},
                       {'inventory_gte': {'birch_planks': 4}},
                   ]},
                   reason='铁装要木板做工作台', prefer=['craft'])
    return _sg('sg_craft_table_gear', rev, 'obtain',
               {'kind': 'item', 'name': 'crafting_table', 'count': 1},
               {'inventory_gte': {'crafting_table': 1}},
               reason=reason, prefer=['craft'])


def _have_fuel(inv):
    """背包煤/木炭，或 Mock 炉内已装燃料（_furnace_fuel）。"""
    inv = inv or {}
    return (
        inv.get('coal', 0) >= 1
        or inv.get('charcoal', 0) >= 1
        or inv.get('_furnace_fuel', 0) >= 1
    )


def _sg_smelt_to(inv, flags, rev, want_ingots, *, reason):
    want_ingots = max(1, int(want_ingots))
    if not _have_fuel(inv):
        if 'underground' not in flags:
            return _sg('sg_descend', rev, 'reach',
                       {'kind': 'pos', 'pos': [0, 45, 0], 'range': 8},
                       {'custom_flag': 'underground'},
                       reason='回地下再挖煤', prefer=['dig', 'move_to', 'get_block', 'find_blocks'],
                       max_actions=200, timeout_s=600)
        # 钻石层过深且本地无煤时回升鱼骨层；有煤脉则就地挖
        if 'diamond_layer' in flags and 'fishbone_layer' not in flags:
            return _sg('sg_ascend_for_coal', rev, 'reach',
                       {'kind': 'pos', 'pos': [0, 16, 0], 'range': 10},
                       {'custom_flag': 'fishbone_layer'},
                       reason='上到鱼骨层挖煤', prefer=['move_to', 'dig', 'find_blocks'],
                       max_actions=200, timeout_s=600)
        return _sg('sg_mine_coal_fuel', rev, 'mine',
                   {'kind': 'block', 'names': ['coal_ore', 'deepslate_coal_ore']},
                   {'any': [
                       {'inventory_gte': {'coal': 1}},
                       {'inventory_gte': {'charcoal': 1}},
                       {'inventory_gte': {'_furnace_fuel': 1}},
                   ]},
                   reason='挖煤做燃料', prefer=['find_blocks', 'move_to', 'dig'],
                   max_actions=60)
    if inv.get('furnace', 0) < 1 and 'furnace_placed' not in flags:
        if inv.get('cobblestone', 0) < 8:
            return _sg('sg_mine_cobble_furnace', rev, 'mine',
                       {'kind': 'block', 'name': 'stone', 'count': 8},
                       {'inventory_gte': {'cobblestone': 8}},
                       reason='圆石做熔炉', prefer=['find_blocks', 'dig'],
                       max_actions=50)
        return _sg('sg_craft_furnace', rev, 'obtain',
                   {'kind': 'item', 'name': 'furnace', 'count': 1},
                   {'inventory_gte': {'furnace': 1}},
                   reason='合成熔炉', prefer=['craft', 'place'],
                   max_actions=40)
    return _sg('sg_smelt_iron', rev, 'obtain',
               {'kind': 'item', 'name': 'iron_ingot', 'count': want_ingots},
               {'inventory_gte': {'iron_ingot': want_ingots}},
               reason=reason, prefer=['place', 'window/view', 'window/act', 'wait'],
               parent_id='story/smelt_iron', max_actions=120, timeout_s=400)


def _sg_mine_more_iron(inv, flags, rev, *, need_raw, reason):
    need_raw = max(1, int(need_raw))
    target = inv.get('raw_iron', 0) + need_raw
    if 'underground' not in flags:
        return _sg('sg_descend', rev, 'reach',
                   {'kind': 'pos', 'pos': [0, 45, 0], 'range': 8},
                   {'custom_flag': 'underground'},
                   reason='下矿找铁做装备', prefer=['dig', 'move_to', 'get_block', 'find_blocks'],
                   max_actions=200, timeout_s=600)
    return _sg('sg_mine_iron_ore', rev, 'mine',
               {'kind': 'block', 'names': ['iron_ore', 'deepslate_iron_ore']},
               {'inventory_gte': {'raw_iron': target}},
               reason=reason, prefer=['find_blocks', 'move_to', 'dig'],
               max_actions=120, timeout_s=400)


def _try_craft_iron_item(inv, flags, rev, name, cost, sticks):
    """能做就返回子目标；缺料返回 ('need', deficit_ingots)；已有返回 None。"""
    if inv.get(name, 0) >= 1:
        return None
    if sticks and inv.get('stick', 0) < sticks:
        if _wood_planks(inv) < 2 and _wood_logs(inv) >= 1:
            return _sg('sg_craft_planks_gear', rev, 'obtain',
                       {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                       {'any': [
                           {'inventory_gte': {'oak_planks': 2}},
                           {'inventory_gte': {'birch_planks': 2}},
                       ]},
                       reason=f'{name} 要木板做棍', prefer=['craft'])
        if _wood_planks(inv) >= 2:
            return _sg('sg_craft_sticks_gear', rev, 'obtain',
                       {'kind': 'item', 'name': 'stick', 'count': 4},
                       {'inventory_gte': {'stick': sticks}},
                       reason=f'{name} 要木棍', prefer=['craft'])
        return ('need', cost)  # 没木头就先挖铁/钻石，跳过要棍的工具
    have = inv.get('iron_ingot', 0)
    raw = inv.get('raw_iron', 0) + inv.get('iron_ore', 0)
    if have >= cost and inv.get('stick', 0) >= sticks:
        table = _sg_ensure_table(inv, flags, rev, reason=f'{name} 需要工作台')
        if table:
            return table
        return _sg(f'sg_craft_{name}', rev, 'obtain',
                   {'kind': 'item', 'name': name, 'count': 1},
                   {'inventory_gte': {name: 1}},
                   reason=f'合成 {name}', prefer=['craft', 'place', 'equip'],
                   parent_id='story/iron_tools', max_actions=40)
    deficit = cost - have
    if raw >= deficit:
        return _sg_smelt_to(inv, flags, rev, cost, reason=f'烧铁做 {name}')
    return ('need', deficit)


def next_subgoal_after_iron_pickaxe(inv, flags, rev):
    """铁镐之后：路上做铁工具/防具，再下到钻石层挖钻。"""
    # 1) 能合成的铁装先做
    need_iron_for = None
    for name, cost, sticks in IRON_GEAR_QUEUE:
        got = _try_craft_iron_item(inv, flags, rev, name, cost, sticks)
        if got is None:
            continue
        if isinstance(got, dict):
            return got
        if isinstance(got, tuple) and got[0] == 'need':
            if name in IRON_GEAR_REQUIRED or need_iron_for is None:
                need_iron_for = (name, got[1])
            # 必做件缺铁：先补铁；可选件缺铁：可先去挖钻
            if name in IRON_GEAR_REQUIRED:
                break

    missing_required = [n for n in IRON_GEAR_REQUIRED if inv.get(n, 0) < 1]
    if missing_required and need_iron_for:
        name, deficit = need_iron_for
        return _sg_mine_more_iron(
            inv, flags, rev, need_raw=deficit,
            reason=f'挖铁做 {name}',
        )

    # 2) 钻石
    if inv.get('diamond', 0) < 1:
        if 'underground' not in flags:
            return _sg('sg_descend', rev, 'reach',
                       {'kind': 'pos', 'pos': [0, 45, 0], 'range': 8},
                       {'custom_flag': 'underground'},
                       reason='下矿找钻石', prefer=['dig', 'move_to', 'get_block', 'find_blocks'],
                       max_actions=200, timeout_s=600)
        if 'diamond_layer' not in flags:
            return _sg('sg_descend_diamond', rev, 'reach',
                       {'kind': 'pos', 'pos': [0, -58, 0], 'range': 12},
                       {'custom_flag': 'diamond_layer'},
                       reason='下到钻石层 y≈-58', prefer=['dig', 'move_to', 'find_blocks'],
                       max_actions=240, timeout_s=800)
        return _sg('sg_mine_diamond', rev, 'mine',
                   {'kind': 'block', 'names': ['diamond_ore', 'deepslate_diamond_ore']},
                   {'inventory_gte': {'diamond': 1}},
                   reason='挖掘钻石矿', prefer=['find_blocks', 'move_to', 'dig'],
                   parent_id='story/mine_diamond', max_actions=160, timeout_s=600)

    # 3) 钻石已有：再补可选铁装（有料就做，没料就收工）
    for name, cost, sticks in IRON_GEAR_QUEUE:
        if name in IRON_GEAR_REQUIRED:
            continue
        got = _try_craft_iron_item(inv, flags, rev, name, cost, sticks)
        if isinstance(got, dict):
            return got

    return None


def next_subgoal_tools_base(progress, *, need_iron=False):
    """木镐→石镐→下矿→煤/铁；need_iron 时继续熔炼、铁镐、铁装与钻石。"""
    inv = dict(progress.get('inventory_key') or {})
    deps = dict(progress.get('deps') or {})
    flags = set(progress.get('flags') or [])
    rev = int(progress.get('rev') or 0)

    if need_iron and inv.get('iron_pickaxe', 0) >= 1:
        return next_subgoal_after_iron_pickaxe(inv, flags, rev)
    if (not need_iron) and (
        'explored_cave' in flags
        or deps.get('mine_chain_done')
        or (
            (inv.get('coal', 0) >= 1 or inv.get('raw_iron', 0) >= 1)
            and 'underground' in flags
            and inv.get('stone_pickaxe', 0) >= 1
        )
    ):
        return None

    # 一旦有过石镐/已在下矿/已有矿产物：禁止掉回砍树（镐用坏了就重做石镐）
    # 重生后 flags/deps 常丢，靠背包痕迹（圆石≥3、生铁、钻石、铁装）保住矿期，避免又做木镐
    mining_phase = (
        inv.get('stone_pickaxe', 0) >= 1
        or inv.get('iron_pickaxe', 0) >= 1
        or deps.get('have_stone_pickaxe')
        or 'underground' in flags
        or inv.get('cobblestone', 0) >= 3
        or inv.get('raw_iron', 0) >= 1
        or inv.get('iron_ingot', 0) >= 1
        or inv.get('diamond', 0) >= 1
        or any(inv.get(k, 0) >= 1 for k in (
            'iron_sword', 'iron_shovel', 'iron_axe',
            'iron_boots', 'iron_helmet', 'iron_leggings', 'iron_chestplate',
        ))
    )

    # —— 铁器段（到铁镐为止）——
    if need_iron and mining_phase:
        # 石镐用坏：有圆石就重做，缺圆石就挖石，绝不砍树
        if inv.get('stone_pickaxe', 0) < 1 and inv.get('iron_pickaxe', 0) < 1:
            if inv.get('cobblestone', 0) >= 3 and inv.get('stick', 0) >= 2:
                # 地下/重生后常没工作台：先补台，避免 craft 空等 windowOpen
                if inv.get('crafting_table', 0) < 1 and not flags.intersection({'table_placed'}):
                    if _wood_planks(inv) < 4:
                        if _wood_logs(inv) >= 1:
                            return _sg('sg_craft_planks_repair', rev, 'obtain',
                                       {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                                       {'any': [
                                           {'inventory_gte': {'oak_planks': 4}},
                                           {'inventory_gte': {'birch_planks': 4}},
                                       ]},
                                       reason='重做石镐：原木合成木板做工作台', prefer=['craft'])
                        return _sg('sg_obtain_log_repair', rev, 'obtain',
                                   {'kind': 'item', 'name': 'oak_log', 'count': 1},
                                   {'any': [
                                       {'inventory_gte': {'oak_log': 1}},
                                       {'inventory_gte': {'birch_log': 1}},
                                       {'inventory_gte': {'spruce_log': 1}},
                                   ]},
                                   reason='重做石镐缺工作台：先砍原木', prefer=['find_blocks', 'move_to', 'dig'],
                                   max_actions=240, timeout_s=900)
                    return _sg('sg_craft_table_repair', rev, 'obtain',
                               {'kind': 'item', 'name': 'crafting_table', 'count': 1},
                               {'inventory_gte': {'crafting_table': 1}},
                               reason='重做石镐需要工作台', prefer=['craft'])
                return _sg('sg_recraft_stone_pickaxe', rev, 'obtain',
                           {'kind': 'item', 'name': 'stone_pickaxe', 'count': 1},
                           {'inventory_gte': {'stone_pickaxe': 1}},
                           reason='石镐坏了，重做石镐', prefer=['craft', 'place'],
                           max_actions=40)
            if inv.get('cobblestone', 0) < 3:
                return _sg('sg_mine_stone_repair', rev, 'mine',
                           {'kind': 'block', 'name': 'stone', 'count': 3},
                           {'inventory_gte': {'cobblestone': 3}},
                           reason='补圆石重做石镐', prefer=['find_blocks', 'dig'],
                           max_actions=60)
            if inv.get('stick', 0) < 2:
                # 用已有原木/木板做棍，不要再砍树
                if _wood_planks(inv) < 2 and _wood_logs(inv) >= 1:
                    return _sg('sg_craft_planks_repair', rev, 'obtain',
                               {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                               {'any': [
                                   {'inventory_gte': {'oak_planks': 2}},
                                   {'inventory_gte': {'birch_planks': 2}},
                               ]},
                               reason='有原木先合成木板做棍', prefer=['craft'])
                return _sg('sg_craft_sticks_repair', rev, 'obtain',
                           {'kind': 'item', 'name': 'stick', 'count': 4},
                           {'inventory_gte': {'stick': 2}},
                           reason='补木棍重做石镐', prefer=['craft'])

        if inv.get('iron_pickaxe', 0) < 1 and inv.get('iron_ingot', 0) >= 3 and inv.get('stick', 0) >= 2:
            if inv.get('crafting_table', 0) < 1 and not flags.intersection({'table_placed'}):
                return _sg('sg_craft_table_iron', rev, 'obtain',
                           {'kind': 'item', 'name': 'crafting_table', 'count': 1},
                           {'inventory_gte': {'crafting_table': 1}},
                           reason='铁镐需要工作台', prefer=['craft'])
            return _sg('sg_craft_iron_pickaxe', rev, 'obtain',
                       {'kind': 'item', 'name': 'iron_pickaxe', 'count': 1},
                       {'inventory_gte': {'iron_pickaxe': 1}},
                       reason='合成铁镐', prefer=['craft', 'place'],
                       parent_id='story/iron_tools', max_actions=50)

        if inv.get('iron_pickaxe', 0) < 1 and inv.get('iron_ingot', 0) < 3:
            if inv.get('raw_iron', 0) + inv.get('iron_ore', 0) < 3:
                if 'underground' not in flags:
                    return _sg('sg_descend', rev, 'reach',
                               {'kind': 'pos', 'pos': [0, 45, 0], 'range': 8},
                               {'custom_flag': 'underground'},
                               reason='阶梯下矿找铁（少进洞）', prefer=['dig', 'move_to', 'get_block', 'find_blocks'],
                               max_actions=200, timeout_s=600)
                return _sg('sg_mine_iron_ore', rev, 'mine',
                           {'kind': 'block', 'names': ['iron_ore', 'deepslate_iron_ore']},
                           {'inventory_gte': {'raw_iron': 3}},
                           reason='挖掘铁矿石', prefer=['find_blocks', 'move_to', 'dig'],
                           max_actions=120, timeout_s=400)
            return _sg_smelt_to(inv, flags, rev, 3, reason='熔炉烧炼生铁')

        if inv.get('iron_pickaxe', 0) < 1 and inv.get('stick', 0) < 2:
            if _wood_planks(inv) < 2:
                if _wood_logs(inv) >= 1:
                    return _sg('sg_craft_planks_for_sticks', rev, 'obtain',
                               {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                               {'any': [
                                   {'inventory_gte': {'oak_planks': 2}},
                                   {'inventory_gte': {'birch_planks': 2}},
                               ]},
                               reason='铁镐要棍：先把原木合成木板', prefer=['craft'])
                return _sg('sg_obtain_log_for_sticks', rev, 'obtain',
                           {'kind': 'item', 'name': 'oak_log', 'count': 1},
                           {'any': [
                               {'inventory_gte': {'oak_log': 1}},
                               {'inventory_gte': {'birch_log': 1}},
                               {'inventory_gte': {'spruce_log': 1}},
                           ]},
                           reason='铁镐要棍：缺木板，先砍原木', prefer=['find_blocks', 'move_to', 'dig'],
                           max_actions=120)
            return _sg('sg_craft_sticks_iron', rev, 'obtain',
                       {'kind': 'item', 'name': 'stick', 'count': 4},
                       {'inventory_gte': {'stick': 2}},
                       reason='铁镐要木棍', prefer=['craft'])

    # —— 石镐后的矿/探索（mine 终点）——
    if mining_phase and not need_iron:
        if 'underground' not in flags:
            return _sg('sg_descend', rev, 'reach',
                       {'kind': 'pos', 'pos': [0, 45, 0], 'range': 8},
                       {'custom_flag': 'underground'},
                       reason='阶梯下矿（少进洞）', prefer=['dig', 'move_to', 'get_block', 'find_blocks'],
                       max_actions=200, timeout_s=600)
        if inv.get('coal', 0) < 1 and inv.get('raw_iron', 0) < 1:
            return _sg('sg_mine_ore', rev, 'mine',
                       {'kind': 'block', 'names': ['coal_ore', 'iron_ore', 'deepslate_coal_ore', 'deepslate_iron_ore']},
                       {'any': [
                           {'inventory_gte': {'coal': 1}},
                           {'inventory_gte': {'raw_iron': 1}},
                           {'inventory_gte': {'iron_ore': 1}},
                       ]},
                       reason='地下挖煤/铁', prefer=['find_blocks', 'move_to', 'dig'],
                       max_actions=80)
        # 保守：铁器采数也不主动探危险洞穴；mine 任务有煤/铁即收工
        return None

    # —— 石镐 ——
    if inv.get('cobblestone', 0) >= 3 and inv.get('stick', 0) >= 2 and inv.get('stone_pickaxe', 0) < 1:
        return _sg('sg_craft_stone_pickaxe', rev, 'obtain',
                   {'kind': 'item', 'name': 'stone_pickaxe', 'count': 1},
                   {'inventory_gte': {'stone_pickaxe': 1}},
                   reason='合成石镐', prefer=['craft', 'place'],
                   parent_id='story/upgrade_tools')

    # —— 木镐后：先补木头储备，再挖石 ——
    if inv.get('wooden_pickaxe', 0) >= 1 or deps.get('have_wooden_pickaxe'):
        from actor.strategy.constants import WOOD_STOCK_LOGS, WOOD_STOCK_PLANKS
        planks_w = _wood_planks(inv)
        logs_w = _wood_logs(inv)
        wood_eq_w = planks_w + logs_w * 4
        # 尚未挖石：有原木先攒板；木头当量≥24 即可去挖石（勿为凑满 32 空刷找树）
        if (
            inv.get('cobblestone', 0) < 3
            and inv.get('stone_pickaxe', 0) < 1
        ):
            if logs_w >= 1 and planks_w < WOOD_STOCK_PLANKS:
                return _sg('sg_craft_planks_stock', rev, 'obtain',
                           {'kind': 'item', 'name': 'oak_planks', 'count': WOOD_STOCK_PLANKS},
                           {'any': [
                               {'inventory_gte': {'oak_planks': WOOD_STOCK_PLANKS}},
                               {'inventory_gte': {'birch_planks': WOOD_STOCK_PLANKS}},
                               {'inventory_gte': {'spruce_planks': WOOD_STOCK_PLANKS}},
                           ]},
                           reason='木镐后继续攒木板', prefer=['craft'])
            if wood_eq_w < 24 and logs_w < WOOD_STOCK_LOGS:
                return _sg('sg_obtain_log_stock', rev, 'obtain',
                           {'kind': 'item', 'name': 'oak_log', 'count': max(4, WOOD_STOCK_LOGS // 2)},
                           {'any': [
                               {'inventory_gte': {'oak_log': max(4, WOOD_STOCK_LOGS // 2)}},
                               {'inventory_gte': {'birch_log': max(4, WOOD_STOCK_LOGS // 2)}},
                               {'inventory_gte': {'spruce_log': max(4, WOOD_STOCK_LOGS // 2)}},
                               {'inventory_gte': {'oak_planks': 24}},
                               {'inventory_gte': {'spruce_planks': 24}},
                           ]},
                           reason='木镐后继续砍树囤木',
                           prefer=['move_to', 'find_blocks', 'dig'],
                           max_actions=80, timeout_s=180)
        if inv.get('cobblestone', 0) < 3:
            return _sg('sg_mine_stone', rev, 'mine',
                       {'kind': 'block', 'name': 'stone', 'count': 3},
                       {'inventory_gte': {'cobblestone': 3}},
                       reason='木镐挖石头', prefer=['find_blocks', 'move_to', 'dig'],
                       parent_id='story/mine_stone', max_actions=60)
        if inv.get('stick', 0) < 2:
            return _sg('sg_craft_sticks', rev, 'obtain',
                       {'kind': 'item', 'name': 'stick', 'count': 4},
                       {'inventory_gte': {'stick': 2}},
                       reason='合成木棍', prefer=['craft'])

    # —— 木镐材料（开局尽量囤木；材料齐则先做镐，勿空刷找树）——
    if inv.get('wooden_pickaxe', 0) < 1:
        from actor.strategy.constants import WOOD_STOCK_LOGS, WOOD_STOCK_PLANKS
        planks = _wood_planks(inv)
        logs = _wood_logs(inv)
        sticks = inv.get('stick', 0)
        table = inv.get('crafting_table', 0)
        wood_eq = planks + logs * 4
        # 有原木先合成木板（勿空刷砍树 / 无板却去 craft 台）
        if logs >= 1 and planks < 4:
            return _sg('sg_craft_planks_for_tools', rev, 'obtain',
                       {'kind': 'item', 'name': 'oak_planks', 'count': 4},
                       {'any': [
                           {'inventory_gte': {'oak_planks': 4}},
                           {'inventory_gte': {'birch_planks': 4}},
                           {'inventory_gte': {'spruce_planks': 4}},
                       ]},
                       reason='原木先合成木板', prefer=['craft'])
        # 台+棍+板已够：先合成木镐，剩余木头当储备
        if table >= 1 and sticks >= 2 and planks >= 3:
            return _sg('sg_craft_wooden_pickaxe', rev, 'obtain',
                       {'kind': 'item', 'name': 'wooden_pickaxe', 'count': 1},
                       {'inventory_gte': {'wooden_pickaxe': 1}},
                       reason='材料齐，先合成木镐', prefer=['craft', 'place'],
                       parent_id='story/upgrade_tools', max_actions=50)
        if table < 1 and planks >= 4:
            return _sg('sg_craft_table_for_tools', rev, 'obtain',
                       {'kind': 'item', 'name': 'crafting_table', 'count': 1},
                       {'inventory_gte': {'crafting_table': 1}},
                       reason='镐需要工作台', prefer=['craft'])
        if sticks < 2 and planks >= 2:
            return _sg('sg_craft_sticks_early', rev, 'obtain',
                       {'kind': 'item', 'name': 'stick', 'count': 4},
                       {'inventory_gte': {'stick': 2}},
                       reason='合成木棍', prefer=['craft'])
        # 继续囤板（有原木）
        if logs >= 1 and planks < WOOD_STOCK_PLANKS:
            return _sg('sg_craft_planks_for_tools', rev, 'obtain',
                       {'kind': 'item', 'name': 'oak_planks', 'count': WOOD_STOCK_PLANKS},
                       {'any': [
                           {'inventory_gte': {'oak_planks': WOOD_STOCK_PLANKS}},
                           {'inventory_gte': {'birch_planks': WOOD_STOCK_PLANKS}},
                           {'inventory_gte': {'spruce_planks': WOOD_STOCK_PLANKS}},
                       ]},
                       reason='攒木板（开局储备）', prefer=['craft'])
        # 木头不足再砍（囤到 WOOD_STOCK；有 6 根原木即可先做镐，完成条件放宽）
        if wood_eq < WOOD_STOCK_PLANKS and logs < WOOD_STOCK_LOGS:
            need_logs = max(6, WOOD_STOCK_LOGS // 2)
            return _sg('sg_obtain_log_tools', rev, 'obtain',
                       {'kind': 'item', 'name': 'oak_log', 'count': need_logs},
                       {'any': [
                           {'inventory_gte': {'oak_log': need_logs}},
                           {'inventory_gte': {'birch_log': need_logs}},
                           {'inventory_gte': {'spruce_log': need_logs}},
                           {'inventory_gte': {'oak_planks': WOOD_STOCK_PLANKS}},
                           {'inventory_gte': {'spruce_planks': WOOD_STOCK_PLANKS}},
                           {'inventory_gte': {'wooden_pickaxe': 1}},
                       ]},
                       reason='开局砍树多囤木头',
                       prefer=['move_to', 'find_blocks', 'dig', 'craft'],
                       max_actions=120, timeout_s=240)
        if planks >= 3 and sticks >= 2:
            return _sg('sg_craft_wooden_pickaxe', rev, 'obtain',
                       {'kind': 'item', 'name': 'wooden_pickaxe', 'count': 1},
                       {'inventory_gte': {'wooden_pickaxe': 1}},
                       reason='合成木镐', prefer=['craft', 'place'],
                       parent_id='story/upgrade_tools', max_actions=50)
        return _sg('sg_obtain_log_tools', rev, 'obtain',
                   {'kind': 'item', 'name': 'oak_log', 'count': 1},
                   {'any': [
                       {'inventory_gte': {'oak_log': 1}},
                       {'inventory_gte': {'birch_log': 1}},
                       {'inventory_gte': {'spruce_log': 1}},
                   ]},
                   reason='材料不足再砍树', prefer=['move_to', 'find_blocks', 'dig'],
                   max_actions=40)

    return _sg('sg_fallback_wood', rev, 'obtain',
               {'kind': 'item', 'name': 'wooden_pickaxe', 'count': 1},
               {'inventory_gte': {'wooden_pickaxe': 1}},
               reason='兜底木镐', prefer=['craft', 'dig'])


def next_subgoal_obsidian_phase(inv, flags, rev):
    """铁镐之后：铁桶 → 岩浆桶 → 放岩浆/取水 → 浇成黑曜石。"""
    flags = set(flags or [])
    # —— 岩浆桶（计分 lava_bucket）——
    if 'got_lava_bucket' not in flags and inv.get('lava_bucket', 0) < 1:
        if inv.get('bucket', 0) < 1 and inv.get('water_bucket', 0) < 1:
            if inv.get('iron_ingot', 0) < 3:
                have_metal = inv.get('raw_iron', 0) + inv.get('iron_ingot', 0)
                if have_metal < 3:
                    return _sg_mine_more_iron(
                        inv, flags, rev, need_raw=max(1, 3 - have_metal),
                        reason='挖铁做桶',
                    )
                return _sg_smelt_to(inv, flags, rev, 3, reason='烧铁做桶')
            table = _sg_ensure_table(inv, flags, rev, reason='铁桶需要工作台')
            if table:
                return table
            return _sg('sg_craft_bucket', rev, 'obtain',
                       {'kind': 'item', 'name': 'bucket', 'count': 1},
                       {'inventory_gte': {'bucket': 1}},
                       reason='合成铁桶', prefer=['craft', 'place'],
                       parent_id='story/lava_bucket', max_actions=40)
        if inv.get('water_bucket', 0) >= 1:
            # 先把水倒掉腾出空桶（倒在浇筑台石头上）
            return _sg('sg_empty_water_bucket', rev, 'interact',
                       {'kind': 'block', 'names': ['stone', 'dirt', 'cobblestone']},
                       {'inventory_gte': {'bucket': 1}},
                       reason='倒掉水桶腾出空桶', prefer=['find_blocks', 'move_to', 'interact'],
                       parent_id='story/lava_bucket', max_actions=40)
        return _sg('sg_scoop_lava', rev, 'obtain',
                   {'kind': 'item', 'name': 'lava_bucket', 'count': 1},
                   {'any': [
                       {'inventory_gte': {'lava_bucket': 1}},
                       {'custom_flag': 'got_lava_bucket'},
                   ]},
                   reason='空桶装岩浆', prefer=['find_blocks', 'move_to', 'interact'],
                   parent_id='story/lava_bucket', max_actions=80, timeout_s=300)

    # —— 黑曜石（计分 form_obsidian）——
    if 'formed_obsidian' not in flags and inv.get('obsidian', 0) < 1:
        if inv.get('water_bucket', 0) < 1:
            if inv.get('lava_bucket', 0) >= 1:
                return _sg('sg_place_lava', rev, 'interact',
                           {'kind': 'block', 'names': ['stone', 'dirt', 'cobblestone']},
                           {'inventory_gte': {'bucket': 1}},
                           reason='放下岩浆腾出空桶', prefer=['find_blocks', 'move_to', 'interact'],
                           parent_id='story/form_obsidian', max_actions=60)
            if inv.get('bucket', 0) < 1:
                table = _sg_ensure_table(inv, flags, rev, reason='再做一只桶')
                if table:
                    return table
                if inv.get('iron_ingot', 0) < 3:
                    return _sg_smelt_to(inv, flags, rev, 3, reason='烧铁再做桶')
                return _sg('sg_craft_bucket', rev, 'obtain',
                           {'kind': 'item', 'name': 'bucket', 'count': 1},
                           {'inventory_gte': {'bucket': 1}},
                           reason='合成铁桶（浇水用）', prefer=['craft', 'place'],
                           parent_id='story/form_obsidian', max_actions=40)
            return _sg('sg_scoop_water', rev, 'obtain',
                       {'kind': 'item', 'name': 'water_bucket', 'count': 1},
                       {'inventory_gte': {'water_bucket': 1}},
                       reason='空桶装水', prefer=['find_blocks', 'move_to', 'interact'],
                       parent_id='story/form_obsidian', max_actions=80, timeout_s=300)
        return _sg('sg_form_obsidian', rev, 'interact',
                   {'kind': 'block', 'names': ['lava']},
                   {'custom_flag': 'formed_obsidian'},
                   reason='水浇岩浆成黑曜石', prefer=['find_blocks', 'move_to', 'interact'],
                   parent_id='story/form_obsidian', max_actions=80, timeout_s=300)
    return None


def next_subgoal_portal_phase(inv, flags, rev):
    """黑曜石之后：浇满最小门框（10 块）→ 打火石 → 点火。"""
    flags = set(flags or [])
    if 'lit_nether_portal' in flags:
        return None

    if 'portal_frame_ready' not in flags:
        # 框上已有待浇岩浆 → 先装水再浇，禁止继续倒岩浆
        if 'portal_lava_waiting' in flags:
            if inv.get('water_bucket', 0) >= 1:
                return _sg('sg_cast_portal_obsidian', rev, 'interact',
                           {'kind': 'block', 'names': ['lava']},
                           {'any': [
                               {'custom_flag': 'portal_frame_ready'},
                               {'inventory_gte': {'bucket': 1}},
                           ]},
                           reason='水浇门框岩浆成曜石', prefer=['find_blocks', 'move_to', 'interact'],
                           parent_id='story/nether_portal', max_actions=40)
            if inv.get('lava_bucket', 0) >= 1:
                # 误拿岩浆：先倒到非门框处腾桶——复用放岩浆
                return _sg('sg_place_lava', rev, 'interact',
                           {'kind': 'block', 'names': ['stone', 'dirt', 'cobblestone']},
                           {'inventory_gte': {'bucket': 1}},
                           reason='腾出空桶去装水浇门', prefer=['find_blocks', 'move_to', 'interact'],
                           parent_id='story/nether_portal', max_actions=40)
            if inv.get('bucket', 0) >= 1:
                return _sg('sg_scoop_water', rev, 'obtain',
                           {'kind': 'item', 'name': 'water_bucket', 'count': 1},
                           {'inventory_gte': {'water_bucket': 1}},
                           reason='装水浇门框岩浆', prefer=['find_blocks', 'move_to', 'interact'],
                           parent_id='story/nether_portal', max_actions=60)
        if inv.get('lava_bucket', 0) >= 1:
            return _sg('sg_place_lava_portal', rev, 'interact',
                       {'kind': 'block', 'names': ['portal_slot']},
                       {'custom_flag': 'portal_lava_waiting'},
                       reason='岩浆倒进门框空位', prefer=['find_blocks', 'move_to', 'interact'],
                       parent_id='story/nether_portal', max_actions=40)
        if inv.get('water_bucket', 0) >= 1:
            # 有水无待浇岩浆：倒掉腾空桶再去装岩浆
            return _sg('sg_empty_water_bucket', rev, 'interact',
                       {'kind': 'block', 'names': ['stone', 'dirt', 'cobblestone']},
                       {'inventory_gte': {'bucket': 1}},
                       reason='倒水腾桶再装岩浆浇门', prefer=['find_blocks', 'move_to', 'interact'],
                       parent_id='story/nether_portal', max_actions=40)
        if inv.get('bucket', 0) < 1:
            if inv.get('iron_ingot', 0) < 3:
                have_metal = inv.get('raw_iron', 0) + inv.get('iron_ingot', 0)
                if have_metal < 3:
                    return _sg_mine_more_iron(
                        inv, flags, rev, need_raw=max(1, 3 - have_metal),
                        reason='挖铁做桶浇门',
                    )
                return _sg_smelt_to(inv, flags, rev, 3, reason='烧铁做桶浇门')
            table = _sg_ensure_table(inv, flags, rev, reason='铁桶需要工作台')
            if table:
                return table
            return _sg('sg_craft_bucket', rev, 'obtain',
                       {'kind': 'item', 'name': 'bucket', 'count': 1},
                       {'inventory_gte': {'bucket': 1}},
                       reason='合成铁桶浇门', prefer=['craft', 'place'],
                       parent_id='story/nether_portal', max_actions=40)
        return _sg('sg_scoop_lava_portal', rev, 'obtain',
                   {'kind': 'item', 'name': 'lava_bucket', 'count': 1},
                   {'inventory_gte': {'lava_bucket': 1}},
                   reason='岩浆泉装桶浇门框', prefer=['find_blocks', 'move_to', 'interact'],
                   parent_id='story/nether_portal', max_actions=60)

    # 门框齐：打火石 + 点火（mock：有燧石即可合成，铁锭可选）
    if inv.get('flint_and_steel', 0) < 1:
        if inv.get('flint', 0) < 1:
            return _sg('sg_obtain_flint', rev, 'mine',
                       {'kind': 'block', 'name': 'gravel', 'count': 1},
                       {'inventory_gte': {'flint': 1}},
                       reason='挖砾石得燧石', prefer=['find_blocks', 'move_to', 'dig'],
                       parent_id='story/nether_portal', max_actions=40)
        return _sg('sg_craft_flint_and_steel', rev, 'obtain',
                   {'kind': 'item', 'name': 'flint_and_steel', 'count': 1},
                   {'inventory_gte': {'flint_and_steel': 1}},
                   reason='合成打火石', prefer=['craft'],
                   parent_id='story/nether_portal', max_actions=40)

    return _sg('sg_light_nether_portal', rev, 'interact',
               {'kind': 'block', 'names': ['obsidian']},
               {'custom_flag': 'lit_nether_portal'},
               reason='打火石点燃地狱门', prefer=['find_blocks', 'move_to', 'interact'],
               parent_id='story/nether_portal', max_actions=40, timeout_s=180)


def _iron_line_done(inv):
    inv = inv or {}
    return (
        inv.get('iron_pickaxe', 0) >= 1
        and inv.get('diamond', 0) >= 1
        and inv.get('iron_sword', 0) >= 1
        and inv.get('iron_boots', 0) >= 1
        and inv.get('iron_helmet', 0) >= 1
    )


def next_subgoal(progress, report=None, *, task=TASK_TABLE):
    if task == TASK_TABLE:
        return next_subgoal_table(progress, report)
    if task == TASK_IRON:
        return next_subgoal_tools_base(progress, need_iron=True)
    inv = dict(progress.get('inventory_key') or {})
    flags = set(progress.get('flags') or [])
    rev = int(progress.get('rev') or 0)
    if task == TASK_OBSIDIAN:
        if inv.get('iron_pickaxe', 0) < 1:
            return next_subgoal_tools_base(progress, need_iron=True)
        return next_subgoal_obsidian_phase(inv, flags, rev)
    if task == TASK_PORTAL:
        if inv.get('iron_pickaxe', 0) < 1:
            return next_subgoal_tools_base(progress, need_iron=True)
        obs = next_subgoal_obsidian_phase(inv, flags, rev)
        if obs is not None:
            return obs
        return next_subgoal_portal_phase(inv, flags, rev)
    if task == TASK_STORY:
        # 整条线：铁镐→铁装→钻石 → 岩浆桶→黑曜石 → 浇门→点火
        if not _iron_line_done(inv):
            return next_subgoal_tools_base(progress, need_iron=True)
        obs = next_subgoal_obsidian_phase(inv, flags, rev)
        if obs is not None:
            return obs
        return next_subgoal_portal_phase(inv, flags, rev)
    return next_subgoal_tools_base(progress, need_iron=False)


def task_complete(progress, world_inv, flags, *, task=TASK_TABLE):
    inv = world_inv or {}
    flags = set(flags or [])
    if task == TASK_TABLE:
        return inv.get('crafting_table', 0) >= 1
    if task == TASK_IRON:
        return _iron_line_done(inv)
    if task == TASK_OBSIDIAN:
        return 'got_lava_bucket' in flags and 'formed_obsidian' in flags
    if task == TASK_PORTAL:
        return 'lit_nether_portal' in flags
    if task == TASK_STORY:
        return (
            _iron_line_done(inv)
            and 'got_lava_bucket' in flags
            and 'formed_obsidian' in flags
            and 'lit_nether_portal' in flags
        )
    return (
        'explored_cave' in flags
        or (
            (inv.get('coal', 0) >= 1 or inv.get('raw_iron', 0) >= 1)
            and 'underground' in flags
            and inv.get('stone_pickaxe', 0) >= 1
        )
    )
