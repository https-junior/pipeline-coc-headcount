"""Testes unitários e de integração opcional (TEST_DATABASE_URL) para src/postgres_loader.py."""

from __future__ import annotations

from datetime import date, datetime, timezone
import os
from pathlib import Path
import re
from typing import Any

import pandas as pd
import pytest

from src.analytics import modelar_dados_analiticos
from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_DIM_MEMBROS,
    ABA_FATO_EVENTOS,
    ABA_FATO_SEMANAL,
    ABA_RESUMO_CLA,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    CLA_META_RAW_COLUMNS,
    DADOS_COLUMNS,
    DIM_MEMBROS_COLUMNS,
    FATO_EVENTOS_COLUMNS,
    FATO_SEMANAL_COLUMNS,
    RESUMO_CLA_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
)
import src.postgres_loader as pg_loader
from src.postgres_loader import (
    CLA_META_TO_SQL,
    DADOS_TO_SQL,
    DEFAULT_MIGRATIONS_DIR,
    DIM_MEMBROS_TO_SQL,
    FATO_EVENTOS_TO_SQL,
    FATO_SEMANAL_TO_SQL,
    RESUMO_CLA_TO_SQL,
    SNAPSHOTS_TO_SQL,
    SchemaValidationError,
    aplicar_migrations,
    carregar_datasets_no_postgres,
    converter_valor_pg,
    criar_conexao,
    extrair_data_iso,
    extrair_data_tratada,
    finalizar_etl_run,
    iniciar_etl_run,
    ler_tabelas_brutas,
    materializar_modelo_analitico_postgres,
    registrar_etl_run,
)
from src.transformer import PipelineDatasets, transformar_tudo

_SNAKE_CASE_ASCII_RE = re.compile(r"^[a-z][a-z0-9_]*$")
TEST_DATABASE_URL = (os.getenv("TEST_DATABASE_URL") or "").strip()


class _FakeTransaction:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn

    def __enter__(self) -> _FakeTransaction:
        self.conn.tx_starts += 1
        self.conn.in_tx = True
        self.conn.events.append("BEGIN")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.conn.in_tx = False
        if exc_type is None:
            self.conn.tx_commits += 1
            self.conn.events.append("COMMIT")
        else:
            self.conn.tx_rollbacks += 1
            self.conn.events.append("ROLLBACK")
        return False


class _FakeCursor:
    def __init__(self, conn: _FakeConn) -> None:
        self.conn = conn
        self.rowcount: int = 0
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        normalized = " ".join(sql.split())
        self.conn.executed.append((normalized, params))
        self.conn.events.append(f"EXEC:{normalized}")
        self._rows = []
        self.rowcount = 0

        if self.conn.fail_on and self.conn.fail_on in normalized:
            raise RuntimeError(f"Falha simulada em: {self.conn.fail_on}")

        if "SELECT version FROM public.schema_migrations" in normalized:
            self._rows = [(v,) for v in sorted(self.conn.applied_migrations)]
        elif normalized.startswith("INSERT INTO public.schema_migrations"):
            if params:
                self.conn.applied_migrations.add(params[0])
            self.rowcount = 1
        elif normalized.startswith("INSERT INTO bronze.etl_runs") and "RETURNING run_id" in normalized:
            self.conn.next_run_id += 1
            self._rows = [(self.conn.next_run_id,)]
            self.rowcount = 1
        elif normalized.startswith("UPDATE bronze.etl_runs"):
            self.rowcount = 1
        elif normalized.startswith("SELECT ") and "FROM bronze.raw_member_daily" in normalized:
            self._rows = list(self.conn.select_results.get("raw_member_daily", []))
        elif normalized.startswith("SELECT ") and "FROM bronze.raw_member_snapshot" in normalized:
            self._rows = list(self.conn.select_results.get("raw_member_snapshot", []))
        elif normalized.startswith("SELECT ") and "FROM bronze.raw_clan_meta" in normalized:
            self._rows = list(self.conn.select_results.get("raw_clan_meta", []))

    def executemany(self, sql: str, params_seq: Any) -> None:
        normalized = " ".join(sql.split())
        rows = list(params_seq)
        self.conn.executemany_calls.append((normalized, rows))
        self.conn.events.append(f"MANY:{normalized}")

        if self.conn.fail_on and self.conn.fail_on in normalized:
            raise RuntimeError(f"Falha simulada em executemany: {self.conn.fail_on}")

        override = self.conn.rowcount_overrides.get(normalized)
        if override is not None:
            self.rowcount = override
        else:
            for key, val in self.conn.rowcount_overrides.items():
                if key in normalized:
                    self.rowcount = val
                    return
            self.rowcount = len(rows)

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class _FakeConn:
    def __init__(
        self,
        *,
        applied_migrations: set[str] | None = None,
        select_results: dict[str, list[tuple[Any, ...]]] | None = None,
        rowcount_overrides: dict[str, int] | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.applied_migrations: set[str] = set(applied_migrations or set())
        self.select_results: dict[str, list[tuple[Any, ...]]] = dict(select_results or {})
        self.rowcount_overrides: dict[str, int] = dict(rowcount_overrides or {})
        self.fail_on = fail_on
        self.executed: list[tuple[str, Any]] = []
        self.executemany_calls: list[tuple[str, list[tuple[Any, ...]]]] = []
        self.events: list[str] = []
        self.tx_starts = 0
        self.tx_commits = 0
        self.tx_rollbacks = 0
        self.in_tx = False
        self.next_run_id = 0

    def transaction(self) -> _FakeTransaction:
        return _FakeTransaction(self)

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)


