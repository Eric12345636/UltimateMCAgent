"""离线 Mock 世界：工作台链 + 挖矿/下矿/地底矿脉。"""
from __future__ import annotations

import copy
import math


def _dist(a, b):
    return math.sqrt(sum((float(a[i]) - float(b[i])) ** 2 for i in range(3)))


# dig 掉落
DIG_DROPS = {
    'oak_log': ('oak_log', 1),
    'birch_log': ('birch_log', 1),
    'spruce_log': ('spruce_log', 1),
    'stone': ('cobblestone', 1),
    'cobblestone': ('cobblestone', 1),
    'dirt': ('dirt', 1),
    'grass_block': ('dirt', 1),
    'gravel': ('flint', 1),
    'coal_ore': ('coal', 1),
    'deepslate_coal_ore': ('coal', 1),
    'iron_ore': ('raw_iron', 1),
    'deepslate_iron_ore': ('raw_iron', 1),
    'diamond_ore': ('diamond', 1),
    'deepslate_diamond_ore': ('diamond', 1),
    'obsidian': ('obsidian', 1),
}


def portal_frame_offsets():
    """最小地狱门框（无四角）：宽4高5 → 10 块。相对 portal_origin 的 (dx, dy)。"""
    return (
        (1, 0), (2, 0),
        (0, 1), (0, 2), (0, 3),
        (3, 1), (3, 2), (3, 3),
        (1, 4), (2, 4),
    )


def portal_interior_offsets():
    """门内 2×3，相对 portal_origin。"""
    return tuple((x, y) for x in (1, 2) for y in (1, 2, 3))


