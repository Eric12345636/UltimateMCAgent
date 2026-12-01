from pathlib import Path

p = Path(__file__).with_name('mock_world.py')
text = p.read_text(encoding='utf-8')

old = """DIG_DROPS = {
    'oak_log': ('oak_log', 1),
    'stone': ('cobblestone', 1),
    'cobblestone': ('cobblestone', 1),
    'dirt': ('dirt', 1),
    'grass_block': ('dirt', 1),
    'coal_ore': ('coal', 1),
    'deepslate_coal_ore': ('coal', 1),
    'iron_ore': ('raw_iron', 1),
    'deepslate_iron_ore': ('raw_iron', 1),
}"""
new = """DIG_DROPS = {
    'oak_log': ('oak_log', 1),
    'birch_log': ('birch_log', 1),
    'spruce_log': ('spruce_log', 1),
    'stone': ('cobblestone', 1),
    'cobblestone': ('cobblestone', 1),
    'dirt': ('dirt', 1),
    'grass_block': ('dirt', 1),
    'coal_ore': ('coal', 1),
    'deepslate_coal_ore': ('coal', 1),
    'iron_ore': ('raw_iron', 1),
    'deepslate_iron_ore': ('raw_iron', 1),
}"""
if old not in text:
    raise SystemExit('DIG_DROPS block not found')
text = text.replace(old, new)

end = text.find("            raise RuntimeError(f'unknown_recipe:{item}')")
if end < 0:
    raise SystemExit('unknown_recipe not found')
if "if item == 'furnace':" not in text:
    extra = """            if item == 'furnace':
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
            if item in {'birch_planks', 'spruce_planks'}:
                log = item.replace('_planks', '_log')
                need_logs = (count + 3) // 4
                if not self._inv_take(log, need_logs):
                    raise RuntimeError('missing_ingredients')
                gained = need_logs * 4
                self._inv_add(item, gained)
                return {'crafted': item, 'count': gained}
"""
    text = text[:end] + extra + text[end:]

if "action == 'window/view'" not in text:
    win = '''
        if action == 'window/view':
            for b in self.blocks:
                if b['name'] == 'furnace':
                    return {
                        'window': 'furnace', 'target': 'furnace',
                        'sections': {'input': [], 'fuel': [], 'output': []},
                        'info': {'burning': False, 'progress': 0, 'fuel_left': 0},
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
                    raw = int(self.inventory.pop('_furnace_raw', 0) or 0)
                    self.inventory.pop('_furnace_fuel', None)
                    if raw < 1:
                        raw = min(3, int(self.inventory.get('raw_iron', 0)))
                        if raw:
                            self._inv_take('raw_iron', raw)
                    if raw < 1:
                        raise RuntimeError('nothing_to_take')
                    if self.inventory.get('coal', 0) >= 1:
                        self._inv_take('coal', 1)
                    self._inv_add('iron_ingot', raw)
            return {'done': ops, 'window': {'window': 'furnace'}}
'''
    marker = "        if action == 'drop':"
    text = text.replace(marker, win + "\n        if action == 'drop':")

needle = "self.blocks.append({'name': 'iron_ore', 'pos': [x0 + 2, 41, z0]})"
if needle in text and 'x0 + 3, 42' not in text:
    text = text.replace(
        needle,
        needle
        + "\n        self.blocks.append({'name': 'iron_ore', 'pos': [x0 + 2, 40, z0]})"
        + "\n        self.blocks.append({'name': 'iron_ore', 'pos': [x0 + 3, 42, z0]})"
        + "\n        self.blocks.append({'name': 'coal_ore', 'pos': [x0 - 1, 46, z0]})",
    )

p.write_text(text, encoding='utf-8')
print('ok')