def _make_datasets(
    sample_clan_payload: dict[str, Any],
    sample_current_war_payload: dict[str, Any],
    sample_league_group_payload: dict[str, Any],
    sample_cwl_wars_payload: list[dict[str, Any]],
    sample_capital_payload: dict[str, Any],
    sample_players_payload: dict[str, dict[str, Any] | None],
    *,
    dt_utc: datetime | None = None,
    clan_tag: str = "#2C8UR0G0L",
    war_override: dict[str, Any] | None = None,
    include_players: bool = True,
) -> PipelineDatasets:
    clan = dict(sample_clan_payload)
    clan["tag"] = clan_tag
    war = war_override if war_override is not None else sample_current_war_payload
    players = sample_players_payload if include_players else {}
    return transformar_tudo(
        dados_cla=clan,
        dados_guerra=war,
        dados_liga_grupo=sample_league_group_payload,
        guerras_cwl=sample_cwl_wars_payload,
        dados_capital=sample_capital_payload,
        perfis_jogadores=players,
        clan_tag=clan_tag,
        data_coleta_dt=dt_utc or datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc),
    )


def _assert_dataframes_equivalent(df_pg: pd.DataFrame, df_mem: pd.DataFrame, name: str) -> None:
    assert df_pg.columns.tolist() == df_mem.columns.tolist(), f"{name}: colunas divergentes"
    assert len(df_pg) == len(df_mem), f"{name}: contagem de linhas divergente"
    for idx in range(len(df_mem)):
        for col in df_mem.columns:
            v_pg = df_pg.iloc[idx][col]
            v_mem = df_mem.iloc[idx][col]
            if pd.isna(v_mem):
                assert pd.isna(v_pg), f"{name}[{idx}].{col}: esperava nulo, recebeu {v_pg!r}"
            elif isinstance(v_mem, float):
                assert float(v_pg) == pytest.approx(v_mem), f"{name}[{idx}].{col}: {v_pg!r} != {v_mem!r}"
            else:
                assert v_pg == v_mem, f"{name}[{idx}].{col}: {v_pg!r} != {v_mem!r}"


# ============================================================================
# TESTES UNITÁRIOS (sem rede nem banco externo)
# ============================================================================


def test_criar_conexao_forca_prepare_threshold_none_e_aceita_pooler(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, Any] = {}

    def fake_connect(dsn: str, **kwargs: Any) -> str:
        captured["dsn"] = dsn
        captured["kwargs"] = kwargs
        return "FAKE_CONN"

    monkeypatch.setattr(pg_loader.psycopg, "connect", fake_connect)

    url_pooler = "postgresql://user:pass@ep-cool-123-pooler.us-east-2.aws.neon.tech/neondb?sslmode=require"
    conn = criar_conexao(f"  {url_pooler}  ", connect_timeout=10)
    assert conn == "FAKE_CONN"
    assert captured["dsn"] == url_pooler
    assert captured["kwargs"]["prepare_threshold"] is None
    assert captured["kwargs"]["connect_timeout"] == 10

    # Passar prepare_threshold=None explicitamente é aceito
    criar_conexao(url_pooler, prepare_threshold=None)
    assert captured["kwargs"]["prepare_threshold"] is None

    # Passar prepare_threshold diferente de None é bloqueado
    with pytest.raises(ValueError, match="prepare_threshold"):
        criar_conexao(url_pooler, prepare_threshold=5)


@pytest.mark.parametrize("bad_url", ["", "   ", None])
def test_criar_conexao_rejeita_url_invalida_sem_vazar_segredo(bad_url: Any):
    with pytest.raises(ValueError, match="DATABASE_URL"):
        criar_conexao(bad_url)


def test_criar_conexao_erro_nao_vaza_url_em_validacao():
    secret = "postgresql://admin:SUPER_SECRET_PW@host-pooler/db"
    with pytest.raises(ValueError) as exc_info:
        criar_conexao(secret, prepare_threshold=1)
    assert "SUPER_SECRET_PW" not in str(exc_info.value)


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("2026-12-21 19:17:05", "2026-12-21"),
        ("2026-12-21T23:59:59Z", "2026-12-21"),
        ("2026-12-21", "2026-12-21"),
        ("21/12/2026", "2026-12-21"),
        ("21/12/2026 04:00:00", "2026-12-21"),
        (date(2026, 12, 21), "2026-12-21"),
        (datetime(2026, 12, 21, 19, 17, 5, tzinfo=timezone.utc), "2026-12-21"),
        ("2026-02-30", None),
        ("31/02/2026", None),
        ("", None),
        (None, None),
        (True, None),
        ("invalido", None),
    ],
)
def test_extrair_data_iso(valor: Any, esperado: str | None):
    assert extrair_data_iso(valor) == esperado


def test_extrair_data_tratada_fallback_e_erro():
    assert extrair_data_tratada("2026-12-21 19:17:05") == date(2026, 12, 21)
    assert extrair_data_tratada("", fallback="2026-12-20") == date(2026, 12, 20)
    assert extrair_data_tratada("invalido", fallback=date(2026, 12, 19)) == date(2026, 12, 19)
    with pytest.raises(ValueError, match="data válida"):
        extrair_data_tratada("", fallback="2026-02-30")