class MockWorld:
    """极简方块/背包模拟，动作语义贴近赛事 API。"""

    def __init__(self, *, seed=0, scenario='table'):
        self.seed = seed
        self.scenario = scenario
        # mine 场景出生在保护圈外；出生点必须与地形 ox/oz 对齐，否则竖井错位会空挖
        ox = seed % 3
        oz = seed % 2
        self.pos = (
            [120.0 + ox, 64.0, 70.0 + oz] if scenario == 'mine' else [10.0, 64.0, 0.0]
        )
        self.dim = 'overworld'
        self.health = 20
        self.food = 20
        self.oxygen = 20
        self.ready = True
        self.on_ground = True
        self.hand = None
        self.empty_slots = 36
        self.inventory = {}
        self.blocks = []
        self.portal_origin = None  # [bx, by, bz] 门框左下角
        self.lava_springs = set()  # 无限岩浆泉坐标
        self.water_springs = set()  # 无限水泉（浇门反复装水）
        self._build_terrain(seed, scenario)

    def _build_terrain(self, seed, scenario):
        ox = seed % 3
        oz = seed % 2
        if scenario != 'mine':
            for p in (
                [18, 65, 2], [18, 66, 2], [18, 67, 2], [19, 65, 2],
                [19, 66, 2], [20, 65, 2], [17, 65, 2], [18, 65, 3],
            ):
                self.blocks.append({'name': 'oak_log', 'pos': [p[0] + ox, p[1], p[2] + oz]})
            self.blocks.append({'name': 'dirt', 'pos': [10, 63, 0]})
            self.blocks.append({'name': 'grass_block', 'pos': [11, 63, 0]})
            return

        x0, z0 = 120 + ox, 70 + oz
        # 橡树
        for p in (
            [4, 65, 2], [4, 66, 2], [4, 67, 2], [5, 65, 2],
            [5, 66, 2], [6, 65, 2], [3, 65, 2], [4, 65, 3],
        ):
            self.blocks.append({'name': 'oak_log', 'pos': [x0 + p[0], p[1], z0 + p[2]]})
        # 竖井贯通地表→钻石层，避免铁层往下深降挖空；矿脉用 _ore 覆盖同格石头
        index = {}
        def _put(name, pos, *, replace=False):
            key = (int(pos[0]), int(pos[1]), int(pos[2]))
            if key in index:
                if not replace:
                    return
                self.blocks[index[key]]['name'] = name
                return
            index[key] = len(self.blocks)
            self.blocks.append({'name': name, 'pos': [key[0], key[1], key[2]]})

        def _ore(name, pos):
            _put(name, pos, replace=True)

        for y in range(-60, 64):
            _put('dirt' if y >= 62 else 'stone', [x0, y, z0])
            _put('stone', [x0 + 1, y, z0])
            _put('stone', [x0, y, z0 + 1])
        # 出生点附近浅层平台（不灌满竖井旁，以免干扰追矿）
        for dx in range(2, 8):
            for dz in range(0, 4):
                _put('dirt', [x0 + dx, 63, z0 + dz])
                _put('stone', [x0 + dx, 62, z0 + dz])
                _put('stone', [x0 + dx, 61, z0 + dz])
        # 煤/铁/钻
        _ore('coal_ore', [x0 + 1, 45 + (seed % 3), z0])
        _ore('coal_ore', [x0 + 1, 44 + (seed % 3), z0])
        _ore('coal_ore', [x0 - 1, 46, z0])
        _ore('coal_ore', [x0 + 2, 16, z0 + 1])
        for dx, dy, dz in (
            (0, 42, 1), (2, 41, 0), (2, 40, 0), (3, 42, 0),
            (1, 16, 1), (2, 16, 0), (3, 15, 0), (4, 16, 1),
            (-1, 15, 0), (0, 14, 2), (5, 16, 0), (6, 15, 1),
            (1, 15, -1), (2, 14, 2), (3, 16, 2), (4, 15, -1),
            (0, -58, 1), (1, -58, 0), (2, -57, 0), (3, -58, 1),
            (4, -58, 2), (5, -57, 1), (2, -56, 2), (6, -58, 0),
        ):
            _ore('iron_ore', [x0 + dx, dy, z0 + dz])
        # 鱼骨东向矿脉：避免空挖空气
        for i in range(1, 28):
            _put('stone', [x0 + i, 16, z0])
            _put('stone', [x0 + i, 17, z0])
            if i % 2 == 0:
                _ore('iron_ore', [x0 + i, 16, z0 + 1])
            if i % 5 == 0:
                _ore('coal_ore', [x0 + i, 16, z0 - 1])
        for i in range(1, 20):
            _put('stone', [x0 + i, -58, z0])
            _put('stone', [x0 + i, -57, z0])
            if i % 3 == 0:
                _ore('diamond_ore', [x0 + i, -58, z0 + 1])
            if i % 2 == 0:
                _ore('iron_ore', [x0 + i, -58, z0 - 1])
            if i % 4 == 0:
                _ore('coal_ore', [x0 + i, -58, z0 + 2])
        _ore('diamond_ore', [x0 + 1, -58, z0 + 2])
        _ore('diamond_ore', [x0 + 2, -59, z0 + 1])
        _ore('deepslate_diamond_ore', [x0 + 3, -58, z0])
        # 钻石层补煤：做桶/补烧时不必先回升鱼骨层
        _ore('coal_ore', [x0 + 2, -57, z0 + 2])
        _ore('coal_ore', [x0 + 4, -58, z0 + 3])
        _ore('deepslate_coal_ore', [x0 + 5, -59, z0 + 1])
        # 露天石头（木镐开局）
        for i in range(6):
            _put('dirt', [x0 + 8 + i, 63, z0 + 1])
            _put('stone', [x0 + 8 + i, 64, z0 + 1])
        # 地表流体：水池 + 岩浆池（桶/黑曜石链）；岩浆搁在石头上防沉
        for dx, dz in ((10, 5), (11, 5), (10, 6)):
            _put('stone', [x0 + dx, 62, z0 + dz])
            _put('water', [x0 + dx, 63, z0 + dz])
            self.water_springs.add((x0 + dx, 63, z0 + dz))
        for dx, dz in ((14, 5), (15, 5), (14, 6)):
            _put('stone', [x0 + dx, 62, z0 + dz])
            _put('lava', [x0 + dx, 63, z0 + dz])
        # 铁层旁也放一组，避免下矿后半径内搜不到地表流体
        _put('stone', [x0 + 8, 15, z0 + 2])
        _put('lava', [x0 + 8, 16, z0 + 2])
        _put('stone', [x0 + 9, 15, z0 + 2])
        _put('lava', [x0 + 9, 16, z0 + 2])
        _put('stone', [x0 + 8, 15, z0 - 2])
        _put('water', [x0 + 8, 16, z0 - 2])
        self.water_springs.add((x0 + 8, 16, z0 - 2))
        _put('stone', [x0 + 9, 15, z0 - 2])
        _put('water', [x0 + 9, 16, z0 - 2])
        self.water_springs.add((x0 + 9, 16, z0 - 2))
        # 浇筑台（铁层 + 地表）
        _put('stone', [x0 + 10, 16, z0 + 3])
        _put('stone', [x0 + 11, 16, z0 + 3])
        _put('stone', [x0 + 12, 63, z0 + 8])
        _put('stone', [x0 + 13, 63, z0 + 8])
        _put('stone', [x0 + 12, 63, z0 + 9])
        # 无限岩浆泉（地表）：舀走后立刻回填，供浇门框
        for dx, dz in ((16, 5), (17, 5), (16, 6)):
            _put('stone', [x0 + dx, 62, z0 + dz])
            _put('lava', [x0 + dx, 63, z0 + dz], replace=True)
            self.lava_springs.add((x0 + dx, 63, z0 + dz))
        # 地狱门浇筑台：门框立在 y=64，脚下石台；旁放砾石打火石
        bx, by, bz = x0 + 18, 64, z0 + 12
        self.portal_origin = [bx, by, bz]
        for dx in range(0, 4):
            _put('stone', [bx + dx, by - 1, bz])
            _put('stone', [bx + dx, by - 1, bz + 1])
        for i in range(3):
            _put('gravel', [bx + 5 + i, 63, bz], replace=True)

    def portal_frame_positions(self):
        origin = self.portal_origin
        if not origin:
            return []
        bx, by, bz = origin
        return [[bx + dx, by + dy, bz] for dx, dy in portal_frame_offsets()]

    def portal_empty_slots(self):
        out = []
        for pos in self.portal_frame_positions():
            _, b = self._find_block(pos)
            if b is None or b['name'] in {'air', 'cave_air'}:
                out.append(list(pos))
        return out

    def count_portal_obsidian(self):
        n = 0
        for pos in self.portal_frame_positions():
            _, b = self._find_block(pos)
            if b and b['name'] == 'obsidian':
                n += 1
        return n

    def portal_frame_ready(self):
        return self.count_portal_obsidian() >= len(portal_frame_offsets())

    def _light_nether_portal(self):
        """框齐则填满内部门，返回 lit 信息。"""
        if not self.portal_origin:
            raise RuntimeError('no_portal_pad')
        if not self.portal_frame_ready():
            raise RuntimeError('incomplete_portal')
        bx, by, bz = self.portal_origin
        lit = []
        for dx, dy in portal_interior_offsets():
            pos = [bx + dx, by + dy, bz]
            idx, b = self._find_block(pos)
            if b and b['name'] == 'nether_portal':
                lit.append(pos)
                continue
            if b:
                self.blocks[idx]['name'] = 'nether_portal'
            else:
                self.blocks.append({'name': 'nether_portal', 'pos': pos})
            lit.append(pos)
        return {'changed': True, 'lit': 'nether_portal', 'positions': lit}

    def snapshot_status(self):
        return {
            'pos': list(self.pos),
            'dim': self.dim,
            'health': self.health,
            'food': self.food,
            'oxygen': self.oxygen,
            'ready': self.ready,
            'alive': True,
            'on_ground': self.on_ground,
            'in_water': bool(getattr(self, 'in_water', False)),
            'submerged': bool(getattr(self, 'submerged', False)),
            'hand': self.hand,
            'empty_slots': self.empty_slots,
        }

    def snapshot_inventory(self):
        return dict(self.inventory)

    def list_blocks(self, name=None, radius=32):
        names = None
        if isinstance(name, (list, tuple)):
            names = set(name)
        elif isinstance(name, str):
            names = {name}
        out = []
        for b in self.blocks:
            if names and b['name'] not in names:
                continue
            d = _dist(self.pos, b['pos'])
            if d <= radius:
                out.append({
                    'name': b['name'],
                    'pos': list(b['pos']),
                    'dist': round(d, 3),
                })
        out.sort(key=lambda x: x['dist'])
        return out

    def _inv_add(self, item, n=1):
        self.inventory[item] = int(self.inventory.get(item, 0)) + n

    def _inv_take(self, item, n):
        have = int(self.inventory.get(item, 0))
        if have < n:
            return False
        left = have - n
        if left <= 0:
            self.inventory.pop(item, None)
        else:
            self.inventory[item] = left
        return True

    def _find_block(self, pos):
        ip = [int(round(float(pos[0]))), int(round(float(pos[1]))), int(round(float(pos[2])))]
        for i, b in enumerate(self.blocks):
            if list(b['pos']) == ip or list(b['pos']) == list(pos):
                return i, b
        return None, None

    def execute(self, action, args):
        args = dict(args or {})
        if action == 'status':
            return self.snapshot_status()
        if action == 'inventory':
            return {
                'items': [{'name': k, 'count': v} for k, v in self.inventory.items()],
                'empty_slots': self.empty_slots,
            }
        if action == 'wait':
            return {'waited': float(args.get('seconds', 1))}
        if action == 'find_blocks':
            types = args.get('types')
            name = args.get('name') or args.get('target') or args.get('match')
            if types:
                name = types
            radius = float(args.get('radius') or args.get('max_distance') or 32)
            want_names = set(name) if isinstance(name, (list, tuple)) else ({name} if name else None)
            # 虚拟候选：未浇满的门框空位
            if want_names and 'portal_slot' in want_names:
                slots = []
                for pos in self.portal_empty_slots():
                    d = _dist(self.pos, pos)
                    if d <= radius:
                        slots.append({'name': 'portal_slot', 'pos': list(pos), 'dist': round(d, 3)})
                slots.sort(key=lambda x: x['dist'])
                return {'blocks': slots[: int(args.get('limit') or 20)], 'count': len(slots)}
            blocks = self.list_blocks(name=name, radius=radius)
            return {'blocks': blocks[: int(args.get('limit') or 20)], 'count': len(blocks)}
        if action == 'get_block':
            pos = args.get('pos')
            _, b = self._find_block(pos)
            if b:
                return {'name': b['name'], 'pos': list(b['pos'])}
            return {'name': 'air', 'pos': list(pos)}
        if action == 'move_to':
            pos = args.get('pos')
            if not pos:
                raise RuntimeError('move_to requires pos')
            self.pos = [float(pos[0]) + 0.5, float(pos[1]), float(pos[2]) + 0.5]
            return {'arrived': True, 'pos': list(self.pos)}
        if action == 'equip':
            item = args.get('item') or args.get('name')
            slot = args.get('slot') or 'hand'
            if item and self.inventory.get(item, 0) >= 1:
                if slot in {None, 'hand'}:
                    self.hand = item
                return {'equipped': item, 'slot': slot}
            raise RuntimeError('missing_item')
        if action == 'dig':
            pos = args.get('pos')
            if not pos:
                raise RuntimeError('dig requires pos')
            if _dist(self.pos, pos) > 5.5:
                raise RuntimeError('too_far')
            i, b = self._find_block(pos)
            if b is None:
                raise RuntimeError('block_absent')
            name = b['name']
            ip = [int(round(float(pos[0]))), int(round(float(pos[1]))), int(round(float(pos[2])))]
            # 简单工具门闩：石头类需要镐
            need_pick = name in {
                'stone', 'cobblestone', 'coal_ore', 'iron_ore',
                'deepslate_coal_ore', 'deepslate_iron_ore',
                'diamond_ore', 'deepslate_diamond_ore',
            }
            if need_pick and self.hand not in {'wooden_pickaxe', 'stone_pickaxe', 'iron_pickaxe'}:
                # 若背包有镐则自动装备（mock 宽松）
                for pick in ('iron_pickaxe', 'stone_pickaxe', 'wooden_pickaxe'):
                    if self.inventory.get(pick, 0) >= 1:
                        self.hand = pick
                        break
                else:
                    raise RuntimeError('missing_tool')
            if name in {'iron_ore', 'deepslate_iron_ore'} and self.hand == 'wooden_pickaxe':
                raise RuntimeError('missing_tool')
            if name in {'diamond_ore', 'deepslate_diamond_ore'} and self.hand != 'iron_pickaxe':
                if self.inventory.get('iron_pickaxe', 0) >= 1:
                    self.hand = 'iron_pickaxe'
                else:
                    raise RuntimeError('missing_tool')
            self.blocks.pop(i)
            drop = DIG_DROPS.get(name)
            if args.get('collect', True) and drop:
                self._inv_add(drop[0], drop[1])
            # 挖脚下/邻格同层则落到该格（模拟竖井下挖）
            foot_y = int(math.floor(float(self.pos[1])) - 1)
            if ip[1] == foot_y and abs(ip[0] + 0.5 - float(self.pos[0])) <= 1.6 and abs(ip[2] + 0.5 - float(self.pos[2])) <= 1.6:
                self.pos = [ip[0] + 0.5, float(ip[1]), ip[2] + 0.5]
            return {'dug': True, 'name': name, 'pos': list(ip)}
        if action == 'craft':
            item = args.get('item') or args.get('name')
            count = int(args.get('count', 1) or 1)
            if item == 'oak_planks':
                need_logs = (count + 3) // 4
                if not self._inv_take('oak_log', need_logs):
                    raise RuntimeError('missing_ingredients')
                gained = need_logs * 4
                self._inv_add('oak_planks', gained)
                return {'crafted': 'oak_planks', 'count': gained}
            if item == 'crafting_table':
                if not self._inv_take('oak_planks', 4 * count):
                    raise RuntimeError('missing_ingredients')
                self._inv_add('crafting_table', count)
                return {'crafted': 'crafting_table', 'count': count}
            if item == 'stick':
                # 2 planks -> 4 sticks; craft once per 4 sticks requested
                batches = max(1, (count + 3) // 4)
                if not self._inv_take('oak_planks', 2 * batches):
                    raise RuntimeError('missing_ingredients')
                gained = 4 * batches
                self._inv_add('stick', gained)
                return {'crafted': 'stick', 'count': gained}
            if item == 'wooden_pickaxe':
                if self.inventory.get('oak_planks', 0) < 3 or self.inventory.get('stick', 0) < 2:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('oak_planks', 3)
                self._inv_take('stick', 2)
                self._inv_add('wooden_pickaxe', 1)
                self.hand = 'wooden_pickaxe'
                return {'crafted': 'wooden_pickaxe', 'count': 1}
            if item == 'stone_pickaxe':
                if self.inventory.get('cobblestone', 0) < 3 or self.inventory.get('stick', 0) < 2:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('cobblestone', 3)
                self._inv_take('stick', 2)
                self._inv_add('stone_pickaxe', 1)
                self.hand = 'stone_pickaxe'
                return {'crafted': 'stone_pickaxe', 'count': 1}
            if item == 'furnace':
                if self.inventory.get('cobblestone', 0) < 8:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('cobblestone', 8)
                self._inv_add('furnace', 1)
                return {'crafted': 'furnace', 'count': 1}
            if item == 'iron_pickaxe':
                if self.inventory.get('iron_ingot', 0) < 3 or self.inventory.get('stick', 0) < 2:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('iron_ingot', 3)
                self._inv_take('stick', 2)
                self._inv_add('iron_pickaxe', 1)
                self.hand = 'iron_pickaxe'
                return {'crafted': 'iron_pickaxe', 'count': 1}
            iron_recipes = {
                'iron_sword': (2, 1),
                'iron_shovel': (1, 2),
                'iron_axe': (3, 2),
                'iron_boots': (4, 0),
                'iron_helmet': (5, 0),
                'iron_leggings': (7, 0),
                'iron_chestplate': (8, 0),
            }
            if item in iron_recipes:
                need_ingot, need_stick = iron_recipes[item]
                if self.inventory.get('iron_ingot', 0) < need_ingot:
                    raise RuntimeError('missing_ingredients')
                if need_stick and self.inventory.get('stick', 0) < need_stick:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('iron_ingot', need_ingot)
                if need_stick:
                    self._inv_take('stick', need_stick)
                self._inv_add(item, 1)
                return {'crafted': item, 'count': 1}
            if item == 'bucket':
                need = 3 * count
                if self.inventory.get('iron_ingot', 0) < need:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('iron_ingot', need)
                self._inv_add('bucket', count)
                return {'crafted': 'bucket', 'count': count}
            if item == 'flint_and_steel':
                # mock 教学：有铁锭按原版；铁耗尽时允许单燧石合成，避免浇门后无锭卡死
                if self.inventory.get('flint', 0) < 1:
                    raise RuntimeError('missing_ingredients')
                self._inv_take('flint', 1)
                if self.inventory.get('iron_ingot', 0) >= 1:
                    self._inv_take('iron_ingot', 1)
                self._inv_add('flint_and_steel', 1)
                self.hand = 'flint_and_steel'
                return {'crafted': 'flint_and_steel', 'count': 1}
            if item in {'birch_planks', 'spruce_planks'}:
                log = item.replace('_planks', '_log')
                need_logs = (count + 3) // 4
                if not self._inv_take(log, need_logs):
                    raise RuntimeError('missing_ingredients')
                gained = need_logs * 4
                self._inv_add(item, gained)
                return {'crafted': item, 'count': gained}
            raise RuntimeError(f'unknown_recipe:{item}')
        if action == 'interact':
            # 对齐 API：空桶装液体源；满桶对着固体/岩浆浇筑
            pos = args.get('pos')
            item = args.get('item') or self.hand
            if not pos or not item:
                raise RuntimeError('interact requires pos and item')
            if _dist(self.pos, pos) > 6.0:
                raise RuntimeError('too_far')
            ip = [int(round(float(pos[0]))), int(round(float(pos[1]))), int(round(float(pos[2])))]
            _, b = self._find_block(ip)
            if item == 'bucket':
                bi, bb = self._find_block(ip)
                if bi is None or not bb or bb['name'] not in {'water', 'lava'}:
                    raise RuntimeError('cannot_interact')
                if not self._inv_take('bucket', 1):
                    raise RuntimeError('missing_item')
                filled = 'water_bucket' if bb['name'] == 'water' else 'lava_bucket'
                spring = (
                    (bb['name'] == 'lava' and tuple(ip) in self.lava_springs)
                    or (bb['name'] == 'water' and tuple(ip) in self.water_springs)
                )
                if not spring:
                    self.blocks.pop(bi)
                self._inv_add(filled, 1)
                self.hand = filled
                return {'changed': True, 'gained': {filled: 1}, 'pos': ip, 'spring': spring}
            if item == 'lava_bucket':
                # 倒在固体顶面，或指定空气格
                if not self._inv_take('lava_bucket', 1):
                    raise RuntimeError('missing_item')
                place_at = ip
                if b and b['name'] not in {'air', 'cave_air', 'water', 'lava'}:
                    place_at = [ip[0], ip[1] + 1, ip[2]]
                    _, above = self._find_block(place_at)
                    if above:
                        self._inv_add('lava_bucket', 1)
                        raise RuntimeError('block_occupied')
                elif b and b['name'] in {'water', 'lava'}:
                    # 岩浆浇进水 → 黑曜石；浇进岩浆无意义，复原
                    if b['name'] == 'water':
                        idx, _ = self._find_block(ip)
                        self.blocks[idx]['name'] = 'obsidian'
                        self._inv_add('bucket', 1)
                        self.hand = 'bucket'
                        return {'changed': True, 'formed': 'obsidian', 'pos': ip}
                    self._inv_add('lava_bucket', 1)
                    raise RuntimeError('cannot_interact')
                else:
                    _, existing = self._find_block(place_at)
                    if existing:
                        self._inv_add('lava_bucket', 1)
                        raise RuntimeError('block_occupied')
                self.blocks.append({'name': 'lava', 'pos': place_at})
                self._inv_add('bucket', 1)
                self.hand = 'bucket'
                return {'changed': True, 'placed': 'lava', 'pos': place_at}
            if item == 'water_bucket':
                if not self._inv_take('water_bucket', 1):
                    raise RuntimeError('missing_item')
                # 直接浇岩浆源 → 黑曜石（mock 教学捷径，对应 form_obsidian）
                if b and b['name'] == 'lava':
                    idx, _ = self._find_block(ip)
                    self.blocks[idx]['name'] = 'obsidian'
                    self._inv_add('bucket', 1)
                    self.hand = 'bucket'
                    return {'changed': True, 'formed': 'obsidian', 'pos': ip}
                place_at = ip
                if b and b['name'] not in {'air', 'cave_air', 'water', 'lava'}:
                    place_at = [ip[0], ip[1] + 1, ip[2]]
                    _, above = self._find_block(place_at)
                    if above and above['name'] == 'lava':
                        aidx, _ = self._find_block(place_at)
                        self.blocks[aidx]['name'] = 'obsidian'
                        self._inv_add('bucket', 1)
                        self.hand = 'bucket'
                        return {'changed': True, 'formed': 'obsidian', 'pos': place_at}
                    if above:
                        self._inv_add('water_bucket', 1)
                        raise RuntimeError('block_occupied')
                    # 邻格有岩浆也成曜石
                    for npos in (
                        [place_at[0] + 1, place_at[1], place_at[2]],
                        [place_at[0] - 1, place_at[1], place_at[2]],
                        [place_at[0], place_at[1], place_at[2] + 1],
                        [place_at[0], place_at[1], place_at[2] - 1],
                        [place_at[0], place_at[1] - 1, place_at[2]],
                    ):
                        ni, nb = self._find_block(npos)
                        if nb and nb['name'] == 'lava':
                            self.blocks[ni]['name'] = 'obsidian'
                            self.blocks.append({'name': 'water', 'pos': place_at})
                            self._inv_add('bucket', 1)
                            self.hand = 'bucket'
                            return {'changed': True, 'formed': 'obsidian', 'pos': npos}
                else:
                    _, existing = self._find_block(place_at)
                    if existing and existing['name'] == 'lava':
                        eidx, _ = self._find_block(place_at)
                        self.blocks[eidx]['name'] = 'obsidian'
                        self._inv_add('bucket', 1)
                        self.hand = 'bucket'
                        return {'changed': True, 'formed': 'obsidian', 'pos': place_at}
                    if existing:
                        self._inv_add('water_bucket', 1)
                        raise RuntimeError('block_occupied')
                self.blocks.append({'name': 'water', 'pos': place_at})
                self._inv_add('bucket', 1)
                self.hand = 'bucket'
                return {'changed': True, 'placed': 'water', 'pos': place_at}
            if item == 'flint_and_steel':
                if self.inventory.get('flint_and_steel', 0) < 1:
                    raise RuntimeError('missing_item')
                # 点在门框曜石或邻格即可点火
                if b and b['name'] == 'obsidian':
                    return self._light_nether_portal()
                for npos in (
                    [ip[0] + 1, ip[1], ip[2]], [ip[0] - 1, ip[1], ip[2]],
                    [ip[0], ip[1] + 1, ip[2]], [ip[0], ip[1] - 1, ip[2]],
                    [ip[0], ip[1], ip[2] + 1], [ip[0], ip[1], ip[2] - 1],
                ):
                    _, nb = self._find_block(npos)
                    if nb and nb['name'] == 'obsidian':
                        return self._light_nether_portal()
                raise RuntimeError('cannot_interact')
            raise RuntimeError('cannot_interact')
        if action == 'place':
            item = args.get('item') or args.get('name')
            pos = args.get('pos')
            if not item or not pos:
                raise RuntimeError('place requires item and pos')
            if not self._inv_take(item, 1):
                raise RuntimeError('missing_item')
            ip = [int(round(float(pos[0]))), int(round(float(pos[1]))), int(round(float(pos[2])))]
            _, existing = self._find_block(ip)
            if existing:
                self._inv_add(item, 1)
                raise RuntimeError('block_occupied')
            self.blocks.append({'name': item, 'pos': ip})
            return {'placed': item, 'pos': ip}

        if action == 'window/view':
            for b in self.blocks:
                if b['name'] == 'furnace':
                    # mock：原料+燃料齐则瞬时出锭
                    raw = int(self.inventory.get('_furnace_raw', 0) or 0)
                    fuel = int(self.inventory.get('_furnace_fuel', 0) or 0)
                    out_n = int(self.inventory.get('_furnace_out', 0) or 0)
                    if raw >= 1 and fuel >= 1 and out_n < 1:
                        self.inventory['_furnace_out'] = raw
                        self.inventory.pop('_furnace_raw', None)
                        left = fuel - 1
                        if left <= 0:
                            self.inventory.pop('_furnace_fuel', None)
                        else:
                            self.inventory['_furnace_fuel'] = left
                        raw, fuel = 0, int(self.inventory.get('_furnace_fuel', 0) or 0)
                        out_n = int(self.inventory.get('_furnace_out', 0) or 0)
                    return {
                        'window': 'furnace', 'target': 'furnace',
                        'sections': {
                            'input': ([{'name': 'raw_iron', 'count': raw}] if raw else []),
                            'fuel': ([{'name': 'coal', 'count': fuel}] if fuel else []),
                            'output': ([{'name': 'iron_ingot', 'count': out_n}] if out_n else []),
                        },
                        'info': {
                            'burning': bool(raw and fuel),
                            'progress': 1.0 if out_n else 0.0,
                            'fuel_left': fuel,
                        },
                        'pos': list(b['pos']),
                    }
            raise RuntimeError('no_furnace')
        if action == 'window/act':
            ops = list(args.get('ops') or [])
            for op in ops:
                if op.get('op') == 'put' and op.get('item') == 'raw_iron':
                    n = int(op.get('count') or 1)
                    if not self._inv_take('raw_iron', n):
                        raise RuntimeError('missing_ingredients')
                    self._inv_add('_furnace_raw', n)
                if op.get('op') == 'put' and op.get('item') in {'coal', 'charcoal'}:
                    n = int(op.get('count') or 1)
                    if not self._inv_take(op['item'], n):
                        raise RuntimeError('missing_ingredients')
                    self._inv_add('_furnace_fuel', n)
                if op.get('op') == 'take' and op.get('from') == 'output':
                    out_n = int(self.inventory.pop('_furnace_out', 0) or 0)
                    if out_n < 1:
                        # 兼容：未 view 时直接结算
                        raw = int(self.inventory.pop('_furnace_raw', 0) or 0)
                        fuel = int(self.inventory.get('_furnace_fuel', 0) or 0)
                        if raw >= 1 and fuel >= 1:
                            out_n = raw
                            left = fuel - 1
                            if left <= 0:
                                self.inventory.pop('_furnace_fuel', None)
                            else:
                                self.inventory['_furnace_fuel'] = left
                    if out_n < 1:
                        raise RuntimeError('nothing_to_take')
                    want = int(op.get('count') or out_n)
                    take_n = min(want, out_n)
                    left = out_n - take_n
                    if left > 0:
                        self.inventory['_furnace_out'] = left
                    self._inv_add('iron_ingot', take_n)
            return {'done': ops, 'window': {'window': 'furnace'}}

        if action == 'drop':
            item = args.get('item')
            n = int(args.get('count') or 1)
            if not self._inv_take(item, n):
                raise RuntimeError('missing_item')
            return {'dropped': item, 'count': n}
        raise RuntimeError(f'unsupported_action:{action}')

    def clone(self):
        return copy.deepcopy(self)
