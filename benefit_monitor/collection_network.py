"""Bounded collection diagnostics. Never retain a URL, request body, API key or exception text."""
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPConnection, HTTPSConnection
import json
import re
import socket
import sys
from time import monotonic, sleep
from urllib.request import HTTPSHandler

from . import operations
from .collection_policy import Source

_current = ContextVar('collection_source', default=None)
_event = ContextVar('collection_request', default=None)


class Deferred(Exception):
    """Move the existing second attempt to the end of the first pass."""


@contextmanager
def collecting(source):
    token = _current.set(source)
    try:
        if source.retry_at:
            source.requests = 0
            sleep(max(0, source.retry_at - monotonic()))
        yield
    finally:
        _current.reset(token)


def public_budget(default):
    source = _current.get()
    return source.public_budget if source and source.public_budget is not None else default


def api_budget(factory, limit):
    source = _current.get()
    if source is None:
        return factory(limit)
    if source.api_budget is None:
        source.api_budget = factory(limit)
    return source.api_budget


def retry_now(stage):
    """Only the first robots lookup or first API page can be replayed without repeating successful reads."""
    source = _current.get()
    if source is None or not source.can_defer(stage):
        return True
    if source.retry_at:
        return False
    source.retry_at = monotonic() + source.retry_delay
    print(f"collection_deferred source={source.name} stage={stage}", file=sys.stderr)
    raise Deferred() from None


@contextmanager
def attempt(stage, number, budget):
    source = _current.get()
    if source is not None:
        source.requests += 1
    if source is None or not source.diagnostics:
        yield
        return
    resumed = bool(source.retry_at and source.requests == 1)
    event = dict(source=source.name, stage=stage, attempt=2 if resumed else number,
                 phase='open', result='ok')
    token = _event.set(event)
    start = monotonic()
    try:
        yield
    except Exception as error:
        event['result'] = operations.error_info(error)['category']
        raise
    finally:
        _event.reset(token)
        event.update(elapsed_ms=int((monotonic()-start)*1000), remaining=budget.limit-budget.used)
        print('collection_http ' + json.dumps(event), file=sys.stderr)


@contextmanager
def _phase(name):
    event = _event.get()
    if event is None:
        yield
        return
    start = monotonic()
    event['phase'] = name
    try:
        yield
    finally:
        key = name + '_ms'
        event[key] = event.get(key, 0) + int((monotonic()-start)*1000)


class _Connection(HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = self._open_tcp

    def _open_tcp(self, address, timeout, source_address):
        # Match create_connection's ordered fallback without a second DNS lookup.
        event = _event.get()
        with _phase('dns_tcp'):
            with _phase('dns'):
                addresses = socket.getaddrinfo(*address, 0, socket.SOCK_STREAM)
            last_error = None
            with _phase('tcp'):
                for family, kind, proto, _, endpoint in addresses:
                    if event is not None:
                        event['tcp_attempts'] = event.get('tcp_attempts', 0) + 1
                    sock = None
                    try:
                        sock = socket.socket(family, kind, proto)
                        if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                            sock.settimeout(timeout)
                        if source_address:
                            sock.bind(source_address)
                        sock.connect(endpoint)
                        return sock
                    except OSError as error:
                        if sock is not None:
                            sock.close()
                        last_error = error
                if last_error is not None:
                    raise last_error
                raise OSError('getaddrinfo returns an empty list')

    def _tunnel(self):
        with _phase('proxy_tunnel'):
            super()._tunnel()

    def connect(self):
        event = _event.get()
        if event is not None:
            # A redirect starts a new connection in the same HTTP attempt.
            if 'connections' in event:
                for key in list(event):
                    if key.endswith('_ms') or key == 'tcp_attempts':
                        del event[key]
            event['connections'] = event.get('connections', 0) + 1
            event['target'] = 'proxy' if self._tunnel_host else 'origin'
        try:
            with _phase('connect_tls'):
                HTTPConnection.connect(self)
                if event is not None:
                    event['phase'] = 'tls_setup'
                self.sock = self._context.wrap_socket(
                    self.sock, server_hostname=self._tunnel_host or self.host,
                    do_handshake_on_connect=False)
                with _phase('tls'):
                    self.sock.do_handshake()
        except BaseException:
            if self.sock is not None:
                self.sock.close()
                self.sock = None
            raise
        finally:
            if event is not None and event['phase'] in ('tls_setup', 'tls'):
                # Preserve the legacy aggregate, including socket setup.
                event['tls_setup_ms'] = max(0, event['connect_tls_ms'] - event['dns_tcp_ms']
                                            - event.get('proxy_tunnel_ms', 0))
        if event is not None:
            event['phase'] = 'send'

    def getresponse(self):
        with _phase('headers'):
            return super().getresponse()


def handlers():
    # Unrelated readers keep the standard transport unchanged.
    source = _current.get()
    return (TimedHTTPS(),) if source and source.diagnostics else ()


class TimedHTTPS(HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_Connection, req, context=self._context)


def read(response, limit):
    with _phase('body'):
        return response.read(limit)


def runner_summary(header):
    # Only accept the hosted runner's setup header, never application log messages.
    header = header[:3000].split('##[endgroup]', 1)[0]
    def field(label):
        match = re.search(r'(?m)^\S+Z ' + label + r': ([a-zA-Z0-9-]{1,40})\r?$', header)
        return match[1] if match else 'unknown'
    return f"수집 실행 환경 · {field('Cloud')} · {field('Region')}"


if __name__ == '__main__':
    print(runner_summary(sys.stdin.read(3000)))