def test_converter_valor_pg_preserva_nulos_e_zeros():
    # int
    assert converter_valor_pg(None, "int") == 0
    assert converter_valor_pg(pd.NA, "int") == 0
    assert converter_valor_pg("", "int") == 0
    assert converter_valor_pg(True, "int") == 0
    assert converter_valor_pg(float("nan"), "int") == 0
    assert converter_valor_pg(float("inf"), "int") == 0
    assert converter_valor_pg("1.234,0", "int") == 1234
    assert converter_valor_pg("42", "int") == 42
    assert type(converter_valor_pg(42, "int")) is int

    # nullable_int: nunca transforma ausente em 0; preserva 0 real
    assert converter_valor_pg(None, "nullable_int") is None
    assert converter_valor_pg(pd.NA, "nullable_int") is None
    assert converter_valor_pg("", "nullable_int") is None
    assert converter_valor_pg("   ", "nullable_int") is None
    assert converter_valor_pg(True, "nullable_int") is None
    assert converter_valor_pg(float("nan"), "nullable_int") is None
    assert converter_valor_pg(float("inf"), "nullable_int") is None
    zero_ni = converter_valor_pg(0, "nullable_int")
    assert zero_ni == 0 and type(zero_ni) is int
    assert converter_valor_pg("0", "nullable_int") == 0
    assert converter_valor_pg("950", "nullable_int") == 950

    # float
    assert converter_valor_pg(None, "float") == 0.0
    assert converter_valor_pg("", "float") == 0.0
    assert converter_valor_pg(float("nan"), "float") == 0.0
    assert converter_valor_pg(float("inf"), "float") == 0.0
    assert converter_valor_pg("1,9896", "float") == pytest.approx(1.9896)
    assert converter_valor_pg("1.234,56", "float") == pytest.approx(1234.56)
    assert type(converter_valor_pg(3, "float")) is float

    # nullable_float: preserva None vs 0.0
    assert converter_valor_pg(None, "nullable_float") is None
    assert converter_valor_pg(pd.NA, "nullable_float") is None
    assert converter_valor_pg("", "nullable_float") is None
    assert converter_valor_pg(float("nan"), "nullable_float") is None
    assert converter_valor_pg(float("-inf"), "nullable_float") is None
    zero_nf = converter_valor_pg(0.0, "nullable_float")
    assert zero_nf == 0.0 and type(zero_nf) is float
    assert converter_valor_pg("85,5", "nullable_float") == pytest.approx(85.5)

    # str e date
    assert converter_valor_pg(None, "str") == ""
    assert converter_valor_pg(pd.NA, "str") == ""
    assert converter_valor_pg("Titan", "str") == "Titan"
    assert converter_valor_pg("2026-12-21", "date") == date(2026, 12, 21)

    with pytest.raises(ValueError, match="não suportado"):
        converter_valor_pg(1, "desconhecido")


def test_mapeamento_colunas_1a1_e_migration_sql_completa():
    pares = [
        (DADOS_COLUMNS, DADOS_TO_SQL),
        (SNAPSHOTS_ENRIQUECIDOS_COLUMNS, SNAPSHOTS_TO_SQL),
        (CLA_META_RAW_COLUMNS, CLA_META_TO_SQL),
        (DIM_MEMBROS_COLUMNS, DIM_MEMBROS_TO_SQL),
        (FATO_SEMANAL_COLUMNS, FATO_SEMANAL_TO_SQL),
        (FATO_EVENTOS_COLUMNS, FATO_EVENTOS_TO_SQL),
        (RESUMO_CLA_COLUMNS, RESUMO_CLA_TO_SQL),
    ]
    for cols, mapa in pares:
        assert list(mapa.keys()) == cols
        assert len(set(mapa.values())) == len(cols)
        for sql_col in mapa.values():
            assert _SNAKE_CASE_ASCII_RE.match(sql_col), f"Coluna inválida: {sql_col}"

    sql_path = DEFAULT_MIGRATIONS_DIR / "001_initial_schema.sql"
    assert sql_path.is_file()
    sql_text = sql_path.read_text(encoding="utf-8")

    # Garante presença dos objetos Medallion, constraints e índices obrigatórios
    for trecho in (
        "CREATE SCHEMA IF NOT EXISTS bronze",
        "CREATE SCHEMA IF NOT EXISTS silver",
        "CREATE SCHEMA IF NOT EXISTS gold",
        "public.schema_migrations",
        "bronze.raw_member_daily",
        "bronze.raw_member_snapshot",
        "bronze.raw_clan_meta",
        "bronze.etl_runs",
        "silver.member_daily_unified",
        "has_snapshot",
        "guerra_avaliavel",
        "gold.dim_membros",
        "gold.fato_semanal",
        "gold.fato_eventos",
        "gold.resumo_cla",
        "CHECK (status IN ('ATIVO', 'INATIVO'))",
        "CHECK (health_score_atual BETWEEN 0 AND 100)",
        "CHECK (tipo_evento IN ('GUERRA', 'LIGA', 'CAPITAL', 'DOACAO_TEMPORADA', 'JOGOS_CLA'))",
        "CHECK (origem_id IN ('OFICIAL', 'BACKFILL'))",
        "idx_fato_semanal_tag_inicio",
        "idx_fato_semanal_inicio",
        "idx_fato_eventos_tag_inicio",
        "idx_dim_membros_ativos_health",
        "WHERE status = 'ATIVO'",
    ):
        assert trecho in sql_text, f"Trecho ausente em 001_initial_schema.sql: {trecho}"

    # Verifica que data_coleta, guerra_end_time e capital_start_time são TEXT (não TIMESTAMPTZ)
    assert "data_coleta TEXT NOT NULL" in sql_text
    assert "guerra_end_time TEXT NOT NULL DEFAULT ''" in sql_text
    assert "capital_start_time TEXT NOT NULL DEFAULT ''" in sql_text
    assert "estrelas_guerra_total INTEGER," in sql_text
    assert "contribuicao_capital_total INTEGER," in sql_text
    assert "pontos_jogos_cla INTEGER," in sql_text


