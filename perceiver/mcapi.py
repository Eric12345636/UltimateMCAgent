"""Thin synchronous client for the Minecraft Agent API (v1.3.5).

Only standard library. Every call returns the payload's ``result`` object; failures raise
:class:`ApiError` carrying the API's ``error.code`` so callers can react (``not_loaded``,
``busy``, ``wrong_server``...).
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class ApiError(RuntimeError):
    """Business error reported by the API (HTTP 200 with ``ok: false``) or transport error."""

    RETRYABLE = frozenset({'busy', 'not_ready', 'not_loaded', 'interrupted'})

    def __init__(self, code, message='', *, extra=None, http_status=None):
        super().__init__(f'{code}: {message}')
        self.code = code
        self.message = message
        self.extra = extra or {}
        self.http_status = http_status

    @property
    def retryable(self) -> bool:
        return self.code in self.RETRYABLE or self.http_status in (429, 500, 502, 503, 504)


@dataclass
class CallStats:
    calls: int = 0
    failures: int = 0
    ms: float = 0.0
    bytes: int = 0
    by_path: dict = field(default_factory=dict)

    def record(self, path, ms, size, ok):
        self.calls += 1
        self.ms += ms
        self.bytes += size
        slot = self.by_path.setdefault(path, {'calls': 0, 'ms': 0.0, 'failures': 0})
        slot['calls'] += 1
        slot['ms'] += ms
        if not ok:
            self.failures += 1
            slot['failures'] += 1

    def as_dict(self):
        return {
            'calls': self.calls,
            'failures': self.failures,
            'ms': round(self.ms, 1),
            'bytes': self.bytes,
            'by_path': {k: {'calls': v['calls'], 'ms': round(v['ms'], 1), 'failures': v['failures']}
                        for k, v in sorted(self.by_path.items())},
        }


class McApi:
    """One bot session. Observation endpoints do not take the action lock."""

    def __init__(self, base_url, *, timeout_s=60.0, retries=2, sleep=time.sleep):
        self.base_url = base_url if base_url.endswith('/') else base_url + '/'
        self.timeout_s = timeout_s
        self.retries = retries
        self._sleep = sleep
        self.token = ''
        self.stats = CallStats()
        self.username = ''

    # ---------------------------------------------------------------- transport
    def _raw(self, path, body, method):
        data = None
        headers = {'Accept': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if body is not None or method == 'POST':
            data = json.dumps(body or {}).encode()
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                raw = resp.read()
                size, status = len(raw), resp.status
        except urllib.error.HTTPError as exc:
            raw = exc.read() or b''
            size, status = len(raw), exc.code
            ms = (time.perf_counter() - t0) * 1000
            self.stats.record(path, ms, size, ok=False)
            self._raise_http(exc.code, raw)
            raise  # pragma: no cover - _raise_http always raises
        except (urllib.error.URLError, socket.timeout, ConnectionError, TimeoutError) as exc:
            ms = (time.perf_counter() - t0) * 1000
            self.stats.record(path, ms, 0, ok=False)
            raise ApiError('transport_error', str(exc)) from exc
        ms = (time.perf_counter() - t0) * 1000
        self.stats.record(path, ms, size, ok=True)
        try:
            payload = json.loads(raw or b'{}')
        except json.JSONDecodeError as exc:
            raise ApiError('bad_json', f'{path}: {exc}', http_status=status) from exc
        return payload, status

    @staticmethod
    def _raise_http(status, raw):
        try:
            payload = json.loads(raw or b'{}')
        except json.JSONDecodeError:
            payload = {}
        err = (payload.get('error') or {}) if isinstance(payload, dict) else {}
        code = err.get('code') or {400: 'bad_json', 401: 'unauthorized', 404: 'unknown_api'}.get(status, 'http_error')
        raise ApiError(code, err.get('message', f'HTTP {status}'), extra=err, http_status=status)

    def call(self, path, body=None, *, method=None, retries=None):
        """Call one endpoint, retrying only transient failures. Returns ``result``."""
        method = method or ('GET' if body is None and path.split('?')[0] in self._GET_PATHS else 'POST')
        attempts = (self.retries if retries is None else retries) + 1
        last = None
        for attempt in range(attempts):
            try:
                payload, _ = self._raw(path, body, method)
                if payload.get('ok') is True:
                    return payload.get('result')
                err = payload.get('error') or {}
                raise ApiError(err.get('code', 'unknown'), err.get('message', ''), extra=err, http_status=200)
            except ApiError as exc:
                last = exc
                if attempt + 1 >= attempts or not exc.retryable:
                    raise
                self._sleep(0.3 * (attempt + 1))
        raise last  # pragma: no cover

    _GET_PATHS = frozenset({'status', 'inventory', 'events'})

    # ---------------------------------------------------------------- session
    def login(self, username, password):
        payload, _ = self._raw('auth/login', {'username': username, 'password': password}, 'POST')
        if not payload.get('ok'):
            err = payload.get('error') or {}
            raise ApiError(err.get('code', 'invalid_credentials'), err.get('message', ''), extra=err)
        self.token = payload.get('token') or ''
        self.username = payload.get('bot_username') or username
        if not self.token:
            raise ApiError('no_token', 'login returned no token')
        return payload

    def logout(self):
        if not self.token:
            return None
        return self.call('auth/logout', {}, method='POST')

    def wait_ready(self, *, timeout_s=30.0, poll_s=1.0):
        deadline = time.time() + timeout_s
        last = None
        while time.time() < deadline:
            try:
                status = self.status()
            except ApiError as exc:
                last = exc
                if exc.code in {'not_connected', 'not_ready', 'wrong_server'}:
                    self._sleep(poll_s)
                    continue
                raise
            if status.get('ready'):
                return status
            last = status
            self._sleep(poll_s)
        raise ApiError('not_ready', f'bot not ready after {timeout_s:.0f}s (last={last!r})')

    # ---------------------------------------------------------------- observation
    def status(self):
        return self.call('status')

    def inventory(self):
        return self.call('inventory')

    def events(self, since=0, limit=50):
        return self.call(f'events?since={int(since)}&limit={int(limit)}')

    def find_blocks(self, types=None, *, radius=16, limit=None, properties=None, mature=None):
        """Typed query (list result) when ``types`` is non-empty, else summary census (dict)."""
        body = {'radius': int(radius)}
        if types:
            body['types'] = list(types)
            if limit is not None:
                body['limit'] = int(limit)
            if properties:
                body['properties'] = dict(properties)
            if mature is not None:
                body['mature'] = bool(mature)
        return self.call('find_blocks', body)

    def get_block(self, pos):
        return self.call('get_block', {'pos': list(pos)})

    def get_entities(self, *, radius=32, types=None):
        return self.call('get_entities', {'radius': int(radius), 'types': list(types or [])})
