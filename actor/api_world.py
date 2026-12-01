"""真服世界适配：mc-agent-api HTTP ↔ MockWorld 同款接口。"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

OBSERVE_GET = frozenset({'status', 'inventory', 'events'})
QUERY_POST = frozenset({'find_blocks', 'get_block', 'get_entities', 'advancements', 'window/view'})
ACTIONS = frozenset({
    'move_to', 'dig', 'place', 'interact', 'use_item', 'attack',
    'shoot', 'craft', 'window/act', 'equip', 'posture',
    'dismount', 'drop', 'chat', 'stop', 'connect', 'disconnect',
    'control', 'look',
})


class ApiError(RuntimeError):
    def __init__(self, code, message='', details=None):
        super().__init__(f'{code}: {message}')
        self.code = code
        self.details = details or {}


def _load_password(config_path):
    cfg = json.loads(Path(config_path).read_text(encoding='utf-8'))
    return cfg.get('auth', {}).get('password') or ''


class ApiWorld:
    """与 MockWorld 对齐的最小表面，供 collect 复用。"""

    def __init__(
        self,
        *,
        base_url='http://127.0.0.1:18900/api/v1',
        username='Eyjafjalla',
        password=None,
        config_path=None,
        timeout=180,
    ):
        self.base_url = base_url.rstrip('/')
        self.username = username
        self.password = password
        if self.password is None:
            root = Path(__file__).resolve().parents[1]
            self.password = _load_password(config_path or (root / 'mc-agent-api' / 'config.json'))
        self.timeout = timeout
        self.token = None
        # 缓存，供 snapshot 在无强制刷新时使用
        self._status = {}
        self._inventory = {}
        self.empty_slots = 36
        self.health = 20
        self.food = 20
        self.oxygen = 20
        self.pos = [0.0, 64.0, 0.0]
        self.dim = 'overworld'
        self.ready = False
        self.on_ground = True
        self.in_water = False
        self.submerged = False
        self.hand = None

    def _request(self, path, body=None, *, method=None):
        if method is None:
            method = 'GET' if body is None and path in OBSERVE_GET else 'POST'
        url = f'{self.base_url}/{path.lstrip("/")}'
        headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',
        }
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        data = None if method == 'GET' else json.dumps(body if body is not None else {}).encode()
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode())
        except HTTPError as exc:
            raw = exc.read().decode('utf-8', errors='replace')
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError as err:
                raise ApiError(f'http_{exc.code}', raw[:300]) from err
        except (URLError, TimeoutError, OSError) as exc:
            raise ApiError('transport', str(exc)) from exc

        if not isinstance(payload, dict) or payload.get('ok') is not True:
            err = (payload or {}).get('error') or {}
            raise ApiError(str(err.get('code', 'unknown')), str(err.get('message', '')), err)
        return payload

    def _raw(self, path, body=None, *, method=None):
        return self._request(path, body, method=method).get('result')

    def login(self):
        if not self.username or not self.password:
            raise ApiError('auth', 'missing username/password')
        payload = self._request('auth/login', {'username': self.username, 'password': self.password})
        token = payload.get('token')
        if not token and isinstance(payload.get('result'), dict):
            token = payload['result'].get('token')
        if not token:
            raise ApiError('auth', 'login response missing token')
        self.token = token
        return payload

    def wait_ready(self, *, timeout=120, poll=2.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                st = self._raw('status', method='GET')
                self._ingest_status(st)
                if st.get('ready') and st.get('alive', True):
                    self.refresh_inventory()
                    return st
                last = {'code': 'not_ready', 'ready': st.get('ready'), 'alive': st.get('alive')}
            except ApiError as exc:
                last = {'code': exc.code, 'message': str(exc)}
                if exc.code not in {'not_connected', 'wrong_server', 'not_ready', 'dead'}:
                    # dead 也可重试一会（重生）
                    if exc.code != 'dead':
                        pass
            time.sleep(poll)
        raise ApiError('not_ready', f'bot not ready within {timeout}s', last or {})

    def _ingest_status(self, st):
        self._status = st or {}
        self.pos = list(st.get('pos') or self.pos)
        self.dim = st.get('dimension') or st.get('dim') or self.dim
        self.health = st.get('health', self.health)
        self.food = st.get('food', self.food)
        self.oxygen = st.get('oxygen', self.oxygen)
        self.ready = bool(st.get('ready'))
        self.on_ground = bool(st.get('on_ground', True))
        self.in_water = bool(st.get('in_water', False))
        self.submerged = bool(st.get('submerged', False))
        self.jumping = bool(st.get('jumping', getattr(self, 'jumping', False)))
        self.time_of_day = st.get('time_of_day', getattr(self, 'time_of_day', None))
        self.is_day = st.get('is_day', getattr(self, 'is_day', None))
        self.raining = bool(st.get('raining', getattr(self, 'raining', False)))
        self.thundering = bool(st.get('thundering', getattr(self, 'thundering', False)))
        self.nearest_hostile = st.get('nearest_hostile')
        self.last_death = st.get('last_death')
        self.velocity = st.get('velocity')
        self.speed = st.get('speed')
        self.held_controls = st.get('held_controls')
        self.busy = bool(st.get('busy', False))
        self.alive = bool(st.get('alive', True))
        held = st.get('held_item') or st.get('held')
        if isinstance(held, dict):
            self.hand = held.get('name')
        elif isinstance(held, str):
            self.hand = held

    def refresh_inventory(self):
        inv = self._raw('inventory', method='GET')
        counts = {}
        for item in inv.get('items') or []:
            if isinstance(item, dict) and item.get('name'):
                counts[item['name']] = counts.get(item['name'], 0) + int(item.get('count') or 0)
        # 已穿上的防具也算进库存计数，避免 task_complete / done_when 丢件
        armor = inv.get('armor') or {}
        if isinstance(armor, dict):
            for piece in armor.values():
                if isinstance(piece, dict) and piece.get('name'):
                    counts[piece['name']] = counts.get(piece['name'], 0) + int(piece.get('count') or 1)
        self._inventory = counts
        self.empty_slots = int(inv.get('empty_slots') or 0)
        held = inv.get('held')
        if isinstance(held, dict):
            self.hand = held.get('name')
        return counts

    def snapshot_status(self):
        st = self._raw('status', method='GET')
        self._ingest_status(st)
        out = {
            'pos': list(self.pos),
            'dim': self.dim,
            'health': self.health,
            'food': self.food,
            'oxygen': self.oxygen,
            'ready': self.ready,
            'alive': bool(st.get('alive', True)),
            'on_ground': self.on_ground,
            'in_water': bool(getattr(self, 'in_water', False) or st.get('in_water')),
            'submerged': bool(getattr(self, 'submerged', False) or st.get('submerged')),
            'jumping': bool(getattr(self, 'jumping', False) or st.get('jumping')),
            'hand': self.hand,
            'empty_slots': self.empty_slots,
            'time_of_day': self.time_of_day,
            'is_day': self.is_day,
            'raining': self.raining,
            'thundering': self.thundering,
            'busy': bool(getattr(self, 'busy', False) or st.get('busy')),
            'alive': bool(getattr(self, 'alive', True) and st.get('alive', True)),
            'velocity': getattr(self, 'velocity', None) if getattr(self, 'velocity', None) is not None else st.get('velocity'),
            'speed': getattr(self, 'speed', None) if getattr(self, 'speed', None) is not None else st.get('speed'),
            'held_controls': getattr(self, 'held_controls', None) or st.get('held_controls'),
        }
        if self.nearest_hostile:
            out['nearest_hostile'] = self.nearest_hostile
        if self.last_death:
            out['last_death'] = self.last_death
        return out

    def snapshot_inventory(self):
        return dict(self.refresh_inventory())

    def list_entities(self, *, radius=24, types=None):
        body = {'radius': int(radius), 'limit': 20}
        if types:
            body['types'] = list(types)
        result = self._raw('get_entities', body)
        ents = result.get('entities') or []
        out = []
        for e in ents:
            if not isinstance(e, dict) or e.get('pos') is None:
                continue
            out.append({
                'id': e.get('id'),
                'type': e.get('type'),
                'name': e.get('name'),
                'pos': list(e['pos']),
                'dist': e.get('dist'),
                'health': e.get('health'),
            })
        return out

    def list_blocks(self, name=None, radius=32):
        body = {'radius': int(radius), 'limit': 20}
        if name:
            body['types'] = [name] if isinstance(name, str) else list(name)
        result = self._raw('find_blocks', body)
        blocks = result.get('blocks')
        if isinstance(blocks, dict):
            out = []
            for n, info in blocks.items():
                if not isinstance(info, dict):
                    continue
                nearest = info.get('nearest')
                if nearest:
                    out.append({'name': n, 'pos': list(nearest), 'dist': info.get('dist')})
            return out
        out = []
        for b in blocks or []:
            if isinstance(b, dict) and b.get('pos'):
                out.append({
                    'name': b.get('name'),
                    'pos': list(b['pos']),
                    'dist': b.get('dist'),
                })
        return out

    def execute(self, action, args):
        args = dict(args or {})
        if action == 'wait':
            seconds = float(args.get('seconds', 1))
            time.sleep(min(max(seconds, 0), 10))
            return {'waited': seconds}
        if action == 'status':
            return self.snapshot_status()
        if action == 'inventory':
            inv = self.snapshot_inventory()
            return {
                'items': [{'name': k, 'count': v} for k, v in inv.items()],
                'empty_slots': self.empty_slots,
            }
        if action == 'find_blocks':
            name = args.get('name') or args.get('target') or args.get('match')
            if 'types' in args:
                types = args['types']
            elif name:
                types = [name] if isinstance(name, str) else list(name)
            else:
                types = None
            radius = args.get('radius') or args.get('max_distance') or 32
            body = {'radius': int(radius), 'limit': int(args.get('limit') or 20)}
            if types:
                body['types'] = types
            result = self._raw('find_blocks', body)
            blocks = result.get('blocks')
            if isinstance(blocks, dict):
                blocks = [
                    {'name': n, 'pos': list(info['nearest']), 'dist': info.get('dist')}
                    for n, info in blocks.items()
                    if isinstance(info, dict) and info.get('nearest')
                ]
            return {'blocks': blocks or [], 'count': len(blocks or [])}
        if action in OBSERVE_GET:
            return self._raw(action, method='GET')
        if action in QUERY_POST | ACTIONS:
            result = self._raw(action, args)
            # 改状态动作后刷新缓存
            if action == 'posture':
                if 'jump' in args:
                    self.jumping = bool(args.get('jump'))
            if action == 'equip' and args.get('item'):
                slot = args.get('slot') or 'hand'
                if slot in {None, 'hand', 'off-hand'}:
                    if slot != 'off-hand':
                        self.hand = args.get('item')
            if action in {
                'dig', 'craft', 'move_to', 'place', 'drop', 'equip', 'posture',
                'control', 'look', 'stop',
            }:
                try:
                    self.snapshot_status()
                    if action not in {'posture', 'look', 'control'}:
                        self.refresh_inventory()
                except ApiError:
                    pass
            return result
        raise ApiError('unsupported_action', action)
