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

    def fake_model(*args, **kwargs):
        captured_datasets["model_called"] = True
        return {"rows": {"DIM_MEMBROS": 3}}

    res = run_pipeline(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 17, 0, tzinfo=timezone.utc),
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        sheets_loader_fn=fake_loader,
        modeling_fn=fake_model,
    )

    assert res == {
        "coleta": {"DADOS": True, "SNAPSHOTS_ENRIQUECIDOS": True, "CLA_META_RAW": True},
        "modelagem": {"rows": {"DIM_MEMBROS": 3}},
    }
    assert captured_datasets["model_called"] is True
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


def test_run_pipeline_only_model_nao_chama_auth_nem_api():
    def fail_auth(*args, **kwargs):
        raise AssertionError("auth_fn não deve ser chamada em modo --only-model")

    called = {}

    def fake_model(cfg, **kwargs):
        called["kwargs"] = kwargs
        return {"rows": {"DIM_MEMBROS": 10}}

    res = run_pipeline(
        _make_config(),
        only_model=True,
        auth_fn=fail_auth,
        modeling_fn=fake_model,
        write_sheets=False,
        write_json=True,
        dashboard_path="custom.json",
    )
    assert res == {"coleta": None, "modelagem": {"rows": {"DIM_MEMBROS": 10}}}
    assert called["kwargs"]["write_sheets"] is False
    assert called["kwargs"]["write_json"] is True
    assert called["kwargs"]["dashboard_path"] == "custom.json"


def test_run_pipeline_skip_model_e_revogacao_em_erro_de_modelagem(sample_clan_payload):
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
        return ChaveTemporaria(token="tok-3", key_id="key-3", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, **kwargs):
        return {"DADOS": True}

    def fail_model(*args, **kwargs):
        raise RuntimeError("Falha na modelagem")

    # skip_model=True não chama modeling_fn
    res = run_pipeline(
        _make_config(),
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        sheets_loader_fn=fake_loader,
        modeling_fn=fail_model,
        skip_model=True,
    )
    assert res == {"coleta": {"DADOS": True}, "modelagem": None}
    assert revoke_calls == [(portal_session, "key-3")]

    # Erro na modelagem ainda revoga a chave no finally
    revoke_calls.clear()
    portal_session.closed = False
    with pytest.raises(RuntimeError, match="Falha na modelagem"):
        run_pipeline(
            _make_config(),
            auth_fn=fake_auth,
            revoke_fn=fake_revoke,
            coc_client_cls=FakeCoC,
            sheets_loader_fn=fake_loader,
            modeling_fn=fail_model,
        )
    assert revoke_calls == [(portal_session, "key-3")]
    assert portal_session.closed is True


def test_run_modeling_end_to_end_com_fake_gspread(sample_clan_payload, sample_players_payload, tmp_path):
    from src.config import ABA_DADOS, ABA_DIM_MEMBROS, DADOS_COLUMNS
    from src.pipeline import run_modeling
    from src.sheets_loader import carregar_datasets_no_sheets
    from src.transformer import transformar_tudo
    from tests.conftest import FakeGspreadClient, FakeSpreadsheet, FakeWorksheet

    datasets = transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra={"state": "notInWar"},
        dados_liga_grupo=None,
        guerras_cwl=[],
        dados_capital=None,
        perfis_jogadores=sample_players_payload,
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=datetime(2026, 12, 21, 22, 17, 0, tzinfo=timezone.utc),
    )
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[list(DADOS_COLUMNS)], sheet_id=0)
    spreadsheet = FakeSpreadsheet(
        {ABA_DADOS: ws_dados},
        basic_filters={ABA_DADOS: {"range": {"endColumnIndex": 17, "endRowIndex": 151}}},
    )
    gc = FakeGspreadClient({"SHEET_ID": spreadsheet})
    carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID", gc=gc)

    json_out = tmp_path / "dashboard.json"
    res = run_modeling(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 30, 0, tzinfo=timezone.utc),
        gc=gc,
        write_sheets=True,
        write_json=True,
        dashboard_path=str(json_out),
    )
    assert res["rows"]["DIM_MEMBROS"] == 3
    assert res["sheets"]["filtro_dados_limpo"] is True
    assert ABA_DIM_MEMBROS in spreadsheet.worksheets
    assert json_out.is_file()