def test_migration_002_meta_doacoes_dinamica():
    sql_path = DEFAULT_MIGRATIONS_DIR / "002_dynamic_donation_goal.sql"
    assert sql_path.is_file()
    sql_text = sql_path.read_text(encoding="utf-8")
    assert "ALTER TABLE gold.fato_semanal" in sql_text
    assert "meta_doacoes_semana" in sql_text
    assert "limiar_ativo_doacao_semana" in sql_text
    assert FATO_SEMANAL_TO_SQL["META_DOACOES_SEMANA"] == "meta_doacoes_semana"
    assert FATO_SEMANAL_TO_SQL["LIMIAR_ATIVO_DOACAO_SEMANA"] == "limiar_ativo_doacao_semana"


def test_aplicar_migrations_ordem_idempotencia_e_rollback(tmp_path: Path):
    (tmp_path / "002_second.sql").write_text("CREATE TABLE t2 (id INT);", encoding="utf-8")
    (tmp_path / "001_first.sql").write_text("CREATE TABLE t1 (id INT);", encoding="utf-8")
    (tmp_path / "003_empty.sql").write_text("   \n  ", encoding="utf-8")
    (tmp_path / "ignored.txt").write_text("not sql", encoding="utf-8")

    conn = _FakeConn(applied_migrations={"001_first.sql"})
    aplicadas = aplicar_migrations(conn, migrations_dir=tmp_path)
    assert aplicadas == ["002_second.sql", "003_empty.sql"]
    assert conn.applied_migrations == {"001_first.sql", "002_second.sql", "003_empty.sql"}
    # 1 transação para bootstrap + 1 por migration aplicada
    assert conn.tx_starts == 3
    assert conn.tx_commits == 3
    assert conn.tx_rollbacks == 0

    # Segunda execução é no-op
    assert aplicar_migrations(conn, migrations_dir=tmp_path) == []

    # Rollback em falha de SQL
    (tmp_path / "004_fail.sql").write_text("FAIL_HERE;", encoding="utf-8")
    conn_fail = _FakeConn(applied_migrations={"001_first.sql", "002_second.sql", "003_empty.sql"}, fail_on="FAIL_HERE")
    with pytest.raises(RuntimeError, match="FAIL_HERE"):
        aplicar_migrations(conn_fail, migrations_dir=tmp_path)
    assert "004_fail.sql" not in conn_fail.applied_migrations
    assert conn_fail.tx_rollbacks == 1

    # Diretório inexistente
    with pytest.raises(FileNotFoundError):
        aplicar_migrations(conn, migrations_dir=tmp_path / "nao_existe")


def test_carregar_datasets_no_postgres_transacao_unica_nulos_e_idempotencia(
    sample_clan_payload: dict[str, Any],
    sample_current_war_payload: dict[str, Any],
    sample_league_group_payload: dict[str, Any],
    sample_cwl_wars_payload: list[dict[str, Any]],
    sample_capital_payload: dict[str, Any],
    sample_players_payload: dict[str, dict[str, Any] | None],
):
    ds = _make_datasets(
        sample_clan_payload,
        sample_current_war_payload,
        sample_league_group_payload,
        sample_cwl_wars_payload,
        sample_capital_payload,
        sample_players_payload,
    )
    conn = _FakeConn()
    res = carregar_datasets_no_postgres(ds, clan_tag="2c8ur0g0l", conn=conn)

    assert res == {
        ABA_DADOS: True,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }
    assert conn.tx_starts == 1
    assert conn.tx_commits == 1
    assert len(conn.executemany_calls) == 3

    for sql, _ in conn.executemany_calls:
        assert "ON CONFLICT" in sql and "DO NOTHING" in sql

    # Verifica preservação de None (#BBB222) vs 0 (#CCC333) em raw_member_snapshot
    snap_sql, snap_rows = conn.executemany_calls[1]
    assert "bronze.raw_member_snapshot" in snap_sql
    by_tag = {row[3]: row for row in snap_rows}  # clan_tag, data_coleta, data_tratada, tag
    assert by_tag["#AAA111"][0] == "#2C8UR0G0L"
    assert by_tag["#AAA111"][2] == date(2026, 12, 21)
    assert by_tag["#AAA111"][-3:] == (950, 420000, 84500)
    assert by_tag["#BBB222"][-3:] == (None, None, None)
    assert by_tag["#CCC333"][-3:] == (120, 15000, 0)
    assert type(by_tag["#CCC333"][-1]) is int

    # Simula reexecução idempotente (rowcount = 0 em todas)
    conn_dup = _FakeConn(
        rowcount_overrides={
            "raw_member_daily": 0,
            "raw_member_snapshot": 0,
            "raw_clan_meta": 0,
        }
    )
    res_dup = carregar_datasets_no_postgres(ds, clan_tag="#2C8UR0G0L", conn=conn_dup)
    assert res_dup == {
        ABA_DADOS: False,
        ABA_SNAPSHOTS_ENRIQUECIDOS: False,
        ABA_CLA_META_RAW: False,
    }


