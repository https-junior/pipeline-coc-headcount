"""Testes de autenticação dinâmica, validação HTTP, revogação e ausência de vazamento em logs."""

from __future__ import annotations

import logging
from typing import Any

import pytest
import requests

from src.coc_auth import obter_token_dinamico, revogar_chave_dinamica


class FakeResponse:
    def __init__(self, status_code: int, json_data: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self._json_data = json_data
        self.text = text

    def json(self):
        if isinstance(self._json_data, Exception):
            raise self._json_data
        return self._json_data


class FakeSession:
    def __init__(self, responses: dict[str, FakeResponse]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str, Any]] = []
        self.closed = False

    def post(self, url: str, json: Any = None, timeout: Any = None):
        self.calls.append(("POST", url, json))
        return self.responses[url]

    def get(self, url: str, timeout: Any = None):
        self.calls.append(("GET", url, None))
        return self.responses[url]

    def close(self) -> None:
        self.closed = True


def _build_happy_sessions():
    portal = FakeSession(
        {
            "https://developer.clashofclans.com/api/login": FakeResponse(200, {"status": {"message": "ok"}}),
            "https://developer.clashofclans.com/api/apikey/list": FakeResponse(
                200,
                {
                    "keys": [
                        {"id": "old-bot-id", "name": "GitHub_Automacao"},
                        {"id": "manual-key-id", "name": "Chave_Manual"},
                    ]
                },
            ),
            "https://developer.clashofclans.com/api/apikey/revoke": FakeResponse(200, {}),
            "https://developer.clashofclans.com/api/apikey/create": FakeResponse(
                200,
                {"key": {"id": "new-bot-id", "key": "SUPER-SECRET-TOKEN-123"}},
            ),
        }
    )
    ip_session = FakeSession({"https://api.ipify.org": FakeResponse(200, text="203.0.113.42")})
    return portal, ip_session


def test_obter_token_dinamico_sucesso_revoga_antigas_e_nao_vaza_segredos(caplog):
    portal, ip_session = _build_happy_sessions()
    email = "bot-user@example.com"
    password = "ULTRA-SECRET-PASSWORD"

    with caplog.at_level(logging.DEBUG):
        chave = obter_token_dinamico(email, password, session=portal, ip_session=ip_session)

    assert chave.token == "SUPER-SECRET-TOKEN-123"
    assert chave.key_id == "new-bot-id"
    assert chave.session is portal

    revoke_calls = [c for c in portal.calls if c[1].endswith("/apikey/revoke")]
    assert len(revoke_calls) == 1
    assert revoke_calls[0][2] == {"id": "old-bot-id"}

    create_calls = [c for c in portal.calls if c[1].endswith("/apikey/create")]
    assert len(create_calls) == 1
    assert create_calls[0][2]["cidrRanges"] == ["203.0.113.42"]

    assert email not in caplog.text
    assert password not in caplog.text
    assert "SUPER-SECRET-TOKEN-123" not in caplog.text
    assert "203.0.113.42" not in caplog.text


def test_obter_token_dinamico_falha_login():
    portal, ip_session = _build_happy_sessions()
    portal.responses["https://developer.clashofclans.com/api/login"] = FakeResponse(401, {})
    with pytest.raises(RuntimeError, match="HTTP 401"):
        obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)


def test_obter_token_dinamico_falha_ipify_status():
    portal, ip_session = _build_happy_sessions()
    ip_session.responses["https://api.ipify.org"] = FakeResponse(503, text="error")
    with pytest.raises(RuntimeError, match="api.ipify.org"):
        obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)


def test_obter_token_dinamico_falha_ipify_invalido():
    portal, ip_session = _build_happy_sessions()
    ip_session.responses["https://api.ipify.org"] = FakeResponse(200, text="not-an-ip")
    with pytest.raises(RuntimeError, match="inválido"):
        obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)


def test_obter_token_dinamico_falha_apikey_list():
    portal, ip_session = _build_happy_sessions()
    portal.responses["https://developer.clashofclans.com/api/apikey/list"] = FakeResponse(500, {})
    with pytest.raises(RuntimeError, match="apikey/list"):
        obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)


def test_obter_token_dinamico_falha_apikey_create_status():
    portal, ip_session = _build_happy_sessions()
    portal.responses["https://developer.clashofclans.com/api/apikey/create"] = FakeResponse(400, {})
    with pytest.raises(RuntimeError, match="apikey/create"):
        obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)


def test_obter_token_dinamico_falha_apikey_create_sem_key(caplog):
    portal, ip_session = _build_happy_sessions()
    portal.responses["https://developer.clashofclans.com/api/apikey/create"] = FakeResponse(
        200, {"error": "limitReached", "secret": "SHOULD-NOT-LEAK"}
    )
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(RuntimeError, match="objeto 'key'"):
            obter_token_dinamico("user@example.com", "secret", session=portal, ip_session=ip_session)
    assert "SHOULD-NOT-LEAK" not in caplog.text


def test_revogar_chave_dinamica_tolera_erro_de_rede():
    class FailingSession:
        def post(self, *args, **kwargs):
            raise requests.ConnectionError("network down")

    assert revogar_chave_dinamica(FailingSession(), "id-123") is False


def test_revogar_chave_dinamica_retorna_false_em_http_erro():
    session = FakeSession({"https://developer.clashofclans.com/api/apikey/revoke": FakeResponse(500)})
    assert revogar_chave_dinamica(session, "id-123") is False
