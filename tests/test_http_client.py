"""Testes reais de retry/backoff (503/429/502/504) e timeout no cliente HTTP."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import time

import pytest
import requests

from src.http_client import RETRY_STATUS_FORCELIST, TimeoutHTTPAdapter, build_http_session


def _start_sequence_server(statuses: list[int], delay_seconds: float = 0.0):
    calls = {"count": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            idx = calls["count"]
            calls["count"] += 1
            if delay_seconds:
                time.sleep(delay_seconds)
            status = statuses[idx] if idx < len(statuses) else statuses[-1]
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            body = {"ok": status == 200, "attempt": idx + 1}
            try:
                self.wfile.write(json.dumps(body).encode("utf-8"))
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}", calls


def test_retry_status_forcelist_contains_expected_codes():
    assert set(RETRY_STATUS_FORCELIST) == {429, 500, 502, 503, 504}


def test_session_retries_503_until_200():
    server, base_url, calls = _start_sequence_server([503, 503, 200])
    try:
        with build_http_session(timeout=5.0, max_retries=3, backoff_factor=0.0) as session:
            resp = session.get(f"{base_url}/clan")
        assert resp.status_code == 200
        assert resp.json() == {"ok": True, "attempt": 3}
        assert calls["count"] == 3
    finally:
        server.shutdown()
        server.server_close()


def test_session_retries_429_502_504_until_200():
    server, base_url, calls = _start_sequence_server([429, 502, 504, 200])
    try:
        with build_http_session(timeout=5.0, max_retries=4, backoff_factor=0.0) as session:
            resp = session.get(f"{base_url}/events")
        assert resp.status_code == 200
        assert calls["count"] == 4
    finally:
        server.shutdown()
        server.server_close()


def test_session_returns_503_after_exhausting_retries():
    server, base_url, calls = _start_sequence_server([503, 503, 503])
    try:
        with build_http_session(timeout=5.0, max_retries=2, backoff_factor=0.0) as session:
            resp = session.get(f"{base_url}/maintenance")
        assert resp.status_code == 503
        assert calls["count"] == 3  # 1 tentativa inicial + 2 retries
    finally:
        server.shutdown()
        server.server_close()


def test_timeout_adapter_applies_default_timeout(monkeypatch):
    adapter = TimeoutHTTPAdapter(timeout=7.5)
    captured = {}

    def fake_send(self, request, **kwargs):
        captured["timeout"] = kwargs.get("timeout")
        return requests.Response()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    adapter.send(requests.PreparedRequest())
    assert captured["timeout"] == 7.5


def test_session_raises_timeout_on_slow_server():
    server, base_url, _ = _start_sequence_server([200], delay_seconds=0.4)
    try:
        with build_http_session(timeout=0.1, max_retries=0, backoff_factor=0.0) as session:
            # urllib3 Retry(read=0) encapsula ReadTimeoutError em MaxRetryError -> requests ConnectionError
            with pytest.raises((requests.exceptions.Timeout, requests.exceptions.ConnectionError)) as exc_info:
                session.get(f"{base_url}/slow")
            assert "Read timed out" in str(exc_info.value)
    finally:
        server.shutdown()
        server.server_close()