def test_carregar_datasets_multi_dia_e_validacoes_fail_fast(
    sample_clan_payload: dict[str, Any],
    sample_current_war_payload: dict[str, Any],
    sample_league_group_payload: dict[str, Any],
    sample_cwl_wars_payload: list[dict[str, Any]],
    sample_capital_payload: dict[str, Any],
    sample_players_payload: dict[str, dict[str, Any] | None],
):
    ds1 = _make_datasets(
        sample_clan_payload,
        sample_current_war_payload,
        sample_league_group_payload,
        sample_cwl_wars_payload,
        sample_capital_payload,
        sample_players_payload,
        dt_utc=datetime(2026, 12, 20, 22, 0, 0, tzinfo=timezone.utc),
    )
    ds2 = _make_datasets(
        sample_clan_payload,
        sample_current_war_payload,
        sample_league_group_payload,
        sample_cwl_wars_payload,
        sample_capital_payload,
        sample_players_payload,
        dt_utc=datetime(2026, 12, 21, 22, 0, 0, tzinfo=timezone.utc),
    )
    multi = PipelineDatasets(
        dados=pd.concat([ds1.dados, ds2.dados], ignore_index=True),
        snapshots_enriquecidos=pd.concat(
            [ds1.snapshots_enriquecidos, ds2.snapshots_enriquecidos], ignore_index=True
        ),
        cla_meta=pd.concat([ds1.cla_meta, ds2.cla_meta], ignore_index=True),
        data_coleta=ds2.data_coleta,
        data_tratada=ds2.data_tratada,
    )
    conn = _FakeConn()
    carregar_datasets_no_postgres(multi, clan_tag="#2C8UR0G0L", conn=conn)
    dados_rows = conn.executemany_calls[0][1]
    assert {r[1] for r in dados_rows} == {date(2026, 12, 20), date(2026, 12, 21)}

    # Coluna divergente bloqueia antes de abrir transação
    bad_ds = PipelineDatasets(
        dados=ds1.dados.drop(columns=["NOME"]),
        snapshots_enriquecidos=ds1.snapshots_enriquecidos,
        cla_meta=ds1.cla_meta,
        data_coleta=ds1.data_coleta,
        data_tratada=ds1.data_tratada,
    )
    conn_bad = _FakeConn()
    with pytest.raises(SchemaValidationError, match="raw_member_daily"):
        carregar_datasets_no_postgres(bad_ds, clan_tag="#2C8UR0G0L", conn=conn_bad)
    assert conn_bad.tx_starts == 0

    # CLAN_TAG inconsistente em cla_meta bloqueia antes de abrir transação
    bad_meta = ds1.cla_meta.copy()
    bad_meta["CLAN_TAG"] = "#OUTRO99"
    bad_meta_ds = PipelineDatasets(
        dados=ds1.dados,
        snapshots_enriquecidos=ds1.snapshots_enriquecidos,
        cla_meta=bad_meta,
        data_coleta=ds1.data_coleta,
        data_tratada=ds1.data_tratada,
    )
    with pytest.raises(ValueError, match="CLAN_TAG divergente"):
        carregar_datasets_no_postgres(bad_meta_ds, clan_tag="#2C8UR0G0L", conn=conn_bad)
    assert conn_bad.tx_starts == 0


def test_ler_tabelas_brutas_vazio_e_roundtrip_em_memoria():
    conn_empty = _FakeConn()
    df_d, df_s, df_m = ler_tabelas_brutas(conn_empty, clan_tag="#2C8UR0G0L")
    assert df_d.empty and df_d.columns.tolist() == DADOS_COLUMNS
    assert df_s.empty and df_s.columns.tolist() == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    assert df_m.empty and df_m.columns.tolist() == CLA_META_RAW_COLUMNS
    assert str(df_s["PONTOS_JOGOS_CLA"].dtype) == "Int64"
    analytical_empty = modelar_dados_analiticos(df_d, df_s, df_m)
    assert analytical_empty.dim_membros.empty

    row_dados = (
        "Alpha", "#AAA111", "LÍDER", 210, 4200, 1500, 500, 3.0,
        2, 5, 185, 0, 0, 0, 6, 14500, "2026-12-21 19:17:05",
    )
    row_snap_null = (
        "2026-12-21 19:17:05", date(2026, 12, 21), "#AAA111", 16, "Titan", 1,
        "inWar", "20261222T180000.000Z", 1, 2, "", 0, "", "", 6, "in",
        None, None, 0,
    )
    row_meta = (
        "2026-12-21 19:17:05", date(2026, 12, 21), "#2C8UR0G0L", "Clã Teste",
        15, 32100, 1850, 4, "Crystal League III", 1,
    )
    conn = _FakeConn(
        select_results={
            "raw_member_daily": [row_dados],
            "raw_member_snapshot": [row_snap_null],
            "raw_clan_meta": [row_meta],
        }
    )
    df_d2, df_s2, df_m2 = ler_tabelas_brutas(conn, clan_tag="#2C8UR0G0L")
    assert df_s2.iloc[0]["DATA_TRATADA"] == "2026-12-21"
    assert pd.isna(df_s2.iloc[0]["ESTRELAS_GUERRA_TOTAL"])
    assert pd.isna(df_s2.iloc[0]["CONTRIBUICAO_CAPITAL_TOTAL"])
    assert df_s2.iloc[0]["PONTOS_JOGOS_CLA"] == 0
    assert df_m2.iloc[0]["DATA_TRATADA"] == "2026-12-21"

    an = modelar_dados_analiticos(df_d2, df_s2, df_m2)
    assert len(an.dim_membros) == 1
    assert len(an.resumo_cla) == 1


