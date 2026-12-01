# -*- coding: utf-8 -*-
"""构造符合 API 1.3.23 的 scheme-A 决策。"""
from __future__ import annotations


def decision(reason, action, args=None):
    return {'reason': reason, 'action': action, 'args': dict(args or {})}


def move_to(reason, pos, *, range_=2, allow_partial=True, stop_on=None, timeout=None):
    args = {
        'pos': [int(pos[0]), int(pos[1]), int(pos[2])],
        'range': int(range_),
        'allow_partial': bool(allow_partial),
    }
    if stop_on is not None:
        args['stop_on'] = list(stop_on)
    if timeout is not None:
        args['timeout'] = int(timeout)
    return decision(reason, 'move_to', args)


def dig(reason, pos, *, collect=True):
    return decision(reason, 'dig', {
        'pos': [int(pos[0]), int(pos[1]), int(pos[2])],
        'collect': bool(collect),
    })


def place(reason, item, pos):
    return decision(reason, 'place', {
        'item': item,
        'pos': [int(pos[0]), int(pos[1]), int(pos[2])],
    })


def posture(reason, *, jump=None, sneak=None, shield=None):
    args = {}
    if jump is not None:
        args['jump'] = bool(jump)
    if sneak is not None:
        args['sneak'] = bool(sneak)
    if shield is not None:
        args['shield'] = bool(shield)
    return decision(reason, 'posture', args)


def control(reason, *, forward=None, back=None, left=None, right=None,
            jump=None, sneak=None, sprint=None, hit=None,
            yaw=None, pitch=None, ms=300, wait=True, stop_on=None):
    args = {'ms': int(ms), 'wait': bool(wait)}
    for k, v in (
        ('forward', forward), ('back', back), ('left', left), ('right', right),
        ('jump', jump), ('sneak', sneak), ('sprint', sprint), ('hit', hit),
        ('yaw', yaw), ('pitch', pitch),
    ):
        if v is not None:
            args[k] = v
    if stop_on is not None:
        args['stop_on'] = list(stop_on)
    return decision(reason, 'control', args)


def look(reason, *, yaw=None, pitch=None, pos=None, entity_id=None):
    args = {}
    if yaw is not None:
        args['yaw'] = float(yaw)
    if pitch is not None:
        args['pitch'] = float(pitch)
    if pos is not None:
        args['x'], args['y'], args['z'] = float(pos[0]), float(pos[1]), float(pos[2])
    if entity_id is not None:
        args['entity_id'] = int(entity_id)
    return decision(reason, 'look', args)


def craft(reason, item, count=1):
    return decision(reason, 'craft', {'item': item, 'count': int(count)})


def equip(reason, item, slot='hand'):
    return decision(reason, 'equip', {'item': item, 'slot': slot})


def find_blocks(reason, types, *, radius=48, limit=20):
    return decision(reason, 'find_blocks', {
        'types': list(types), 'radius': int(radius), 'limit': int(limit),
    })


def get_block(reason, pos):
    return decision(reason, 'get_block', {
        'pos': [int(pos[0]), int(pos[1]), int(pos[2])],
    })


def wait(reason, seconds=8):
    return decision(reason, 'wait', {'seconds': float(min(max(seconds, 0), 10))})


def use_item(reason, item, **extra):
    args = {'item': item}
    args.update(extra)
    return decision(reason, 'use_item', args)


def drop(reason, item, count):
    return decision(reason, 'drop', {'item': item, 'count': int(count)})


def stop(reason='动作锁忙，先 stop'):
    return decision(reason, 'stop', {})


def status(reason='观察状态'):
    return decision(reason, 'status', {})
