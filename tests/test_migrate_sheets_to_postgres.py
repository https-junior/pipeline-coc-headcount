"""Testes unitários da migração histórica Sheets -> PostgreSQL (Neon), Shadow Diff e workflow."""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from scripts import migrate_sheets_to_postgres as mig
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
from src.dashboard_export import exportar_dashboard_json
from src.postgres_loader import (
    CLA_META_TO_SQL,
    DADOS_TO_SQL,
    DIM_MEMBROS_TO_SQL,
    FATO_EVENTOS_TO_SQL,
    FATO_SEMANAL_TO_SQL,
    RESUMO_CLA_TO_SQL,
    SNAPSHOTS_TO_SQL,
    _preparar_linhas_snapshots,
)
from tests.conftest import FakeGspreadClient, FakeSpreadsheet, FakeWorksheet

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = REPO_ROOT / ".github" / "workflows" / "migrar-sheets-para-postgres.yml"


class _FakeTx:
    def __init__(self, conn: "_InMemoryPostgresConn") -> None:
        self.conn = conn

    def __enter__(self) -> "_FakeTx":
        self.conn.tx_starts += 1
        self._snapshot = self.conn._snapshot_state()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if exc_type is not None:
            self.conn._restore_state(self._snapshot)
            self.conn.tx_rollbacks += 1
        else:
            self.conn.tx_commits += 1
        return False