def test_extrair_url_brasao_prioridade_e_fallbacks():
    from src.coc_client import extrair_url_brasao

    assert extrair_url_brasao(None) is None
    assert extrair_url_brasao({}) is None
    assert extrair_url_brasao({"badgeUrls": "invalid"}) is None
    assert extrair_url_brasao({"badgeUrls": {"large": "ftp://invalid", "medium": "  "}}) is None
    assert (
        extrair_url_brasao(
            {
                "badgeUrls": {
                    "small": "https://cdn.example/s.png",
                    "medium": "https://cdn.example/m.png",
                    "large": "https://cdn.example/l.png",
                }
            }
        )
        == "https://cdn.example/l.png"
    )
    assert (
        extrair_url_brasao(
            {"badgeUrls": {"small": "https://cdn.example/s.png", "medium": "https://cdn.example/m.png"}}
        )
        == "https://cdn.example/m.png"
    )
    assert extrair_url_brasao({"badgeUrls": {"small": " https://cdn.example/s.png "}}) == "https://cdn.example/s.png"


def test_baixar_brasao_cla_sucesso_salva_png(tmp_path):
    from src.coc_client import PNG_MAGIC, baixar_brasao_cla

    png_bytes = PNG_MAGIC + b"fake-valid-png-payload"
    requested_urls = []

    class FakeResp:
        status_code = 200
        content = png_bytes

    class FakeImgSession:
        def get(self, url, timeout=None):
            requested_urls.append((url, timeout))
            return FakeResp()

        def close(self):
            pass

    destino = tmp_path / "docs" / "data" / "clan-badge.png"
    saved = baixar_brasao_cla(
        {
            "badgeUrls": {
                "small": "https://cdn.example/small.png",
                "large": "https://cdn.example/large.png",
            }
        },
        output_path=destino,
        session=FakeImgSession(),
        timeout=7.5,
    )
    assert saved == destino
    assert destino.is_file()
    assert destino.read_bytes() == png_bytes
    assert requested_urls == [("https://cdn.example/large.png", 7.5)]


def test_baixar_brasao_cla_resiliente_a_erro_de_rede_http_e_conteudo_invalido(tmp_path, caplog):
    import logging
    import requests
    from src.coc_client import PNG_MAGIC, baixar_brasao_cla

    destino = tmp_path / "clan-badge.png"
    valid_existing = PNG_MAGIC + b"original-badge"
    destino.write_bytes(valid_existing)

    dados = {"badgeUrls": {"large": "https://cdn.example/large.png"}}

    class TimeoutSession:
        def get(self, url, timeout=None):
            raise requests.Timeout("timed out")

    class Http503Session:
        def get(self, url, timeout=None):
            return type("Resp", (), {"status_code": 503, "content": b""})()

    class HtmlSession:
        def get(self, url, timeout=None):
            return type("Resp", (), {"status_code": 200, "content": b"<html>error</html>"})()

    with caplog.at_level(logging.WARNING):
        assert baixar_brasao_cla(dados, output_path=destino, session=TimeoutSession()) is None
        assert baixar_brasao_cla(dados, output_path=destino, session=Http503Session()) is None
        assert baixar_brasao_cla(dados, output_path=destino, session=HtmlSession()) is None

    # Nunca sobrescreve um PNG válido existente e sempre registra WARNING
    assert destino.read_bytes() == valid_existing
    warning_messages = [r.message for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warning_messages) >= 3