def test_materializar_modelo_analitico_ordem_fk_e_atomicidade(
    sample_clan_payload: dict[str, Any],
    sample_current_war_payload: dict[str, Any],
    sample_league_group_payload: dict[str, Any],
    sample_cwl_wars_payload: list[dict[str, Any]],
    sample_capital_payload: dict[str, Any],
    sample_players_payload: dict[str, dict[str, Any] | None],
):
    ds = _make_datasets(
        sample_clan_payload,
        sample_current_war_payload,
        sample_league_group_payload,
        sample_cwl_wars_payload,
        sample_capital_payload,
        sample_players_payload,
    )
    analytical = modelar_dados_analiticos(ds.dados, ds.snapshots_enriquecidos, ds.cla_meta)

    conn = _FakeConn()
    counts = materializar_modelo_analitico_postgres(conn, analytical, clan_tag="2c8ur0g0l")

    assert counts == {
        ABA_DIM_MEMBROS: len(analytical.dim_membros),
        ABA_FATO_SEMANAL: len(analytical.fato_semanal),
        ABA_FATO_EVENTOS: len(analytical.fato_eventos),
        ABA_RESUMO_CLA: len(analytical.resumo_cla),
    }
    assert conn.tx_starts == 1
    assert conn.tx_commits == 1

    # Confirma ordem DELETE (filhos -> pai) e INSERT (pai -> filhos)
    deletes = [sql for sql, params in conn.executed if sql.startswith("DELETE FROM")]
    assert deletes == [
        "DELETE FROM gold.fato_eventos WHERE clan_tag = %s",
        "DELETE FROM gold.fato_semanal WHERE clan_tag = %s",
        "DELETE FROM gold.dim_membros WHERE clan_tag = %s",
        "DELETE FROM gold.resumo_cla WHERE clan_tag = %s",
    ]
    assert all(params == ("#2C8UR0G0L",) for sql, params in conn.executed if sql.startswith("DELETE FROM"))

    inserts = [sql for sql, _ in conn.executemany_calls]
    assert "gold.dim_membros" in inserts[0]
    assert "gold.fato_semanal" in inserts[1]
    assert "gold.fato_eventos" in inserts[2]
    assert "gold.resumo_cla" in inserts[3]

    # Datasets vazios ainda limpam as 4 tabelas do clã sem executar INSERT vazio
    empty_an = modelar_dados_analiticos(
        pd.DataFrame(columns=DADOS_COLUMNS),
        pd.DataFrame(columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS),
        pd.DataFrame(columns=CLA_META_RAW_COLUMNS),
    )
    conn_empty = _FakeConn()
    assert materializar_modelo_analitico_postgres(conn_empty, empty_an, clan_tag="#2C8UR0G0L") == {
        ABA_DIM_MEMBROS: 0,
        ABA_FATO_SEMANAL: 0,
        ABA_FATO_EVENTOS: 0,
        ABA_RESUMO_CLA: 0,
    }
    assert len(conn_empty.executed) == 4
    assert conn_empty.executemany_calls == []


def test_etl_runs_helpers_e_validacoes():
    conn = _FakeConn()
    run_id = iniciar_etl_run(conn, clan_tag="2c8ur0g0l", mode="daily", data_tratada="2026-12-21")
    assert run_id == 1
    assert conn.executed[-1][1] == ("#2C8UR0G0L", date(2026, 12, 21), "daily")

    finalizar_etl_run(
        conn,
        run_id,
        status="success",
        rows_bronze=7,
        rows_gold=15,
        error_message=None,
    )
    assert conn.executed[-1][1] == ("SUCCESS", 7, 15, None, None, 1)

    run_id2 = registrar_etl_run(
        conn,
        clan_tag="#2C8UR0G0L",
        mode="only_model",
        status="FAILED",
        data_tratada="2026-12-21",
        error_message="boom",
    )
    assert run_id2 == 2
    assert conn.executed[-1][1][3] == "FAILED"
    assert conn.executed[-1][1][-1] == "boom"

    with pytest.raises(ValueError, match="Status de execução ETL inválido"):
        finalizar_etl_run(conn, run_id, status="PENDING")
    with pytest.raises(ValueError, match="mode"):
        iniciar_etl_run(conn, clan_tag="#2C8UR0G0L", mode="   ")


