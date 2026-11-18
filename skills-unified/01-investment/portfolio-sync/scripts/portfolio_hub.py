#!/usr/bin/env python3
"""Magpie hub channel: reuse the local MCP hub's already-authenticated ledger session.

The ledger's OAuth access token lives five minutes and its refresh token rotates on every use,
so any second client that reads another client's credential file is either stale (refuses to
start) or steals the rotation (breaks the owner). The Magpie hub on loopback owns that sign-in
and re-authenticates itself; calling its `tzzb__*` tools borrows the working session instead of
re-implementing the OAuth dance.

Normalization is inherited unchanged from portfolio_mcp.Channel, so the collector's validation,
identity and publication rules never depend on which transport served the run.
"""
import importlib.util
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HUB_URL_DEFAULT = 'http://127.0.0.1:3425/mcp/magpie/hub/pi'
TOOL_PREFIX = 'tzzb__'
PROTOCOL_VERSION = '2024-11-05'


def _mcp_module():
    path = Path(__file__).resolve().parent / 'portfolio_mcp.py'
    spec = importlib.util.spec_from_file_location('portfolio_mcp', path)
    if spec is None or spec.loader is None:
        raise ValueError('adapter_missing')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hub_url():
    """Loopback only: the hub executes orders of magnitude more than it returns."""
    url = os.environ.get('PORTFOLIO_HUB_URL') or HUB_URL_DEFAULT
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', '::1') or not parsed.path:
        raise ValueError('hub_unavailable')
    return url


def _opener(mcp):
    """Same transport rules as the ledger MCP: no proxy, no redirect, system trust."""
    return mcp._opener()


class HubSession:
    """One stateless JSON-RPC client for the hub. Tool names keep the `tzzb__` namespace prefix."""

    def __init__(self, url=None, timeout=120):
        self.mcp = _mcp_module()
        self.url = url or hub_url()
        self.timeout = timeout
        self.session = None
        self._next_id = 0

    def _post(self, body):
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.session:
            headers['Mcp-Session-Id'] = self.session
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers, method='POST')
        try:
            with _opener(self.mcp).open(request, timeout=self.timeout) as response:
                return dict(response.headers), response.read().decode('utf-8', 'replace')
        except urllib.error.HTTPError as exc:
            raise self.mcp.McpError('hub_unavailable') from None
        except (urllib.error.URLError, OSError, TimeoutError):
            raise self.mcp.McpError('hub_unavailable') from None

    def _result(self, method, params, ident):
        headers, text = self._post({'jsonrpc': '2.0', 'id': ident, 'method': method, 'params': params})
        return self.mcp._sse_payload(text, ident), headers

    def start(self):
        self._next_id += 1
        result, headers = self._result('initialize', {'protocolVersion': PROTOCOL_VERSION, 'capabilities': {},
                                                     'clientInfo': {'name': 'portfolio-sync', 'version': '1'}},
                                       self._next_id)
        if not isinstance(result, dict) or not isinstance(result.get('serverInfo'), dict):
            raise self.mcp.McpError('hub_unavailable')
        session = headers.get('Mcp-Session-Id') or headers.get('mcp-session-id')
        self.session = session if isinstance(session, str) and session else None
        self._post({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return self

    def tool(self, name, arguments):
        self._next_id += 1
        result, _ = self._result('tools/call', {'name': TOOL_PREFIX + name, 'arguments': arguments}, self._next_id)
        result = result or {}
        content = result.get('content')
        if result.get('isError') is not False or not isinstance(content, list) or not content \
                or not isinstance(content[0], dict) or not isinstance(content[0].get('text'), str):
            raise self.mcp.McpError('mcp_invalid_response')
        text = content[0]['text']
        try:
            payload = json.loads(text)
        except ValueError:
            raise self.mcp.McpError('mcp_invalid_response') from None
        if not isinstance(payload, dict):
            raise self.mcp.McpError('mcp_invalid_response')
        if str(payload.get('error_code', '0')) != '0' or payload.get('error_msg'):
            raise self.mcp.McpError('mcp_upstream_error')
        return payload, text

    def close(self):
        self.session = None


class Channel(_mcp_module().Channel):
    """portfolio_mcp.Channel with the hub as transport; every normalization rule is inherited."""

    def __init__(self, session=None, today=None, window_days=None, page_size=200):
        mcp = _mcp_module()
        super().__init__(session=session, today=today,
                         window_days=window_days if window_days is not None else mcp.DEFAULT_WINDOW_DAYS,
                         page_size=page_size)
        self.session = session

    def _tools(self):
        if self.session is None:
            self.session = HubSession().start()
        return self.session