def test_run_pipeline_baixa_brasao_e_tolera_falha_sem_derrubar(sample_clan_payload, sample_players_payload, tmp_path):
    import requests
    from src.coc_client import PNG_MAGIC

    portal_session = DummySession()
    revoke_calls = []
    call_order = []
    badge_file = tmp_path / "clan-badge.png"
    clan_with_badge = {
        **sample_clan_payload,
        "badgeUrls": {"large": "https://cdn.example/badge.png"},
    }

    class FakeCoC:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get_clan(self):
            return clan_with_badge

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
        return ChaveTemporaria(token="tok-b", key_id="key-b", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_badge_ok(dados_cla, output_path, timeout=None):
        call_order.append("badge")
        assert dados_cla["badgeUrls"]["large"] == "https://cdn.example/badge.png"
        badge_file.write_bytes(PNG_MAGIC + b"ok")
        return badge_file

    def fake_loader(datasets, **kwargs):
        call_order.append("loader")
        return {"DADOS": True}

    def fake_model(*args, **kwargs):
        call_order.append("model")
        assert badge_file.is_file()
        return {"rows": {"DIM_MEMBROS": 3}}

    res = run_pipeline(
        _make_config(),
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        badge_download_fn=fake_badge_ok,
        sheets_loader_fn=fake_loader,
        modeling_fn=fake_model,
        badge_path=str(badge_file),
    )
    assert res == {"coleta": {"DADOS": True}, "modelagem": {"rows": {"DIM_MEMBROS": 3}}}
    assert call_order == ["badge", "loader", "model"]
    assert revoke_calls == [(portal_session, "key-b")]
    assert portal_session.closed is True

    # Falha inesperada no download do brasão não derruba o pipeline
    call_order.clear()
    revoke_calls.clear()
    portal_session.closed = False

    def fake_badge_fail(dados_cla, output_path, timeout=None):
        call_order.append("badge_fail")
        raise requests.ConnectionError("network down")

    res2 = run_pipeline(
        _make_config(),
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        badge_download_fn=fake_badge_fail,
        sheets_loader_fn=fake_loader,
        modeling_fn=fake_model,
        badge_path=str(badge_file),
    )
    assert res2 == {"coleta": {"DADOS": True}, "modelagem": {"rows": {"DIM_MEMBROS": 3}}}
    assert call_order == ["badge_fail", "loader", "model"]
    assert revoke_calls == [(portal_session, "key-b")]
    assert portal_session.closed is True


def test_run_pipeline_planilha_nova_cria_dados_e_propaga_timezone(
    sample_clan_payload,
    sample_players_payload,
    tmp_path,
):
    import json
    from src.config import ABA_DADOS, ABA_DIM_MEMBROS
    from src.pipeline import run_modeling
    from src.sheets_loader import carregar_datasets_no_sheets
    from tests.conftest import FakeGspreadClient, FakeSpreadsheet

    portal_session = DummySession()
    revoke_calls = []
    spreadsheet = FakeSpreadsheet({})
    gc = FakeGspreadClient({"NEW_SHEET": spreadsheet})
    cfg = PipelineConfig(
        supercell_email="bot@example.com",
        supercell_password="secret",
        gcp_credentials_json='{"type": "service_account"}',
        gcp_credentials_path="credenciais.json",
        spreadsheet_id="NEW_SHEET",
        clan_tag="#2C8UR0G0L",
        http_timeout=5.0,
        http_max_retries=2,
        http_backoff_factor=0.0,
        timezone_name="Europe/Lisbon",
    )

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
        return ChaveTemporaria(token="tok-pt", key_id="key-pt", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, **kwargs):
        return carregar_datasets_no_sheets(datasets, gc=gc, **kwargs)

    def fake_model(config_arg, **kwargs):
        return run_modeling(config_arg, gc=gc, **kwargs)

    json_out = tmp_path / "dashboard.json"
    dt_utc = datetime(2026, 7, 15, 23, 30, 0, tzinfo=timezone.utc)
    res = run_pipeline(
        cfg,
        now_dt=dt_utc,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=FakeCoC,
        badge_download_fn=lambda *a, **kw: None,
        sheets_loader_fn=fake_loader,
        modeling_fn=fake_model,
        dashboard_path=str(json_out),
    )

    assert res["coleta"][ABA_DADOS] is True
    assert ABA_DADOS in spreadsheet.worksheets
    assert ABA_DIM_MEMBROS in spreadsheet.worksheets
    assert spreadsheet.worksheets[ABA_DADOS].rows[1][-1] == "2026-07-16 00:30:00"
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["generated_at"] == "2026-07-16T00:30:00+01:00"
    assert payload["clan_summary"]["date_start"] == "2026-07-16"
    assert revoke_calls == [(portal_session, "key-pt")]
    assert portal_session.closed is True