# ============================================================================
# TESTES DE INTEGRAÇÃO OPCIONAIS CONTRA POSTGRESQL REAL (TEST_DATABASE_URL)
# ============================================================================


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL não configurada")
def test_integracao_postgres_medallion_completo(
    sample_clan_payload: dict[str, Any],
    sample_current_war_payload: dict[str, Any],
    sample_league_group_payload: dict[str, Any],
    sample_cwl_wars_payload: list[dict[str, Any]],
    sample_capital_payload: dict[str, Any],
    sample_players_payload: dict[str, dict[str, Any] | None],
):
    clan_a = "#2C8UR0G0L"
    clan_b = "#999TEST88"

    with criar_conexao(TEST_DATABASE_URL) as conn:
        # 1. Migrations idempotentes
        primeira = aplicar_migrations(conn)
        segunda = aplicar_migrations(conn)
        assert "001_initial_schema.sql" in primeira or segunda == []
        assert segunda == []

        # Limpeza prévia apenas dos clãs de teste
        with conn.transaction():
            with conn.cursor() as cur:
                for tbl in (
                    "gold.fato_eventos",
                    "gold.fato_semanal",
                    "gold.dim_membros",
                    "gold.resumo_cla",
                    "bronze.raw_member_daily",
                    "bronze.raw_member_snapshot",
                    "bronze.raw_clan_meta",
                    "bronze.etl_runs",
                ):
                    cur.execute(f"DELETE FROM {tbl} WHERE clan_tag IN (%s, %s)", (clan_a, clan_b))

        # 2. Carga dia 20 (preparation), dia 21 (inWar com #BBB222=NULL e #CCC333=0), dia 22 (sem snapshot)
        ds_d20 = _make_datasets(
            sample_clan_payload,
            sample_current_war_payload,
            sample_league_group_payload,
            sample_cwl_wars_payload,
            sample_capital_payload,
            sample_players_payload,
            dt_utc=datetime(2026, 12, 20, 22, 0, 0, tzinfo=timezone.utc),
            clan_tag=clan_a,
            war_override={
                "state": "preparation",
                "endTime": "20261222T180000.000Z",
                "attacksPerMember": 2,
                "clan": {"tag": clan_a, "members": [{"tag": "#AAA111", "attacks": []}]},
            },
        )
        ds_d21 = _make_datasets(
            sample_clan_payload,
            sample_current_war_payload,
            sample_league_group_payload,
            sample_cwl_wars_payload,
            sample_capital_payload,
            sample_players_payload,
            dt_utc=datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc),
            clan_tag=clan_a,
        )
        ds_d22_no_snap = PipelineDatasets(
            dados=_make_datasets(
                sample_clan_payload,
                sample_current_war_payload,
                sample_league_group_payload,
                sample_cwl_wars_payload,
                sample_capital_payload,
                sample_players_payload,
                dt_utc=datetime(2026, 12, 22, 22, 0, 0, tzinfo=timezone.utc),
                clan_tag=clan_a,
            ).dados,
            snapshots_enriquecidos=pd.DataFrame(columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS),
            cla_meta=pd.DataFrame(columns=CLA_META_RAW_COLUMNS),
            data_coleta="2026-12-22 19:00:00",
            data_tratada="2026-12-22",
        )
        ds_clan_b = _make_datasets(
            sample_clan_payload,
            sample_current_war_payload,
            sample_league_group_payload,
            sample_cwl_wars_payload,
            sample_capital_payload,
            sample_players_payload,
            dt_utc=datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc),
            clan_tag=clan_b,
        )

        # Inserção e idempotência
        assert carregar_datasets_no_postgres(ds_d20, clan_tag=clan_a, conn=conn) == {
            ABA_DADOS: True,
            ABA_SNAPSHOTS_ENRIQUECIDOS: True,
            ABA_CLA_META_RAW: True,
        }
        assert carregar_datasets_no_postgres(ds_d20, clan_tag=clan_a, conn=conn) == {
            ABA_DADOS: False,
            ABA_SNAPSHOTS_ENRIQUECIDOS: False,
            ABA_CLA_META_RAW: False,
        }
        assert carregar_datasets_no_postgres(ds_d21, clan_tag=clan_a, conn=conn) == {
            ABA_DADOS: True,
            ABA_SNAPSHOTS_ENRIQUECIDOS: True,
            ABA_CLA_META_RAW: True,
        }
        assert carregar_datasets_no_postgres(ds_d22_no_snap, clan_tag=clan_a, conn=conn) == {
            ABA_DADOS: True,
            ABA_SNAPSHOTS_ENRIQUECIDOS: False,
            ABA_CLA_META_RAW: False,
        }
        assert carregar_datasets_no_postgres(ds_clan_b, clan_tag=clan_b, conn=conn) == {
            ABA_DADOS: True,
            ABA_SNAPSHOTS_ENRIQUECIDOS: True,
            ABA_CLA_META_RAW: True,
        }

        # 3. Confirma NULL real vs 0 real no Postgres
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT tag, estrelas_guerra_total, contribuicao_capital_total, pontos_jogos_cla
                FROM bronze.raw_member_snapshot
                WHERE clan_tag = %s AND data_tratada = %s
                ORDER BY tag
                """,
                (clan_a, date(2026, 12, 21)),
            )
            snaps_pg = {r[0]: r[1:] for r in cur.fetchall()}
        assert snaps_pg["#AAA111"] == (950, 420000, 84500)
        assert snaps_pg["#BBB222"] == (None, None, None)
        assert snaps_pg["#CCC333"] == (120, 15000, 0)

        # 4. View silver.member_daily_unified (has_snapshot e guerra_avaliavel)
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT data_tratada, tag, has_snapshot, guerra_avaliavel
                FROM silver.member_daily_unified
                WHERE clan_tag = %s
                ORDER BY data_tratada, tag
                """,
                (clan_a,),
            )
            silver_map = {(r[0].isoformat(), r[1]): (r[2], r[3]) for r in cur.fetchall()}
        assert silver_map[("2026-12-20", "#AAA111")] == (True, False)  # preparation
        assert silver_map[("2026-12-21", "#AAA111")] == (True, True)   # inWar com endTime
        assert silver_map[("2026-12-22", "#AAA111")] == (False, True)  # backfill com ataques > 0
        assert silver_map[("2026-12-22", "#CCC333")] == (False, False) # backfill sem ataques

        # 5. Round-trip ler_tabelas_brutas -> modelar_dados_analiticos == memória
        df_d_mem = pd.concat([ds_d20.dados, ds_d21.dados, ds_d22_no_snap.dados], ignore_index=True)
        df_s_mem = pd.concat([ds_d20.snapshots_enriquecidos, ds_d21.snapshots_enriquecidos], ignore_index=True)
        df_m_mem = pd.concat([ds_d20.cla_meta, ds_d21.cla_meta], ignore_index=True)

        an_mem = modelar_dados_analiticos(df_d_mem, df_s_mem, df_m_mem)
        df_d_pg, df_s_pg, df_m_pg = ler_tabelas_brutas(conn, clan_tag=clan_a)
        an_pg = modelar_dados_analiticos(df_d_pg, df_s_pg, df_m_pg)

        assert df_d_pg.columns.tolist() == DADOS_COLUMNS
        assert df_s_pg.columns.tolist() == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
        assert df_m_pg.columns.tolist() == CLA_META_RAW_COLUMNS
        assert an_pg.dedup_totals == an_mem.dedup_totals
        assert an_pg.donation_seasons == an_mem.donation_seasons
        assert an_pg.clan_meta_latest == an_mem.clan_meta_latest
        _assert_dataframes_equivalent(an_pg.dim_membros, an_mem.dim_membros, "dim_membros")
        _assert_dataframes_equivalent(an_pg.fato_semanal, an_mem.fato_semanal, "fato_semanal")
        _assert_dataframes_equivalent(an_pg.fato_eventos, an_mem.fato_eventos, "fato_eventos")
        _assert_dataframes_equivalent(an_pg.resumo_cla, an_mem.resumo_cla, "resumo_cla")

        # 6. Materialização gold isolada por clan_tag
        an_b = modelar_dados_analiticos(
            ds_clan_b.dados,
            ds_clan_b.snapshots_enriquecidos,
            ds_clan_b.cla_meta,
        )
        counts_a = materializar_modelo_analitico_postgres(conn, an_pg, clan_tag=clan_a)
        counts_b = materializar_modelo_analitico_postgres(conn, an_b, clan_tag=clan_b)
        assert counts_a[ABA_DIM_MEMBROS] == 3
        assert counts_b[ABA_DIM_MEMBROS] == 3
        # Re-materializar clan_a não afeta clan_b
        materializar_modelo_analitico_postgres(conn, an_pg, clan_tag=clan_a)
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM gold.dim_membros WHERE clan_tag = %s", (clan_b,))
            assert cur.fetchone()[0] == 3

        # 7. Verifica CHECK constraints, FK constraints e índices estratégicos
        with pytest.raises(pg_loader.psycopg.errors.CheckViolation):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO gold.dim_membros (
                            clan_tag, tag, status, data_entrada, data_ultima_presenca, health_score_atual
                        ) VALUES (%s, '#BAD1', 'INVALIDO', '2026-12-21', '2026-12-21', 50)
                        """,
                        (clan_a,),
                    )

        with pytest.raises(pg_loader.psycopg.errors.CheckViolation):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO gold.dim_membros (
                            clan_tag, tag, status, data_entrada, data_ultima_presenca, health_score_atual
                        ) VALUES (%s, '#BAD2', 'ATIVO', '2026-12-21', '2026-12-21', 120)
                        """,
                        (clan_a,),
                    )

        with pytest.raises(pg_loader.psycopg.errors.ForeignKeyViolation):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO gold.fato_semanal (
                            clan_tag, semana_iso, inicio_semana, fim_semana, tag
                        ) VALUES (%s, '2026-W52', '2026-12-21', '2026-12-27', '#NO_PARENT')
                        """,
                        (clan_a,),
                    )

        with pytest.raises(pg_loader.psycopg.errors.CheckViolation):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO gold.fato_eventos (
                            clan_tag, tipo_evento, evento_id, data_inicio, data_fim,
                            semana_iso, tag, origem_id
                        ) VALUES (%s, 'TIPO_ERRADO', 'E1', '2026-12-21', '2026-12-21', '2026-W52', '#AAA111', 'OFICIAL')
                        """,
                        (clan_a,),
                    )

        with pytest.raises(pg_loader.psycopg.errors.CheckViolation):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO gold.fato_eventos (
                            clan_tag, tipo_evento, evento_id, data_inicio, data_fim,
                            semana_iso, tag, origem_id
                        ) VALUES (%s, 'GUERRA', 'E2', '2026-12-21', '2026-12-21', '2026-W52', '#AAA111', 'MANUAL')
                        """,
                        (clan_a,),
                    )

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT indexname FROM pg_indexes
                WHERE schemaname = 'gold'
                """
            )
            indexes = {r[0] for r in cur.fetchall()}
        assert {
            "idx_fato_semanal_tag_inicio",
            "idx_fato_semanal_inicio",
            "idx_fato_eventos_tag_inicio",
            "idx_dim_membros_ativos_health",
        }.issubset(indexes)

        # 8. Ciclo de vida bronze.etl_runs
        rid = iniciar_etl_run(conn, clan_tag=clan_a, mode="daily", data_tratada="2026-12-21")
        finalizar_etl_run(
            conn,
            rid,
            status="SUCCESS",
            rows_bronze=7,
            rows_gold=sum(counts_a.values()),
        )
        rid2 = registrar_etl_run(
            conn,
            clan_tag=clan_a,
            mode="only_model",
            status="FAILED",
            data_tratada="2026-12-21",
            error_message="simulated",
        )
        with conn.cursor() as cur:
            cur.execute(
                "SELECT run_id, status, rows_bronze, rows_gold, finished_at, error_message "
                "FROM bronze.etl_runs WHERE run_id IN (%s, %s) ORDER BY run_id",
                (rid, rid2),
            )
            runs = cur.fetchall()
        assert len(runs) == 2
        assert runs[0][1] == "SUCCESS" and runs[0][2] == 7 and runs[0][4] is not None
        assert runs[1][1] == "FAILED" and runs[1][5] == "simulated"