class _FakeCursor:
    def __init__(self, conn: "_InMemoryPostgresConn") -> None:
        self.conn = conn
        self._rows: list[tuple[Any, ...]] = []
        self.rowcount = 0

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        norm = " ".join(sql.split())
        self.conn.executed.append((norm, params))
        self._rows = []
        self.rowcount = 0

        if self.conn.fail_on and self.conn.fail_on in norm:
            raise RuntimeError(self.conn.fail_message or f"Falha simulada em: {norm}")

        if "SELECT version FROM public.schema_migrations" in norm:
            self._rows = [(v,) for v in sorted(self.conn.applied_migrations)]
            return
        if norm.startswith("INSERT INTO public.schema_migrations"):
            if params:
                self.conn.applied_migrations.add(str(params[0]))
            self.rowcount = 1
            return
        if norm.startswith("INSERT INTO bronze.etl_runs") and "RETURNING run_id" in norm:
            self.conn.next_run_id += 1
            rid = self.conn.next_run_id
            clan_tag, data_tratada, mode = params
            self.conn.etl_runs[rid] = {
                "run_id": rid,
                "clan_tag": clan_tag,
                "data_tratada": data_tratada,
                "mode": mode,
                "status": "RUNNING",
                "rows_bronze": 0,
                "rows_gold": 0,
                "error_message": None,
            }
            self._rows = [(rid,)]
            self.rowcount = 1
            return
        if norm.startswith("UPDATE bronze.etl_runs"):
            status, rows_bronze, rows_gold, error_message, data_tratada, run_id = params
            run = self.conn.etl_runs[int(run_id)]
            run["status"] = status
            run["rows_bronze"] = int(rows_bronze)
            run["rows_gold"] = int(rows_gold)
            run["error_message"] = error_message
            if data_tratada is not None:
                run["data_tratada"] = data_tratada
            self.rowcount = 1
            return
        if norm.startswith("SELECT ") and "FROM bronze.raw_member_daily" in norm:
            clan_tag = params[0]
            items = [r for k, r in self.conn.raw_member_daily.items() if k[0] == clan_tag]
            items.sort(key=lambda r: (r["data_tratada"], r["data_coleta"], r["tag"]))
            self._rows = [
                tuple(
                    (r["data_coleta"] if r["data_coleta"] else r["data_tratada"].isoformat())
                    if col == "DATA_COLETA"
                    else r[DADOS_TO_SQL[col]]
                    for col in DADOS_COLUMNS
                )
                for r in items
            ]
            return
        if norm.startswith("SELECT ") and "FROM bronze.raw_member_snapshot" in norm:
            clan_tag = params[0]
            items = [r for k, r in self.conn.raw_member_snapshot.items() if k[0] == clan_tag]
            items.sort(key=lambda r: (r["data_tratada"], r["data_coleta"], r["tag"]))
            self._rows = [
                tuple(r[SNAPSHOTS_TO_SQL[col]] for col in SNAPSHOTS_ENRIQUECIDOS_COLUMNS)
                for r in items
            ]
            return
        if norm.startswith("SELECT ") and "FROM bronze.raw_clan_meta" in norm:
            clan_tag = params[0]
            items = [r for k, r in self.conn.raw_clan_meta.items() if k[0] == clan_tag]
            items.sort(key=lambda r: (r["data_tratada"], r["data_coleta"]))
            self._rows = [tuple(r[CLA_META_TO_SQL[col]] for col in CLA_META_RAW_COLUMNS) for r in items]
            return
        if norm.startswith("DELETE FROM gold."):
            clan_tag = params[0]
            for tbl_name, store in (
                ("gold.fato_eventos", self.conn.gold_fato_eventos),
                ("gold.fato_semanal", self.conn.gold_fato_semanal),
                ("gold.dim_membros", self.conn.gold_dim_membros),
                ("gold.resumo_cla", self.conn.gold_resumo_cla),
            ):
                if norm.startswith(f"DELETE FROM {tbl_name}"):
                    keys_del = [k for k in store if k[0] == clan_tag]
                    for k in keys_del:
                        del store[k]
                    self.rowcount = len(keys_del)
                    return

    def executemany(self, sql: str, params_seq: Any) -> None:
        norm = " ".join(sql.split())
        rows = list(params_seq)
        self.conn.executemany_calls.append((norm, len(rows)))

        if self.conn.fail_on and self.conn.fail_on in norm:
            raise RuntimeError(self.conn.fail_message or f"Falha simulada em: {norm}")

        inserted = 0
        if norm.startswith("INSERT INTO bronze.raw_member_daily"):
            cols = ["clan_tag", "data_tratada"] + [DADOS_TO_SQL[c] for c in DADOS_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                pk = (rec["clan_tag"], rec["data_tratada"], rec["tag"])
                if pk not in self.conn.raw_member_daily:
                    self.conn.raw_member_daily[pk] = rec
                    inserted += 1
        elif norm.startswith("INSERT INTO bronze.raw_member_snapshot"):
            cols = ["clan_tag"] + [SNAPSHOTS_TO_SQL[c] for c in SNAPSHOTS_ENRIQUECIDOS_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                pk = (rec["clan_tag"], rec["data_tratada"], rec["tag"])
                if pk not in self.conn.raw_member_snapshot:
                    self.conn.raw_member_snapshot[pk] = rec
                    inserted += 1
        elif norm.startswith("INSERT INTO bronze.raw_clan_meta"):
            cols = [CLA_META_TO_SQL[c] for c in CLA_META_RAW_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                pk = (rec["clan_tag"], rec["data_tratada"])
                if pk not in self.conn.raw_clan_meta:
                    self.conn.raw_clan_meta[pk] = rec
                    inserted += 1
        elif norm.startswith("INSERT INTO gold.dim_membros"):
            cols = ["clan_tag"] + [DIM_MEMBROS_TO_SQL[c] for c in DIM_MEMBROS_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                self.conn.gold_dim_membros[(rec["clan_tag"], rec["tag"])] = rec
                inserted += 1
        elif norm.startswith("INSERT INTO gold.fato_semanal"):
            cols = ["clan_tag"] + [FATO_SEMANAL_TO_SQL[c] for c in FATO_SEMANAL_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                self.conn.gold_fato_semanal[(rec["clan_tag"], rec["semana_iso"], rec["tag"])] = rec
                inserted += 1
        elif norm.startswith("INSERT INTO gold.fato_eventos"):
            cols = ["clan_tag"] + [FATO_EVENTOS_TO_SQL[c] for c in FATO_EVENTOS_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                pk = (rec["clan_tag"], rec["tipo_evento"], rec["evento_id"], rec["tag"])
                self.conn.gold_fato_eventos[pk] = rec
                inserted += 1
        elif norm.startswith("INSERT INTO gold.resumo_cla"):
            cols = ["clan_tag"] + [RESUMO_CLA_TO_SQL[c] for c in RESUMO_CLA_COLUMNS]
            for vals in rows:
                rec = dict(zip(cols, vals))
                self.conn.gold_resumo_cla[(rec["clan_tag"], rec["data_tratada"])] = rec
                inserted += 1
        else:
            raise AssertionError(f"SQL inesperado em executemany: {norm}")

        if self.conn.tamper_after_bronze and norm.startswith("INSERT INTO bronze.raw_member_daily"):
            self.conn.tamper_after_bronze(self.conn)

        self.rowcount = inserted

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None


class _InMemoryPostgresConn:
    """Fake stateful de conexão PostgreSQL que simula PK, ON CONFLICT DO NOTHING e transações."""

    def __init__(
        self,
        *,
        fail_on: str | None = None,
        fail_message: str | None = None,
        tamper_after_bronze: Any = None,
    ) -> None:
        self.fail_on = fail_on
        self.fail_message = fail_message
        self.tamper_after_bronze = tamper_after_bronze
        self.applied_migrations: set[str] = set()
        self.raw_member_daily: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.raw_member_snapshot: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.raw_clan_meta: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.gold_dim_membros: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.gold_fato_semanal: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.gold_fato_eventos: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.gold_resumo_cla: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.etl_runs: dict[int, dict[str, Any]] = {}
        self.next_run_id = 0
        self.executed: list[tuple[str, Any]] = []
        self.executemany_calls: list[tuple[str, int]] = []
        self.tx_starts = 0
        self.tx_commits = 0
        self.tx_rollbacks = 0
        self.closed = False

    def _snapshot_state(self) -> dict[str, Any]:
        return {
            "applied_migrations": set(self.applied_migrations),
            "raw_member_daily": {k: dict(v) for k, v in self.raw_member_daily.items()},
            "raw_member_snapshot": {k: dict(v) for k, v in self.raw_member_snapshot.items()},
            "raw_clan_meta": {k: dict(v) for k, v in self.raw_clan_meta.items()},
            "gold_dim_membros": {k: dict(v) for k, v in self.gold_dim_membros.items()},
            "gold_fato_semanal": {k: dict(v) for k, v in self.gold_fato_semanal.items()},
            "gold_fato_eventos": {k: dict(v) for k, v in self.gold_fato_eventos.items()},
            "gold_resumo_cla": {k: dict(v) for k, v in self.gold_resumo_cla.items()},
        }

    def _restore_state(self, snap: dict[str, Any]) -> None:
        self.applied_migrations = snap["applied_migrations"]
        self.raw_member_daily = snap["raw_member_daily"]
        self.raw_member_snapshot = snap["raw_member_snapshot"]
        self.raw_clan_meta = snap["raw_clan_meta"]
        self.gold_dim_membros = snap["gold_dim_membros"]
        self.gold_fato_semanal = snap["gold_fato_semanal"]
        self.gold_fato_eventos = snap["gold_fato_eventos"]
        self.gold_resumo_cla = snap["gold_resumo_cla"]

    def transaction(self) -> _FakeTx:
        return _FakeTx(self)

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def close(self) -> None:
        self.closed = True


def _row_dados(
    nome: str,
    tag: str,
    data_coleta: str,
    *,
    cargo: str = "MEMBRO",
    nivel: int = 150,
    trofeus: int = 3000,
    doacoes: int = 0,
    recebidas: int = 0,
    taxa: float = 0.0,
    wa: int = 0,
    ws: int = 0,
    wd: int = 0,
    la: int = 0,
    ls: int = 0,
    ld: int = 0,
    ca: int = 0,
    cg: int = 0,
) -> list[Any]:
    return [nome, tag, cargo, nivel, trofeus, doacoes, recebidas, taxa, wa, ws, wd, la, ls, ld, ca, cg, data_coleta]


def _row_snap(
    data_coleta: str,
    data_tratada: str,
    tag: str,
    *,
    cv: Any = 15,
    liga_trofeus: str = "Master League I",
    rank_cla: Any = 1,
    guerra_estado: str = "",
    guerra_end_time: str = "",
    escalado_guerra: int = 0,
    guerra_limite: int = 0,
    liga_temporada: str = "",
    liga_dias_escalado: int = 0,
    capital_start_time: str = "",
    capital_estado: str = "",
    capital_limite: int = 0,
    escudo_guerra: str = "in",
    estrelas_total: Any = "",
    capital_total: Any = "",
    jogos_cla: Any = "",
) -> list[Any]:
    return [
        data_coleta,
        data_tratada,
        tag,
        cv,
        liga_trofeus,
        rank_cla,
        guerra_estado,
        guerra_end_time,
        escalado_guerra,
        guerra_limite,
        liga_temporada,
        liga_dias_escalado,
        capital_start_time,
        capital_estado,
        capital_limite,
        escudo_guerra,
        estrelas_total,
        capital_total,
        jogos_cla,
    ]


def _row_meta(
    data_coleta: str,
    data_tratada: str,
    clan_tag: str = "#2C8UR0G0L",
    clan_nome: str = "Clã Teste",
    clan_level: Any = 15,
    clan_points: Any = 32000,
    clan_capital_points: Any = 1800,
    war_win_streak: Any = 3,
    war_league: str = "Crystal League III",
    qtd_membros: Any = 2,
) -> list[Any]:
    return [
        data_coleta,
        data_tratada,
        clan_tag,
        clan_nome,
        clan_level,
        clan_points,
        clan_capital_points,
        war_win_streak,
        war_league,
        qtd_membros,
    ]


def _build_historical_spreadsheet() -> FakeSpreadsheet:
    """Monta planilha histórica multi-dias com backfill, duplicatas, NULLs e todos os eventos."""
    dados_rows = [
        DADOS_COLUMNS,
        # Dia 1 (backfill sem snapshot/meta) + duplicata em ordem invertida (maior DATA_COLETA vem antes)
        _row_dados("AlphaNovo", "aaa111", "2026-12-18 18:00:00", cargo="LÍDER", doacoes=100, recebidas=50, taxa=2.0, ca=2, cg=4000),
        _row_dados("AlphaAntigo", "#AAA111", "2026-12-18 09:00:00", cargo="LÍDER", doacoes=80, recebidas=40, taxa=2.0, ca=1, cg=2000),
        _row_dados("Bravo", "#BBB222", "18/12/2026 18:00:00", doacoes=50, recebidas=50, taxa=1.0),
        # Dia 2 (enriquecido, guerra em preparation + capital oficial)
        _row_dados("AlphaNovo", "#AAA111", "2026-12-19 14:17:00", cargo="LÍDER", doacoes=220, recebidas=90, taxa=2.4444, ca=6, cg=14000),
        _row_dados("Bravo", "#BBB222", "2026-12-19 14:17:00", doacoes=70, recebidas=60, taxa=1.1667, ca=3, cg=6000),
        # Dia 3 (guerra oficial inWar, empate de DATA_COLETA -> última linha vence)
        _row_dados("AlphaEmpate1", "#AAA111", "2026-12-20 14:17:00", cargo="LÍDER", doacoes=300, recebidas=100, taxa=3.0, wa=1, ws=3, wd=100, ca=6, cg=14000),
        _row_dados("AlphaFinal", "#AAA111", "2026-12-20 14:17:00", cargo="LÍDER", doacoes=350, recebidas=120, taxa=2.9167, wa=2, ws=5, wd=185, la=1, ls=3, ld=100, ca=6, cg=14000),
        _row_dados("Bravo", "#BBB222", "2026-12-20 14:17:00", doacoes=100, recebidas=80, taxa=1.25, wa=1, ws=2, wd=72),
    ]
    snaps_rows = [
        SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
        # Dia 2: Alpha tem valores reais (incluindo 0 legítimo), Bravo tem "" (NULL real)
        _row_snap(
            "2026-12-19 14:17:00",
            "19/12/2026",
            "#AAA111",
            guerra_estado="preparation",
            guerra_end_time="20261220T180000.000Z",
            escalado_guerra=1,
            guerra_limite=2,
            capital_start_time="20261218T070000.000Z",
            capital_estado="ongoing",
            capital_limite=6,
            estrelas_total=0,
            capital_total=12000,
            jogos_cla=1000,
        ),
        _row_snap(
            "2026-12-19 14:17:00",
            "2026-12-19",
            "#BBB222",
            cv=14,
            rank_cla=2,
            guerra_estado="preparation",
            guerra_end_time="20261220T180000.000Z",
            escalado_guerra=1,
            guerra_limite=2,
            capital_start_time="20261218T070000.000Z",
            capital_estado="ongoing",
            capital_limite=6,
            estrelas_total="",
            capital_total="",
            jogos_cla="",
        ),
        # Dia 3: Alpha com duplicata (versão mais nova vence) e incremento em PONTOS_JOGOS_CLA
        _row_snap(
            "2026-12-20 08:00:00",
            "2026-12-20",
            "#AAA111",
            guerra_estado="inWar",
            guerra_end_time="20261220T180000.000Z",
            escalado_guerra=1,
            guerra_limite=2,
            liga_temporada="2026-12",
            liga_dias_escalado=1,
            estrelas_total=10,
            capital_total=14000,
            jogos_cla=1100,
        ),
        _row_snap(
            "2026-12-20 14:17:00",
            "",  # fallback para DATA_COLETA
            "aaa111",
            guerra_estado="inWar",
            guerra_end_time="20261220T180000.000Z",
            escalado_guerra=1,
            guerra_limite=2,
            liga_temporada="2026-12",
            liga_dias_escalado=1,
            estrelas_total=950,
            capital_total=24000,
            jogos_cla=2500,
        ),
        _row_snap(
            "2026-12-20 14:17:00",
            "2026-12-20",
            "#BBB222",
            cv=14,
            rank_cla=2,
            guerra_estado="inWar",
            guerra_end_time="20261220T180000.000Z",
            escalado_guerra=1,
            guerra_limite=2,
            estrelas_total=0,
            capital_total="",
            jogos_cla="",
        ),
    ]
    meta_rows = [
        CLA_META_RAW_COLUMNS,
        _row_meta("2026-12-19 14:17:00", "2026-12-19", clan_points=31500),
        _row_meta("2026-12-20 09:00:00", "2026-12-20", clan_points=31800),
        _row_meta("2026-12-20 14:17:00", "2026-12-20", clan_points=32500),
    ]
    return FakeSpreadsheet(
        {
            ABA_DADOS: FakeWorksheet(ABA_DADOS, dados_rows),
            ABA_SNAPSHOTS_ENRIQUECIDOS: FakeWorksheet(ABA_SNAPSHOTS_ENRIQUECIDOS, snaps_rows),
            ABA_CLA_META_RAW: FakeWorksheet(ABA_CLA_META_RAW, meta_rows),
        }
    )


def _make_config(
    *,
    spreadsheet_id: str = "FAKE_SHEET_ID_123",
    database_url: str | None = "postgresql://user:SUPER_SECRET_DB_PASS@ep-neon-pooler/neondb?sslmode=require",
    gcp_credentials: str | None = None,
) -> mig.MigrationConfig:
    env: dict[str, str] = {
        "SPREADSHEET_ID": spreadsheet_id,
        "CLAN_TAG": "#2C8UR0G0L",
        "TIMEZONE": "America/Sao_Paulo",
    }
    if database_url is not None:
        env["DATABASE_URL"] = database_url
    if gcp_credentials is not None:
        env["GCP_CREDENTIALS"] = gcp_credentials
    return mig.load_migration_config(env, require_database_url=(database_url is not None))


def test_auditoria_deduplicacao_deterministica_e_linhas_invalidas():
    df_dados = pd.DataFrame(
        [
            # Duplicata fora de ordem temporal: maior DATA_COLETA deve vencer
            _row_dados("AlphaRecente", "aaa111", "2026-12-20 16:00:00", doacoes=300),
            _row_dados("AlphaAntigo", "#AAA111", "2026-12-20 08:00:00", doacoes=100),
            # Empate exato de DATA_COLETA: última linha deve vencer
            _row_dados("BravoPrimeiro", "#BBB222", "2026-12-20 14:00:00", doacoes=10),
            _row_dados("BravoUltimo", "#BBB222", "2026-12-20 14:00:00", doacoes=99),
            # Linhas inválidas
            _row_dados("SemData", "#CCC333", ""),
            _row_dados("SemTag", "", "2026-12-20 14:00:00"),
            # Data em formato brasileiro
            _row_dados("Charlie", "#DDD444", "19/12/2026 12:00:00", doacoes=50),
        ],
        columns=DADOS_COLUMNS,
    )
    df_snaps = pd.DataFrame(
        [
            _row_snap("2026-12-20 08:00:00", "2026-12-20", "#AAA111", estrelas_total=100),
            _row_snap("2026-12-20 16:00:00", "", "aaa111", estrelas_total=200, capital_total="", jogos_cla=0),
            _row_snap("2026-12-20 16:00:00", "2026-12-20", "", estrelas_total=5),  # inválida
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )
    df_meta = pd.DataFrame(
        [
            _row_meta("2026-12-20 16:00:00", "20/12/2026", clan_points=40000),
            _row_meta("2026-12-20 09:00:00", "2026-12-20", clan_points=35000),
            _row_meta("", "", clan_points=1),  # inválida
        ],
        columns=CLA_META_RAW_COLUMNS,
    )

    audit = mig.auditar_e_preparar_historico(df_dados, df_snaps, df_meta, clan_tag="2c8ur0g0l")

    # DADOS
    assert audit.dados_stats.raw_rows == 7
    assert audit.dados_stats.valid_rows == 5
    assert audit.dados_stats.invalid_rows_skipped == 2
    assert audit.dados_stats.duplicates_found == 2
    assert audit.dados_stats.duplicates_resolved == 2
    assert audit.dados_stats.unique_rows == 3
    assert audit.dados_stats.min_date == "2026-12-19"
    assert audit.dados_stats.max_date == "2026-12-20"
    assert audit.dados_stats.distinct_dates == 2

    alpha = audit.df_dados[audit.df_dados["TAG"] == "#AAA111"].iloc[0]
    bravo = audit.df_dados[audit.df_dados["TAG"] == "#BBB222"].iloc[0]
    assert alpha["NOME"] == "AlphaRecente" and int(alpha["DOAÇÕES"]) == 300
    assert bravo["NOME"] == "BravoUltimo" and int(bravo["DOAÇÕES"]) == 99

    # SNAPSHOTS_ENRIQUECIDOS
    assert audit.snapshots_stats.raw_rows == 3
    assert audit.snapshots_stats.valid_rows == 2
    assert audit.snapshots_stats.invalid_rows_skipped == 1
    assert audit.snapshots_stats.duplicates_found == 1
    assert audit.snapshots_stats.duplicates_resolved == 1
    assert audit.snapshots_stats.unique_rows == 1
    assert int(audit.df_snapshots.iloc[0]["ESTRELAS_GUERRA_TOTAL"]) == 200
    assert pd.isna(audit.df_snapshots.iloc[0]["CONTRIBUICAO_CAPITAL_TOTAL"])
    assert int(audit.df_snapshots.iloc[0]["PONTOS_JOGOS_CLA"]) == 0
    assert audit.df_snapshots.iloc[0]["DATA_TRATADA"] == "2026-12-20"

    # CLA_META_RAW
    assert audit.cla_meta_stats.raw_rows == 3
    assert audit.cla_meta_stats.valid_rows == 2
    assert audit.cla_meta_stats.invalid_rows_skipped == 1
    assert audit.cla_meta_stats.duplicates_found == 1
    assert audit.cla_meta_stats.duplicates_resolved == 1
    assert audit.cla_meta_stats.unique_rows == 1
    assert int(audit.df_cla_meta.iloc[0]["CLAN_POINTS"]) == 40000


def test_auditoria_cla_meta_rejeita_clan_tag_divergente():
    df_meta = pd.DataFrame(
        [_row_meta("2026-12-20 14:00:00", "2026-12-20", clan_tag="#OUTROCLA")],
        columns=CLA_META_RAW_COLUMNS,
    )
    with pytest.raises(ValueError, match="CLAN_TAG divergente"):
        mig.auditar_cla_meta(df_meta, clan_tag="#2C8UR0G0L")


def test_preservacao_estrita_de_nulos_nullable_int():
    df_snaps = pd.DataFrame(
        [
            _row_snap(
                "2026-12-19 14:00:00",
                "2026-12-19",
                "#AAA111",
                estrelas_total="",
                capital_total=None,
                jogos_cla=pd.NA,
            ),
            _row_snap(
                "2026-12-20 14:00:00",
                "2026-12-20",
                "#AAA111",
                estrelas_total=0,
                capital_total=0,
                jogos_cla=0,
            ),
            _row_snap(
                "2026-12-21 14:00:00",
                "2026-12-21",
                "#AAA111",
                estrelas_total=5,
                capital_total="",
                jogos_cla=120,
            ),
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )
    df_clean, stats = mig.auditar_snapshots(df_snaps)
    assert stats.nullable_int_nulls == {
        "ESTRELAS_GUERRA_TOTAL": 1,
        "CONTRIBUICAO_CAPITAL_TOTAL": 2,
        "PONTOS_JOGOS_CLA": 1,
    }
    assert pd.isna(df_clean.iloc[0]["ESTRELAS_GUERRA_TOTAL"])
    assert pd.isna(df_clean.iloc[0]["CONTRIBUICAO_CAPITAL_TOTAL"])
    assert pd.isna(df_clean.iloc[0]["PONTOS_JOGOS_CLA"])
    assert df_clean.iloc[1]["ESTRELAS_GUERRA_TOTAL"] == 0
    assert df_clean.iloc[1]["CONTRIBUICAO_CAPITAL_TOTAL"] == 0
    assert df_clean.iloc[1]["PONTOS_JOGOS_CLA"] == 0

    linhas_pg = _preparar_linhas_snapshots(
        df_clean,
        clan_tag_norm="#2C8UR0G0L",
        fallback_data_tratada="2026-12-21",
    )
    # Índices: clan_tag(0) + SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    idx_est = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("ESTRELAS_GUERRA_TOTAL") + 1
    idx_cap = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("CONTRIBUICAO_CAPITAL_TOTAL") + 1
    idx_jog = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("PONTOS_JOGOS_CLA") + 1

    # NULL real (None), jamais 0
    assert linhas_pg[0][idx_est] is None
    assert linhas_pg[0][idx_cap] is None
    assert linhas_pg[0][idx_jog] is None
    # Zero legítimo continua int 0
    assert linhas_pg[1][idx_est] == 0 and type(linhas_pg[1][idx_est]) is int
    assert linhas_pg[1][idx_cap] == 0 and type(linhas_pg[1][idx_cap]) is int
    assert linhas_pg[1][idx_jog] == 0 and type(linhas_pg[1][idx_jog]) is int
    # Dia 3: 5, None, 120
    assert linhas_pg[2][idx_est] == 5
    assert linhas_pg[2][idx_cap] is None
    assert linhas_pg[2][idx_jog] == 120

    # Verifica que _reconstruir_jogos_cla não fabrica delta falso em dias com NULL
    df_dados = pd.DataFrame(
        [
            _row_dados("Alpha", "#AAA111", "2026-12-19 14:00:00"),
            _row_dados("Alpha", "#AAA111", "2026-12-20 14:00:00"),
            _row_dados("Alpha", "#AAA111", "2026-12-21 14:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    an_mem = modelar_dados_analiticos(df_dados, df_snaps, None)
    an_pg = modelar_dados_analiticos(df_dados, df_clean, None)
    assert an_mem.dedup_totals["clan_games_points_delta"] == 120
    assert an_pg.dedup_totals["clan_games_points_delta"] == 120


def test_comparar_golden_json_ignora_generated_at_e_detecta_divergencias():
    base = {
        "schema_version": "2.0",
        "generated_at": "2026-12-22T10:00:00-03:00",
        "clan_summary": {"clan_tag": "#2C8UR0G0L", "dedup_totals": {"war_stars": 10}},
        "members": [{"tag": "#AAA111", "town_hall_level": None, "health_score_current": 80.5}],
    }
    same_diff_ts = {**base, "generated_at": "2026-12-22T15:55:55-03:00"}

    diffs_ok, total_ok = mig.comparar_golden_json(base, same_diff_ts)
    assert total_ok == 0
    assert diffs_ok == []

    # Divergências reais: None vs 0, bool vs int, valor alterado, chave extra
    mutated = {
        "schema_version": "2.0",
        "generated_at": "2026-12-22T15:55:55-03:00",
        "clan_summary": {
            "clan_tag": "#2C8UR0G0L",
            "dedup_totals": {"war_stars": 9},
            "extra_key": True,
        },
        "members": [{"tag": "#AAA111", "town_hall_level": 0, "health_score_current": 80.5}],
    }
    diffs_bad, total_bad = mig.comparar_golden_json(base, mutated)
    assert total_bad == 3
    paths = [d.path for d in diffs_bad]
    assert "$.clan_summary.dedup_totals.war_stars" in paths
    assert "$.clan_summary.extra_key" in paths
    assert "$.members[0](tag=#AAA111).town_hall_level" in paths

    # bool vs int também é detectado
    diffs_bool, total_bool = mig.comparar_golden_json({"flag": 1}, {"flag": True})
    assert total_bool == 1
    assert "tipo divergente" in diffs_bool[0].reason


def test_executar_shadow_diff_falha_quando_metricas_nullable_divergem(tmp_path: Path):
    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({"FAKE_SHEET_ID_123": sheet})
    cfg = _make_config()
    planilha = gc.open_by_key(cfg.pipeline.spreadsheet_id)
    from src.sheets_loader import ler_abas_brutas

    df_d, df_s, df_m = ler_abas_brutas(planilha)
    audit = mig.auditar_e_preparar_historico(df_d, df_s, df_m, clan_tag=cfg.pipeline.clan_tag)
    an = modelar_dados_analiticos(df_d, df_s, df_m, tz=cfg.pipeline.tz)

    p_sheets = tmp_path / "sheets.json"
    p_pg = tmp_path / "pg.json"
    exportar_dashboard_json(
        an,
        clan_tag=cfg.pipeline.clan_tag,
        output_path=p_sheets,
        generated_at=datetime(2026, 12, 22, 10, 0, tzinfo=timezone.utc),
        tz=cfg.pipeline.tz,
    )
    exportar_dashboard_json(
        an,
        clan_tag=cfg.pipeline.clan_tag,
        output_path=p_pg,
        generated_at=datetime(2026, 12, 22, 11, 0, tzinfo=timezone.utc),
        tz=cfg.pipeline.tz,
    )

    # Força divergência de NULLs (ex.: um NULL convertido para 0 no Postgres)
    df_s_bad = audit.df_snapshots.copy()
    df_s_bad.loc[df_s_bad["PONTOS_JOGOS_CLA"].isna(), "PONTOS_JOGOS_CLA"] = 0
    metrics = mig.calcular_metricas_reconciliacao(
        audit=audit,
        df_dados_pg=audit.df_dados,
        df_snapshots_pg=df_s_bad,
        df_cla_meta_pg=audit.df_cla_meta,
        analytical_sheets=an,
        analytical_pg=an,
    )
    res = mig.executar_shadow_diff(p_sheets, p_pg, metrics=metrics)
    assert not res.matched
    assert any(d.path == "metrics.nullable_int_nulls.PONTOS_JOGOS_CLA" for d in res.metric_diffs)


def test_run_migration_completo_idempotencia_e_summary(tmp_path: Path):
    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({"FAKE_SHEET_ID_123": sheet})
    conn = _InMemoryPostgresConn()
    cfg = _make_config()
    summary_path = tmp_path / "step_summary.md"

    report1 = mig.run_migration(cfg, gc=gc, conn=conn, summary_file=summary_path)
    assert report1.shadow_diff.matched is True
    assert report1.shadow_diff.total_diffs == 0
    assert report1.migrations_applied == ["001_initial_schema.sql"]
    assert report1.etl_run_id == 1
    assert conn.etl_runs[1]["mode"] == "migration_sheets"
    assert conn.etl_runs[1]["status"] == "SUCCESS"
    assert len(conn.raw_member_daily) == 6
    assert len(conn.raw_member_snapshot) == 4
    assert len(conn.raw_clan_meta) == 2
    assert report1.gold_counts is not None
    assert sum(report1.gold_counts.values()) > 0
    assert conn.etl_runs[1]["rows_gold"] == sum(report1.gold_counts.values())
    assert conn.etl_runs[1]["rows_bronze"] == 12
    # Fake não foi fechado pois conn foi injetado
    assert conn.closed is False

    # Confirma NULLs reais preservados em bronze.raw_member_snapshot
    bravo_d19 = conn.raw_member_snapshot[("#2C8UR0G0L", date(2026, 12, 19), "#BBB222")]
    assert bravo_d19["estrelas_guerra_total"] is None
    assert bravo_d19["contribuicao_capital_total"] is None
    assert bravo_d19["pontos_jogos_cla"] is None
    alpha_d19 = conn.raw_member_snapshot[("#2C8UR0G0L", date(2026, 12, 19), "#AAA111")]
    assert alpha_d19["estrelas_guerra_total"] == 0

    # Summary Markdown gravado e sem segredos
    summary_text = summary_path.read_text(encoding="utf-8")
    assert "APROVADA — 100% Match" in summary_text
    assert "dedup_totals" in summary_text
    assert "FAKE_SHEET_ID_123" not in summary_text
    assert "SUPER_SECRET_DB_PASS" not in summary_text

    # Reexecução deve ser totalmente idempotente (ON CONFLICT DO NOTHING)
    report2 = mig.run_migration(cfg, gc=gc, conn=conn)
    assert report2.shadow_diff.matched is True
    assert report2.migrations_applied == []
    assert report2.bronze_inserted_flags == {
        ABA_DADOS: False,
        ABA_SNAPSHOTS_ENRIQUECIDOS: False,
        ABA_CLA_META_RAW: False,
    }
    assert len(conn.raw_member_daily) == 6
    assert len(conn.raw_member_snapshot) == 4
    assert len(conn.raw_clan_meta) == 2
    assert conn.etl_runs[2]["status"] == "SUCCESS"


def test_run_migration_skip_gold():
    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({"FAKE_SHEET_ID_123": sheet})
    conn = _InMemoryPostgresConn()
    cfg = _make_config()

    report = mig.run_migration(cfg, skip_gold=True, gc=gc, conn=conn)
    assert report.shadow_diff.matched is True
    assert report.gold_counts == {}
    assert conn.gold_dim_membros == {}
    assert conn.gold_fato_semanal == {}
    assert conn.gold_fato_eventos == {}
    assert conn.gold_resumo_cla == {}
    assert conn.etl_runs[1]["rows_gold"] == 0
    assert conn.etl_runs[1]["status"] == "SUCCESS"


def test_cli_dry_run_nao_exige_database_url_nem_abre_conexao(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
):
    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({"FAKE_SHEET_ID_123": sheet})
    summary_path = tmp_path / "dry_run_summary.md"

    monkeypatch.setenv("SPREADSHEET_ID", "FAKE_SHEET_ID_123")
    monkeypatch.setenv("CLAN_TAG", "#2C8UR0G0L")
    monkeypatch.setenv("TIMEZONE", "America/Sao_Paulo")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setattr(mig, "criar_cliente_gspread", lambda **kwargs: gc)

    def _boom_connect(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("criar_conexao não deve ser chamado em --dry-run")

    monkeypatch.setattr(mig, "criar_conexao", _boom_connect)

    exit_code = mig.main(["--dry-run", "--summary-file", str(summary_path)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "DRY-RUN APROVADO — 100% Match" in captured.out
    assert "FAKE_SHEET_ID_123" not in captured.out
    assert summary_path.is_file()
    assert "DRY-RUN APROVADO" in summary_path.read_text(encoding="utf-8")


def test_cli_shadow_diff_falha_retorna_exit_1_e_marca_etl_failed(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
):
    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({"FAKE_SHEET_ID_123": sheet})
    summary_path = tmp_path / "fail_summary.md"

    def _corromper_bronze(db: _InMemoryPostgresConn) -> None:
        key = ("#2C8UR0G0L", date(2026, 12, 20), "#AAA111")
        db.raw_member_daily[key]["doacoes"] = 9999

    conn = _InMemoryPostgresConn(tamper_after_bronze=_corromper_bronze)

    monkeypatch.setenv("SPREADSHEET_ID", "FAKE_SHEET_ID_123")
    monkeypatch.setenv("CLAN_TAG", "#2C8UR0G0L")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SECRET_PW@host-pooler/db")
    monkeypatch.setattr(mig, "criar_cliente_gspread", lambda **kwargs: gc)
    monkeypatch.setattr(mig, "criar_conexao", lambda url: conn)

    exit_code = mig.main(["--summary-file", str(summary_path)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert conn.closed is True
    assert conn.etl_runs[1]["status"] == "FAILED"
    assert "FALHA — Divergências Detectadas" in captured.out
    assert "total_donations" in captured.out
    assert "SECRET_PW" not in captured.out
    assert "SECRET_PW" not in captured.err
    assert "FALHA — Divergências Detectadas" in summary_path.read_text(encoding="utf-8")


def test_sanitizacao_impede_vazamento_de_segredos_em_excecao(
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    db_url = "postgresql://admin:ULTRA_SECRET_DB@ep-pooler.neon.tech/neondb?sslmode=require"
    gcp_json = json.dumps({"type": "service_account", "private_key": "-----BEGIN PRIVATE KEY-----\nXYZ\n-----END PRIVATE KEY-----"})
    sheet_id = "SUPER_SECRET_SPREADSHEET_ID_999"

    sheet = _build_historical_spreadsheet()
    gc = FakeGspreadClient({sheet_id: sheet})
    conn = _InMemoryPostgresConn(
        fail_on="INSERT INTO bronze.raw_member_daily",
        fail_message=f"db={db_url} creds={gcp_json} sheet={sheet_id}",
    )

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("GCP_CREDENTIALS", gcp_json)
    monkeypatch.setenv("SPREADSHEET_ID", sheet_id)
    monkeypatch.setenv("CLAN_TAG", "#2C8UR0G0L")
    monkeypatch.setattr(mig, "criar_cliente_gspread", lambda **kwargs: gc)
    monkeypatch.setattr(mig, "criar_conexao", lambda url: conn)

    summary_path = tmp_path / "error_summary.md"
    with caplog.at_level("INFO"):
        exit_code = mig.main(["--summary-file", str(summary_path)])

    captured = capsys.readouterr()
    summary_text = summary_path.read_text(encoding="utf-8")
    err_msg = str(conn.etl_runs[1]["error_message"])
    tudo = "\n".join([captured.out, captured.err, caplog.text, summary_text, err_msg])

    assert exit_code == 1
    assert conn.etl_runs[1]["status"] == "FAILED"
    assert "ULTRA_SECRET_DB" not in tudo
    assert db_url not in tudo
    assert "BEGIN PRIVATE KEY" not in tudo
    assert gcp_json not in tudo
    assert sheet_id not in tudo
    assert "[REDACTED]" in err_msg


def test_workflow_migrar_sheets_para_postgres_estrutura_minima():
    assert WORKFLOW_PATH.is_file()
    texto = WORKFLOW_PATH.read_text(encoding="utf-8")

    # Gatilho exclusivo manual com dry_run default false
    assert "workflow_dispatch:" in texto
    assert "schedule:" not in texto
    assert "push:" not in texto
    assert "pull_request:" not in texto
    assert "dry_run:" in texto
    assert "default: false" in texto

    # Permissões mínimas
    assert "contents: read" in texto
    assert "contents: write" not in texto

    # Segredos, variáveis e execução
    assert "secrets.GCP_CREDENTIALS" in texto
    assert "secrets.DATABASE_URL" in texto
    assert "vars.SPREADSHEET_ID" in texto
    assert "vars.CLAN_TAG" in texto
    assert "vars.TIMEZONE" in texto
    assert "pip install -r requirements.txt" in texto
    assert "scripts/migrate_sheets_to_postgres.py" in texto
    assert "--dry-run" in texto
    assert "GITHUB_STEP_SUMMARY" in texto
