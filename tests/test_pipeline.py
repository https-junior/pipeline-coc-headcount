"""Testes de orquestração PostgreSQL, revogação no finally, sanitização de segredos e CLI."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
import logging

import pytest

import main as main_cli
from src.coc_auth import ChaveTemporaria
from src.coc_client import CoCClient
from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_DIM_MEMBROS,
    ABA_FATO_EVENTOS,
    ABA_FATO_SEMANAL,
    ABA_RESUMO_CLA,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    PipelineConfig,
)
from src.pipeline import run_modeling, run_pipeline
from src.postgres_loader import aplicar_migrations, carregar_datasets_no_postgres
from src.transformer import transformar_tudo
from tests.conftest import FakePgConn

TEST_DB_PASSWORD = "supersecret_pg_password"
TEST_DATABASE_URL = (
    f"postgresql://neon_user:{TEST_DB_PASSWORD}"
    "@ep-demo-pooler.aws.neon.tech/neondb?sslmode=require"
)


class DummySession:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _make_config(*, timezone_name: str = "America/Sao_Paulo") -> PipelineConfig:
    return PipelineConfig(
        supercell_email="bot@example.com",
        supercell_password="supercell-secret-pass",
        database_url=TEST_DATABASE_URL,
        clan_tag="#2C8UR0G0L",
        http_timeout=5.0,
        http_max_retries=2,
        http_backoff_factor=0.0,
        timezone_name=timezone_name,
    )


def _make_fake_coc_cls(sample_clan_payload, sample_players_payload=None, *, fail_clan: bool = False):
    class FakeCoC:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def get_clan(self):
            if fail_clan:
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
            return sample_players_payload if sample_players_payload is not None else {}

    return FakeCoC


def test_run_pipeline_revoga_chave_em_sucesso(sample_clan_payload, sample_players_payload):
    portal_session = DummySession()
    revoke_calls = []
    captured = {}
    db_conn = FakePgConn()
    applied_calls = []

    def fake_conn_factory(dsn: str):
        assert dsn == TEST_DATABASE_URL
        return db_conn

    def fake_migrations(conn):
        applied_calls.append(conn)
        return aplicar_migrations(conn)

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-1", key_id="key-1", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, *, clan_tag, conn):
        assert clan_tag == "#2C8UR0G0L"
        assert conn is db_conn
        captured["ds"] = datasets
        return {
            ABA_DADOS: True,
            ABA_SNAPSHOTS_ENRIQUECIDOS: True,
            ABA_CLA_META_RAW: True,
        }

    def fake_model(*args, **kwargs):
        captured["model_kwargs"] = kwargs
        return {
            "db": {
                ABA_DIM_MEMBROS: 3,
                ABA_FATO_SEMANAL: 3,
                ABA_FATO_EVENTOS: 0,
                ABA_RESUMO_CLA: 1,
            },
            "rows": {
                ABA_DIM_MEMBROS: 3,
                ABA_FATO_SEMANAL: 3,
                ABA_FATO_EVENTOS: 0,
                ABA_RESUMO_CLA: 1,
            },
        }

    res = run_pipeline(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 17, 0, tzinfo=timezone.utc),
        conn_factory=fake_conn_factory,
        migrations_fn=fake_migrations,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=_make_fake_coc_cls(sample_clan_payload, sample_players_payload),
        badge_download_fn=lambda *a, **kw: None,
        db_loader_fn=fake_loader,
        modeling_fn=fake_model,
    )

    assert res["coleta"] == {
        ABA_DADOS: True,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }
    assert res["modelagem"]["rows"][ABA_DIM_MEMBROS] == 3
    assert res["etl_run_id"] == 1
    assert applied_calls == [db_conn]
    assert "001_initial_schema.sql" in db_conn.applied_migrations
    assert captured["model_kwargs"]["conn"] is db_conn
    assert captured["model_kwargs"]["record_etl_run"] is False
    assert captured["model_kwargs"]["apply_migrations"] is False
    assert db_conn.etl_runs[1]["mode"] == "full"
    assert db_conn.etl_runs[1]["status"] == "SUCCESS"
    assert db_conn.etl_runs[1]["rows_bronze"] == 7
    assert db_conn.etl_runs[1]["rows_gold"] == 7
    assert db_conn.etl_runs[1]["error_message"] is None
    assert db_conn.closed is True
    assert revoke_calls == [(portal_session, "key-1")]
    assert portal_session.closed is True
    assert len(captured["ds"].dados) == 3


@pytest.mark.parametrize("fail_stage", ["clan", "db"])
def test_run_pipeline_revoga_chave_mesmo_com_excecao(fail_stage, sample_clan_payload):
    portal_session = DummySession()
    revoke_calls = []
    db_conn = FakePgConn()

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-2", key_id="key-2", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, *, clan_tag, conn):
        if fail_stage == "db":
            raise RuntimeError("Erro no PostgreSQL")
        return {}

    with pytest.raises(RuntimeError):
        run_pipeline(
            _make_config(),
            conn_factory=lambda _dsn: db_conn,
            auth_fn=fake_auth,
            revoke_fn=fake_revoke,
            coc_client_cls=_make_fake_coc_cls(
                sample_clan_payload,
                fail_clan=(fail_stage == "clan"),
            ),
            badge_download_fn=lambda *a, **kw: None,
            db_loader_fn=fake_loader,
        )

    assert revoke_calls == [(portal_session, "key-2")]
    assert portal_session.closed is True
    assert db_conn.closed is True
    assert db_conn.etl_runs[1]["mode"] == "full"
    assert db_conn.etl_runs[1]["status"] == "FAILED"
    assert db_conn.etl_runs[1]["error_message"]
    expected_msg = "API indisponível" if fail_stage == "clan" else "Erro no PostgreSQL"
    assert expected_msg in db_conn.etl_runs[1]["error_message"]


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
        return {"rows": {ABA_DIM_MEMBROS: 10}, "etl_run_id": 42}

    res = run_pipeline(
        _make_config(),
        only_model=True,
        auth_fn=fail_auth,
        modeling_fn=fake_model,
        write_db=False,
        write_json=True,
        dashboard_path="custom.json",
    )
    assert res == {
        "coleta": None,
        "modelagem": {"rows": {ABA_DIM_MEMBROS: 10}, "etl_run_id": 42},
        "etl_run_id": 42,
    }
    assert called["kwargs"]["write_db"] is False
    assert called["kwargs"]["write_json"] is True
    assert called["kwargs"]["dashboard_path"] == "custom.json"


def test_run_pipeline_skip_model_e_revogacao_em_erro_de_modelagem(sample_clan_payload):
    portal_session = DummySession()
    revoke_calls = []
    db_conn_skip = FakePgConn()

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-3", key_id="key-3", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    def fake_loader(datasets, *, clan_tag, conn):
        return {ABA_DADOS: True}

    def fail_model(*args, **kwargs):
        raise RuntimeError("Falha na modelagem")

    # skip_model=True não chama modeling_fn
    res = run_pipeline(
        _make_config(),
        conn_factory=lambda _dsn: db_conn_skip,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=_make_fake_coc_cls(sample_clan_payload),
        badge_download_fn=lambda *a, **kw: None,
        db_loader_fn=fake_loader,
        modeling_fn=fail_model,
        skip_model=True,
    )
    assert res == {"coleta": {ABA_DADOS: True}, "modelagem": None, "etl_run_id": 1}
    assert db_conn_skip.etl_runs[1]["mode"] == "skip_model"
    assert db_conn_skip.etl_runs[1]["status"] == "SUCCESS"
    assert db_conn_skip.etl_runs[1]["rows_bronze"] == 3
    assert db_conn_skip.etl_runs[1]["rows_gold"] == 0
    assert db_conn_skip.closed is True
    assert revoke_calls == [(portal_session, "key-3")]

    # Erro na modelagem ainda revoga a chave no finally, marca FAILED e fecha conexão
    revoke_calls.clear()
    portal_session.closed = False
    db_conn_fail = FakePgConn()
    with pytest.raises(RuntimeError, match="Falha na modelagem"):
        run_pipeline(
            _make_config(),
            conn_factory=lambda _dsn: db_conn_fail,
            auth_fn=fake_auth,
            revoke_fn=fake_revoke,
            coc_client_cls=_make_fake_coc_cls(sample_clan_payload),
            badge_download_fn=lambda *a, **kw: None,
            db_loader_fn=fake_loader,
            modeling_fn=fail_model,
        )
    assert revoke_calls == [(portal_session, "key-3")]
    assert portal_session.closed is True
    assert db_conn_fail.etl_runs[1]["mode"] == "full"
    assert db_conn_fail.etl_runs[1]["status"] == "FAILED"
    assert "Falha na modelagem" in db_conn_fail.etl_runs[1]["error_message"]
    assert db_conn_fail.closed is True


def test_run_modeling_end_to_end_com_fake_postgres(
    sample_clan_payload,
    sample_players_payload,
    tmp_path,
):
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
    db_conn = FakePgConn()
    carregar_datasets_no_postgres(datasets, clan_tag="#2C8UR0G0L", conn=db_conn)

    json_out = tmp_path / "dashboard.json"
    res = run_modeling(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 30, 0, tzinfo=timezone.utc),
        conn_factory=lambda _dsn: db_conn,
        write_db=True,
        write_json=True,
        dashboard_path=str(json_out),
    )
    assert res["rows"][ABA_DIM_MEMBROS] == 3
    assert res["db"][ABA_DIM_MEMBROS] == 3
    assert res["etl_run_id"] == 1
    assert "001_initial_schema.sql" in db_conn.applied_migrations
    assert len(db_conn.gold_tables["dim_membros"]) == 3
    assert len(db_conn.gold_tables["fato_semanal"]) == 3
    assert "fato_eventos" in db_conn.gold_tables
    assert len(db_conn.gold_tables["resumo_cla"]) == 1
    assert db_conn.etl_runs[1]["mode"] == "only_model"
    assert db_conn.etl_runs[1]["status"] == "SUCCESS"
    assert db_conn.etl_runs[1]["rows_gold"] == sum(res["db"].values())
    assert db_conn.closed is True
    assert json_out.is_file()

    # Dry-run / --skip-db-write: não grava em gold nem em bronze.etl_runs
    db_conn_dry = FakePgConn()
    carregar_datasets_no_postgres(datasets, clan_tag="#2C8UR0G0L", conn=db_conn_dry)
    res_dry = run_modeling(
        _make_config(),
        now_dt=datetime(2026, 12, 21, 22, 30, 0, tzinfo=timezone.utc),
        conn_factory=lambda _dsn: db_conn_dry,
        write_db=False,
        write_json=False,
    )
    assert res_dry["db"] is None
    assert res_dry["dashboard_json"] is None
    assert res_dry["etl_run_id"] is None
    assert res_dry["rows"][ABA_DIM_MEMBROS] == 3
    assert db_conn_dry.gold_tables == {}
    assert db_conn_dry.etl_runs == {}
    assert db_conn_dry.closed is True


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


def test_run_pipeline_baixa_brasao_e_tolera_falha_sem_derrubar(
    sample_clan_payload,
    sample_players_payload,
    tmp_path,
):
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

    def fake_loader(datasets, *, clan_tag, conn):
        call_order.append("loader")
        return {ABA_DADOS: True}

    def fake_model(*args, **kwargs):
        call_order.append("model")
        assert badge_file.is_file()
        return {"rows": {ABA_DIM_MEMBROS: 3}}

    db_conn_ok = FakePgConn()
    res = run_pipeline(
        _make_config(),
        conn_factory=lambda _dsn: db_conn_ok,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=_make_fake_coc_cls(clan_with_badge, sample_players_payload),
        badge_download_fn=fake_badge_ok,
        db_loader_fn=fake_loader,
        modeling_fn=fake_model,
        badge_path=str(badge_file),
    )
    assert res["coleta"] == {ABA_DADOS: True}
    assert res["modelagem"] == {"rows": {ABA_DIM_MEMBROS: 3}}
    assert call_order == ["badge", "loader", "model"]
    assert revoke_calls == [(portal_session, "key-b")]
    assert portal_session.closed is True
    assert db_conn_ok.closed is True

    # Falha inesperada no download do brasão não derruba o pipeline
    call_order.clear()
    revoke_calls.clear()
    portal_session.closed = False
    db_conn_warn = FakePgConn()

    def fake_badge_fail(dados_cla, output_path, timeout=None):
        call_order.append("badge_fail")
        raise requests.ConnectionError("network down")

    res2 = run_pipeline(
        _make_config(),
        conn_factory=lambda _dsn: db_conn_warn,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=_make_fake_coc_cls(clan_with_badge, sample_players_payload),
        badge_download_fn=fake_badge_fail,
        db_loader_fn=fake_loader,
        modeling_fn=fake_model,
        badge_path=str(badge_file),
    )
    assert res2["coleta"] == {ABA_DADOS: True}
    assert res2["modelagem"] == {"rows": {ABA_DIM_MEMBROS: 3}}
    assert call_order == ["badge_fail", "loader", "model"]
    assert revoke_calls == [(portal_session, "key-b")]
    assert portal_session.closed is True
    assert db_conn_warn.closed is True


def test_run_pipeline_banco_novo_aplica_migrations_e_propaga_timezone(
    sample_clan_payload,
    sample_players_payload,
    tmp_path,
):
    portal_session = DummySession()
    revoke_calls = []
    db_conn = FakePgConn()
    cfg = _make_config(timezone_name="Europe/Lisbon")

    def fake_auth(*args, **kwargs):
        return ChaveTemporaria(token="tok-pt", key_id="key-pt", session=portal_session)

    def fake_revoke(session, key_id, **kwargs):
        revoke_calls.append((session, key_id))
        return True

    json_out = tmp_path / "dashboard.json"
    dt_utc = datetime(2026, 7, 15, 23, 30, 0, tzinfo=timezone.utc)
    res = run_pipeline(
        cfg,
        now_dt=dt_utc,
        conn_factory=lambda _dsn: db_conn,
        auth_fn=fake_auth,
        revoke_fn=fake_revoke,
        coc_client_cls=_make_fake_coc_cls(sample_clan_payload, sample_players_payload),
        badge_download_fn=lambda *a, **kw: None,
        db_loader_fn=carregar_datasets_no_postgres,
        modeling_fn=run_modeling,
        dashboard_path=str(json_out),
    )

    assert res["coleta"][ABA_DADOS] is True
    assert "001_initial_schema.sql" in db_conn.applied_migrations
    assert len(db_conn.bronze_tables["raw_member_daily"]) == 3
    assert len(db_conn.bronze_tables["raw_member_snapshot"]) == 3
    assert len(db_conn.bronze_tables["raw_clan_meta"]) == 1
    assert len(db_conn.gold_tables["dim_membros"]) == 3
    assert len(db_conn.gold_tables["fato_semanal"]) == 3
    assert len(db_conn.gold_tables["resumo_cla"]) == 1
    assert db_conn.bronze_tables["raw_member_daily"][0][-1] == "2026-07-16 00:30:00"
    assert db_conn.etl_runs[1]["mode"] == "full"
    assert db_conn.etl_runs[1]["status"] == "SUCCESS"
    assert db_conn.etl_runs[1]["rows_bronze"] == 7
    assert db_conn.etl_runs[1]["rows_gold"] > 0
    assert db_conn.etl_runs[1]["data_tratada"] == date(2026, 7, 16)
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["generated_at"] == "2026-07-16T00:30:00+01:00"
    assert payload["clan_summary"]["date_start"] == "2026-07-16"
    assert db_conn.closed is True
    assert revoke_calls == [(portal_session, "key-pt")]
    assert portal_session.closed is True


def test_run_pipeline_e_run_modeling_sanitizam_database_url_em_erros(
    sample_clan_payload,
    caplog,
):
    cfg = _make_config()

    # 1. Falha ao abrir conexão contendo DATABASE_URL
    def fail_connect(dsn: str):
        raise RuntimeError(f"connection failed for {dsn}")

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(RuntimeError) as exc_conn:
            run_pipeline(cfg, conn_factory=fail_connect)
    assert TEST_DATABASE_URL not in str(exc_conn.value)
    assert TEST_DB_PASSWORD not in str(exc_conn.value)
    assert "[REDACTED]" in str(exc_conn.value)
    assert TEST_DATABASE_URL not in caplog.text
    assert TEST_DB_PASSWORD not in caplog.text

    # 2. Falha na carga bronze contendo DATABASE_URL e senha
    caplog.clear()
    db_conn = FakePgConn()
    portal_session = DummySession()

    def leak_loader(datasets, *, clan_tag, conn):
        raise RuntimeError(
            f"erro ao gravar usando {TEST_DATABASE_URL} (senha={TEST_DB_PASSWORD})"
        )

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(RuntimeError) as exc_loader:
            run_pipeline(
                cfg,
                conn_factory=lambda _dsn: db_conn,
                auth_fn=lambda *a, **kw: ChaveTemporaria(
                    token="tok-s", key_id="key-s", session=portal_session
                ),
                revoke_fn=lambda *a, **kw: True,
                coc_client_cls=_make_fake_coc_cls(sample_clan_payload),
                badge_download_fn=lambda *a, **kw: None,
                db_loader_fn=leak_loader,
            )
    err_msg = db_conn.etl_runs[1]["error_message"]
    assert TEST_DATABASE_URL not in str(exc_loader.value)
    assert TEST_DB_PASSWORD not in str(exc_loader.value)
    assert TEST_DATABASE_URL not in err_msg
    assert TEST_DB_PASSWORD not in err_msg
    assert "[REDACTED]" in err_msg
    assert TEST_DATABASE_URL not in caplog.text
    assert TEST_DB_PASSWORD not in caplog.text
    assert db_conn.closed is True
    assert portal_session.closed is True

    # 3. Falha em run_modeling contendo DATABASE_URL
    caplog.clear()
    db_conn_model = FakePgConn(
        applied_migrations={"001_initial_schema.sql"},
        fail_on="FROM bronze.raw_member_daily",
        fail_on_message=f"select failed dsn={TEST_DATABASE_URL}",
    )

    with caplog.at_level(logging.DEBUG):
        with pytest.raises(RuntimeError) as exc_model:
            run_modeling(cfg, conn_factory=lambda _dsn: db_conn_model)
    model_err_msg = db_conn_model.etl_runs[1]["error_message"]
    assert TEST_DATABASE_URL not in str(exc_model.value)
    assert TEST_DB_PASSWORD not in str(exc_model.value)
    assert TEST_DATABASE_URL not in model_err_msg
    assert TEST_DB_PASSWORD not in model_err_msg
    assert "[REDACTED]" in model_err_msg
    assert TEST_DATABASE_URL not in caplog.text
    assert TEST_DB_PASSWORD not in caplog.text
    assert db_conn_model.closed is True


def test_main_cli_flags(monkeypatch):
    calls = []

    def fake_run_pipeline(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(main_cli, "run_pipeline", fake_run_pipeline)

    main_cli.main([])
    main_cli.main(["--skip-db-write"])
    main_cli.main(["--only-model", "--dry-run"])
    main_cli.main(["--only-model", "--dry-run", "--output-json", "/tmp/out.json"])
    main_cli.main(["--skip-model", "--skip-json"])

    assert calls == [
        {
            "only_model": False,
            "skip_model": False,
            "write_db": True,
            "write_json": True,
            "dashboard_path": None,
        },
        {
            "only_model": False,
            "skip_model": False,
            "write_db": False,
            "write_json": True,
            "dashboard_path": None,
        },
        {
            "only_model": True,
            "skip_model": False,
            "write_db": False,
            "write_json": False,
            "dashboard_path": None,
        },
        {
            "only_model": True,
            "skip_model": False,
            "write_db": False,
            "write_json": True,
            "dashboard_path": "/tmp/out.json",
        },
        {
            "only_model": False,
            "skip_model": True,
            "write_db": True,
            "write_json": False,
            "dashboard_path": None,
        },
    ]

    with pytest.raises(SystemExit):
        main_cli.main(["--skip-sheets-write"])
