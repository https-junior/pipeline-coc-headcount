"""Testes de orquestração: revogação obrigatória no finally e tolerância a falhas parciais."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.coc_auth import ChaveTemporaria
from src.coc_client import CoCClient
from src.config import PipelineConfig
from src.pipeline import run_pipeline


class DummySession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _make_config() -> PipelineConfig:
    return PipelineConfig(
        supercell_email="bot@example.com",
        supercell_password="secret",
        gcp_credentials_json='{"type": "service_account"}',
        gcp_credentials_path="credenciais.json",
        spreadsheet_id="SHEET_ID",
        clan_tag="#2C8UR0G0L",
        http_timeout=5.0,
        http_max_retries=2,
        http_backoff_factor=0.0,
    )


def test_run_pipeline_revoga_chave_em_sucesso(sample_clan_payload, sample_players_payload):
    portal_session = DummySession()
    revoke_calls = []
    captured_datasets = {}

    class FakeCoC:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get_clan(self):
            return sample_clan_payload

        def get_current_war(self):
            return {"state": "notInWar"}

        def get_league_group(self):
            return None

        def get_cwl_wars(self, grupo):
            return []

        def get_capital_raid_seasons(self, limit=1):
            return None

        def get_players(self, tags):
            return sample_players_payload

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-1", key_id="key-1", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, **kwargs):
        captured_datasets["ds"] = datasets
        return {"DADOS": True, "SNAPSHOTS_ENRIQUECIDOS": True, "CLA_META_RAW": True}

    res = run_pipeline(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 17, 0, tzinfo=timezone.utc),
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        sheets_loader_fn=fake_loader,
    )

    assert res == {"DADOS": True, "SNAPSHOTS_ENRIQUECIDOS": True, "CLA_META_RAW": True}
    assert revoke_calls == [(portal_session, "key-1")]
    assert portal_session.closed is True
    assert len(captured_datasets["ds"].dados) == 3


@pytest.mark.parametrize("fail_stage", ["clan", "sheets"])
def test_run_pipeline_revoga_chave_mesmo_com_excecao(fail_stage, sample_clan_payload):
    portal_session = DummySession()
    revoke_calls = []

    class FakeCoC:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get_clan(self):
            if fail_stage == "clan":
                raise RuntimeError("API indisponível")
            return sample_clan_payload

        def get_current_war(self):
            return {"state": "notInWar"}

        def get_league_group(self):
            return None

        def get_cwl_wars(self, grupo):
            return []

        def get_capital_raid_seasons(self, limit=1):
            return None

        def get_players(self, tags):
            return {}

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-2", key_id="key-2", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, **kwargs):
        if fail_stage == "sheets":
            raise RuntimeError("Erro no Sheets")
        return {}

    with pytest.raises(RuntimeError):
        run_pipeline(
            _make_config(),
            auth_fn=fake_auth,
            revoke_fn=fake_revoke,
            coc_client_cls=FakeCoC,
            sheets_loader_fn=fake_loader,
        )

    assert revoke_calls == [(portal_session, "key-2")]
    assert portal_session.closed is True


def test_coc_client_get_players_tolera_falha_individual():
    class FakeResp:
        def __init__(self, status_code, data=None):
            self.status_code = status_code
            self._data = data

        def json(self):
            return self._data

    class FakePlayerSession:
        def __init__(self):
            self.headers = {}

        def get(self, url, timeout=None):
            if "%23BBB222" in url:
                return FakeResp(503, None)
            if "%23CCC333" in url:
                return FakeResp(404, None)
            return FakeResp(200, {"tag": "#AAA111", "warStars": 500})

        def close(self):
            pass

    client = CoCClient("tok", "#2C8UR0G0L", session=FakePlayerSession())
    perfis = client.get_players(["#AAA111", "#BBB222", "#CCC333"])
    assert perfis["#AAA111"] == {"tag": "#AAA111", "warStars": 500}
    assert perfis["#BBB222"] is None
    assert perfis["#CCC333"] is None
