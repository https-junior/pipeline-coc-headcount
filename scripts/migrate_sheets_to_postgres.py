"""Migração histórica idempotente do Google Sheets para PostgreSQL (Neon) com Shadow Diff."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import logging
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any, Callable, Mapping, Sequence

# Garante import de `src.*` quando executado como `python scripts/migrate_sheets_to_postgres.py`.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd

from src.analytics import (
    AnalyticalDatasets,
    _extrair_data_iso,
    _parse_str,
    _safe_tag,
    modelar_dados_analiticos,
    parse_float,
    parse_int,
    parse_nullable_int,
)
from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_DIM_MEMBROS,
    ABA_FATO_EVENTOS,
    ABA_FATO_SEMANAL,
    ABA_RESUMO_CLA,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    CLA_META_RAW_COLUMNS,
    CLA_META_RAW_COLUMN_TYPES,
    DADOS_COLUMNS,
    DADOS_COLUMN_TYPES,
    PipelineConfig,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    load_config,
    normalizar_tag,
)
from src.dashboard_export import exportar_dashboard_json
from src.postgres_loader import (
    _construir_df_leitura,
    _preparar_linhas_cla_meta,
    _preparar_linhas_dados,
    _preparar_linhas_snapshots,
    aplicar_migrations,
    carregar_datasets_no_postgres,
    criar_conexao,
    finalizar_etl_run,
    iniciar_etl_run,
    ler_tabelas_brutas,
    materializar_modelo_analitico_postgres,
)
from src.sheets_loader import criar_cliente_gspread, ler_abas_brutas
from src.transformer import PipelineDatasets

logger = logging.getLogger(__name__)

NULLABLE_INT_SNAPSHOT_COLUMNS: tuple[str, ...] = (
    "ESTRELAS_GUERRA_TOTAL",
    "CONTRIBUICAO_CAPITAL_TOTAL",
    "PONTOS_JOGOS_CLA",
)

EVENT_TYPES_ORDER: tuple[str, ...] = (
    "GUERRA",
    "LIGA",
    "CAPITAL",
    "DOACAO_TEMPORADA",
    "JOGOS_CLA",
)

_PG_URI_CRED_RE = re.compile(r"(postgres(?:ql)?://)([^@\s/]+)@", re.IGNORECASE)
_PRIVATE_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.DOTALL,
)
_JSON_PRIVATE_KEY_RE = re.compile(r'("private_key"\s*:\s*")([^"]+)(")')
_MISSING = object()
_LIST_ID_KEYS: tuple[str, ...] = ("tag", "week_iso", "event_id", "season", "date")


@dataclass(frozen=True)
class MigrationConfig:
    """Configuração de migração histórica (reaproveita PipelineConfig + DATABASE_URL)."""

    pipeline: PipelineConfig
    database_url: str | None


@dataclass(frozen=True)
class TableAuditStats:
    """Estatísticas de auditoria e deduplicação determinística de uma aba histórica."""

    table_name: str
    raw_rows: int
    valid_rows: int
    invalid_rows_skipped: int
    duplicates_found: int
    duplicates_resolved: int
    unique_rows: int
    min_date: str | None
    max_date: str | None
    distinct_dates: int
    nullable_int_nulls: dict[str, int]
    non_nullable_int_blanks: dict[str, int]
    duplicate_examples: tuple[str, ...] = ()


@dataclass
class HistoricalAuditResult:
    """DataFrames auditados, deduplicados e prontos para carga idempotente no PostgreSQL."""

    df_dados: pd.DataFrame
    df_snapshots: pd.DataFrame
    df_cla_meta: pd.DataFrame
    dados_stats: TableAuditStats
    snapshots_stats: TableAuditStats
    cla_meta_stats: TableAuditStats
    latest_data_coleta: str
    latest_data_tratada: str


@dataclass(frozen=True)
class DiffItem:
    """Representa uma divergência objetiva encontrada no Golden-File ou na reconciliação."""

    path: str
    sheets_value: Any
    postgres_value: Any
    reason: str


@dataclass(frozen=True)
class ReconciliationMetrics:
    """Métricas lado a lado para reconciliação Sheets vs PostgreSQL."""

    bronze_rows_sheets: dict[str, int]
    bronze_rows_postgres: dict[str, int]
    gold_rows_sheets: dict[str, int]
    gold_rows_postgres: dict[str, int]
    nullable_int_nulls_sheets: dict[str, int]
    nullable_int_nulls_postgres: dict[str, int]
    dedup_totals_sheets: dict[str, int]
    dedup_totals_postgres: dict[str, int]
    distinct_events_sheets: dict[str, int]
    distinct_events_postgres: dict[str, int]
    totals_sheets: dict[str, int]
    totals_postgres: dict[str, int]


@dataclass(frozen=True)
class ShadowDiffResult:
    """Resultado completo da validação Golden-File e das métricas de reconciliação."""

    matched: bool
    json_diffs: list[DiffItem]
    metric_diffs: list[DiffItem]
    total_diffs: int
    truncated: bool
    metrics: ReconciliationMetrics


@dataclass
class MigrationReport:
    """Resumo consolidado retornado por run_migration."""

    dry_run: bool
    skip_gold: bool
    clan_tag: str
    migrations_applied: list[str]
    etl_run_id: int | None
    bronze_inserted_flags: dict[str, bool] | None
    gold_counts: dict[str, int] | None
    audit: HistoricalAuditResult
    shadow_diff: ShadowDiffResult
    summary_markdown: str


def sanitizar_mensagem_erro(
    mensagem: str,
    segredos: Sequence[str | None] = (),
    *,
    max_len: int = 1000,
) -> str:
    """Remove segredos conhecidos, credenciais em URIs Postgres e chaves privadas."""
    texto = str(mensagem or "")
    for segredo in segredos:
        if not segredo:
            continue
        for variante in (segredo, segredo.strip()):
            if variante:
                texto = texto.replace(variante, "[REDACTED]")
    texto = _PG_URI_CRED_RE.sub(r"\1[REDACTED]@", texto)
    texto = _PRIVATE_KEY_RE.sub("[REDACTED_PRIVATE_KEY]", texto)
    texto = _JSON_PRIVATE_KEY_RE.sub(r"\1[REDACTED_PRIVATE_KEY]\3", texto)
    if len(texto) > max_len:
        return texto[: max_len - 3] + "..."
    return texto


def load_migration_config(
    environ: Mapping[str, str] | None = None,
    *,
    require_database_url: bool = True,
) -> MigrationConfig:
    """Carrega configuração da migração a partir do ambiente sem expor segredos."""
    env = os.environ if environ is None else environ
    pipeline_cfg = load_config(env)
    database_url = (env.get("DATABASE_URL") or "").strip() or None
    if require_database_url and not database_url:
        raise ValueError(
            "Variável obrigatória ausente: DATABASE_URL. "
            "Configure em Settings -> Secrets and variables -> Actions -> Secrets "
            "(ou no ambiente local)."
        )
    return MigrationConfig(pipeline=pipeline_cfg, database_url=database_url)


def _validar_colunas_aba(
    df: pd.DataFrame | None,
    expected_columns: Sequence[str],
    nome_aba: str,
) -> pd.DataFrame:
    esperado = list(expected_columns)
    if df is None:
        return pd.DataFrame(columns=esperado)
    encontrado = df.columns.tolist()
    if encontrado != esperado:
        raise ValueError(
            f"Colunas divergentes na aba '{nome_aba}'. "
            f"Esperado: {esperado}. Encontrado: {encontrado}."
        )
    return df


def _is_blank_cell(valor: Any) -> bool:
    if valor is None or isinstance(valor, bool):
        return True
    try:
        if pd.isna(valor):
            return True
    except (TypeError, ValueError):
        pass
    return not str(valor).strip()


def _construir_df_tipado(
    rows: list[dict[str, Any]],
    columns: Sequence[str],
    column_types: Mapping[str, str],
) -> pd.DataFrame:
    col_list = list(columns)
    data: dict[str, Any] = {}
    for col in col_list:
        tipo = column_types[col]
        vals = [r[col] for r in rows]
        if tipo == "int":
            data[col] = pd.Series(vals, dtype="int64")
        elif tipo == "nullable_int":
            data[col] = pd.array(vals, dtype="Int64")
        elif tipo == "float":
            data[col] = pd.Series(vals, dtype="float64")
        elif tipo == "nullable_float":
            data[col] = pd.array(vals, dtype="Float64")
        elif tipo == "str":
            data[col] = pd.Series(vals, dtype="object")
        else:
            raise ValueError(f"Tipo de coluna não suportado: {tipo}")
    return pd.DataFrame(data, columns=col_list)


def _registrar_exemplo_duplicata(exemplos: list[str], chave_texto: str, limite: int = 10) -> None:
    if len(exemplos) < limite and chave_texto not in exemplos:
        exemplos.append(chave_texto)


def _date_bounds(datas: Sequence[str]) -> tuple[str | None, str | None, int]:
    if not datas:
        return None, None, 0
    unicas = sorted(set(datas))
    return unicas[0], unicas[-1], len(unicas)


def _contar_blanks_nao_nulos(
    winning_raw_rows: Sequence[Mapping[str, Any]],
    columns: Sequence[str],
    column_types: Mapping[str, str],
) -> dict[str, int]:
    blanks: dict[str, int] = {}
    for col in columns:
        if column_types[col] != "int":
            continue
        qtd = sum(1 for raw in winning_raw_rows if parse_nullable_int(raw.get(col)) is None)
        if qtd > 0:
            blanks[col] = qtd
    return blanks


def auditar_dados(df_dados: pd.DataFrame | None) -> tuple[pd.DataFrame, TableAuditStats]:
    """Audita e deduplica DADOS por (DATA_TRATADA, TAG) com a regra de src/analytics.py."""
    df = _validar_colunas_aba(df_dados, DADOS_COLUMNS, ABA_DADOS)
    raw_rows = len(df)
    valid_rows = 0
    invalid_rows_skipped = 0
    duplicates_found = 0
    duplicates_resolved = 0
    examples: list[str] = []

    winners: dict[tuple[str, str], tuple[str, dict[str, Any], Mapping[str, Any]]] = {}
    for row in df.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_COLETA"))
        tag = _safe_tag(row.get("TAG"))
        if not data_tratada or not tag:
            invalid_rows_skipped += 1
            continue

        valid_rows += 1
        data_coleta = _parse_str(row.get("DATA_COLETA"))
        key = (data_tratada, tag)
        existente = winners.get(key)
        if existente is not None:
            duplicates_found += 1
            duplicates_resolved += 1
            _registrar_exemplo_duplicata(examples, f"{data_tratada}|{tag}")
            # Mesma regra determinística de src/analytics.py:
            # vence o maior DATA_COLETA; em caso de empate, vence a última linha.
            if data_coleta < existente[0]:
                continue

        rec = {
            "NOME": _parse_str(row.get("NOME")),
            "TAG": tag,
            "CARGO": _parse_str(row.get("CARGO")),
            "NÍVEL": parse_int(row.get("NÍVEL")),
            "TROFÉUS": parse_int(row.get("TROFÉUS")),
            "DOAÇÕES": parse_int(row.get("DOAÇÕES")),
            "DOAÇÕES_RECEBIDAS": parse_int(row.get("DOAÇÕES_RECEBIDAS")),
            "TAXA_DOAÇÃO": parse_float(row.get("TAXA_DOAÇÃO")),
            "ATAQUES_GUERRA": parse_int(row.get("ATAQUES_GUERRA")),
            "ESTRELAS_GUERRA": parse_int(row.get("ESTRELAS_GUERRA")),
            "DESTRUIÇÃO_GUERRA": parse_int(row.get("DESTRUIÇÃO_GUERRA")),
            "ATAQUES_LIGA": parse_int(row.get("ATAQUES_LIGA")),
            "ESTRELAS_LIGA": parse_int(row.get("ESTRELAS_LIGA")),
            "DESTRUIÇÃO_LIGA": parse_int(row.get("DESTRUIÇÃO_LIGA")),
            "ATAQUES_CAPITAL": parse_int(row.get("ATAQUES_CAPITAL")),
            "OURO_CAPITAL": parse_int(row.get("OURO_CAPITAL")),
            "DATA_COLETA": data_coleta,
        }
        winners[key] = (data_coleta, rec, row)

    ordered_keys = sorted(
        winners.keys(),
        key=lambda k: (k[0], winners[k][1]["DATA_COLETA"], k[1]),
    )
    rows_out = [winners[k][1] for k in ordered_keys]
    winning_raw = [winners[k][2] for k in ordered_keys]
    datas = [k[0] for k in ordered_keys]
    min_date, max_date, distinct_dates = _date_bounds(datas)
    non_null_blanks = _contar_blanks_nao_nulos(winning_raw, DADOS_COLUMNS, DADOS_COLUMN_TYPES)

    df_clean = _construir_df_tipado(rows_out, DADOS_COLUMNS, DADOS_COLUMN_TYPES)
    stats = TableAuditStats(
        table_name=ABA_DADOS,
        raw_rows=raw_rows,
        valid_rows=valid_rows,
        invalid_rows_skipped=invalid_rows_skipped,
        duplicates_found=duplicates_found,
        duplicates_resolved=duplicates_resolved,
        unique_rows=len(df_clean),
        min_date=min_date,
        max_date=max_date,
        distinct_dates=distinct_dates,
        nullable_int_nulls={},
        non_nullable_int_blanks=non_null_blanks,
        duplicate_examples=tuple(examples),
    )
    return df_clean, stats


def auditar_snapshots(
    df_snapshots: pd.DataFrame | None,
) -> tuple[pd.DataFrame, TableAuditStats]:
    """Audita e deduplica SNAPSHOTS_ENRIQUECIDOS preservando NULL real em nullable_int."""
    df = _validar_colunas_aba(df_snapshots, SNAPSHOTS_ENRIQUECIDOS_COLUMNS, ABA_SNAPSHOTS_ENRIQUECIDOS)
    raw_rows = len(df)
    valid_rows = 0
    invalid_rows_skipped = 0
    duplicates_found = 0
    duplicates_resolved = 0
    examples: list[str] = []

    winners: dict[tuple[str, str], tuple[str, dict[str, Any], Mapping[str, Any]]] = {}
    for row in df.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_TRATADA")) or _extrair_data_iso(
            row.get("DATA_COLETA")
        )
        tag = _safe_tag(row.get("TAG"))
        if not data_tratada or not tag:
            invalid_rows_skipped += 1
            continue

        valid_rows += 1
        data_coleta = _parse_str(row.get("DATA_COLETA"))
        key = (data_tratada, tag)
        existente = winners.get(key)
        if existente is not None:
            duplicates_found += 1
            duplicates_resolved += 1
            _registrar_exemplo_duplicata(examples, f"{data_tratada}|{tag}")
            if data_coleta < existente[0]:
                continue

        rec = {
            "DATA_COLETA": data_coleta,
            "DATA_TRATADA": data_tratada,
            "TAG": tag,
            "CV": parse_int(row.get("CV")),
            "LIGA_TROFEUS": _parse_str(row.get("LIGA_TROFEUS")),
            "RANK_CLA": parse_int(row.get("RANK_CLA")),
            "GUERRA_ESTADO": _parse_str(row.get("GUERRA_ESTADO")),
            "GUERRA_END_TIME": _parse_str(row.get("GUERRA_END_TIME")),
            "ESCALADO_GUERRA": parse_int(row.get("ESCALADO_GUERRA")),
            "GUERRA_LIMITE_ATAQUES": parse_int(row.get("GUERRA_LIMITE_ATAQUES")),
            "LIGA_TEMPORADA": _parse_str(row.get("LIGA_TEMPORADA")),
            "LIGA_DIAS_ESCALADO": parse_int(row.get("LIGA_DIAS_ESCALADO")),
            "CAPITAL_START_TIME": _parse_str(row.get("CAPITAL_START_TIME")),
            "CAPITAL_ESTADO": _parse_str(row.get("CAPITAL_ESTADO")),
            "CAPITAL_LIMITE_ATAQUES": parse_int(row.get("CAPITAL_LIMITE_ATAQUES")),
            "ESCUDO_GUERRA": _parse_str(row.get("ESCUDO_GUERRA")),
            # Preservação estrita de NULL ("" / None / NaN -> None; jamais 0).
            "ESTRELAS_GUERRA_TOTAL": parse_nullable_int(row.get("ESTRELAS_GUERRA_TOTAL")),
            "CONTRIBUICAO_CAPITAL_TOTAL": parse_nullable_int(row.get("CONTRIBUICAO_CAPITAL_TOTAL")),
            "PONTOS_JOGOS_CLA": parse_nullable_int(row.get("PONTOS_JOGOS_CLA")),
        }
        winners[key] = (data_coleta, rec, row)

    ordered_keys = sorted(
        winners.keys(),
        key=lambda k: (k[0], winners[k][1]["DATA_COLETA"], k[1]),
    )
    rows_out = [winners[k][1] for k in ordered_keys]
    winning_raw = [winners[k][2] for k in ordered_keys]
    datas = [k[0] for k in ordered_keys]
    min_date, max_date, distinct_dates = _date_bounds(datas)
    non_null_blanks = _contar_blanks_nao_nulos(
        winning_raw,
        SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
        SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    )

    df_clean = _construir_df_tipado(
        rows_out,
        SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
        SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    )
    nullable_int_nulls = {
        col: int(df_clean[col].isna().sum()) for col in NULLABLE_INT_SNAPSHOT_COLUMNS
    }
    stats = TableAuditStats(
        table_name=ABA_SNAPSHOTS_ENRIQUECIDOS,
        raw_rows=raw_rows,
        valid_rows=valid_rows,
        invalid_rows_skipped=invalid_rows_skipped,
        duplicates_found=duplicates_found,
        duplicates_resolved=duplicates_resolved,
        unique_rows=len(df_clean),
        min_date=min_date,
        max_date=max_date,
        distinct_dates=distinct_dates,
        nullable_int_nulls=nullable_int_nulls,
        non_nullable_int_blanks=non_null_blanks,
        duplicate_examples=tuple(examples),
    )
    return df_clean, stats


def auditar_cla_meta(
    df_cla_meta: pd.DataFrame | None,
    *,
    clan_tag: str,
) -> tuple[pd.DataFrame, TableAuditStats]:
    """Audita e deduplica CLA_META_RAW por DATA_TRATADA com a regra de src/analytics.py."""
    clan_tag_norm = normalizar_tag(clan_tag)
    df = _validar_colunas_aba(df_cla_meta, CLA_META_RAW_COLUMNS, ABA_CLA_META_RAW)
    raw_rows = len(df)
    valid_rows = 0
    invalid_rows_skipped = 0
    duplicates_found = 0
    duplicates_resolved = 0
    examples: list[str] = []

    winners: dict[str, tuple[str, dict[str, Any], Mapping[str, Any]]] = {}
    for row in df.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_TRATADA")) or _extrair_data_iso(
            row.get("DATA_COLETA")
        )
        if not data_tratada:
            invalid_rows_skipped += 1
            continue

        raw_ctag = "" if _is_blank_cell(row.get("CLAN_TAG")) else str(row.get("CLAN_TAG")).strip()
        if raw_ctag:
            ctag_linha = normalizar_tag(raw_ctag)
            if ctag_linha != clan_tag_norm:
                raise ValueError(
                    f"CLAN_TAG divergente em {ABA_CLA_META_RAW} ({data_tratada}): "
                    f"esperado '{clan_tag_norm}', encontrado '{ctag_linha}'."
                )

        valid_rows += 1
        data_coleta = _parse_str(row.get("DATA_COLETA"))
        existente = winners.get(data_tratada)
        if existente is not None:
            duplicates_found += 1
            duplicates_resolved += 1
            _registrar_exemplo_duplicata(examples, data_tratada)
            if data_coleta < existente[0]:
                continue

        rec = {
            "DATA_COLETA": data_coleta,
            "DATA_TRATADA": data_tratada,
            "CLAN_TAG": clan_tag_norm,
            "CLAN_NOME": _parse_str(row.get("CLAN_NOME")),
            "CLAN_LEVEL": parse_int(row.get("CLAN_LEVEL")),
            "CLAN_POINTS": parse_int(row.get("CLAN_POINTS")),
            "CLAN_CAPITAL_POINTS": parse_int(row.get("CLAN_CAPITAL_POINTS")),
            "WAR_WIN_STREAK": parse_int(row.get("WAR_WIN_STREAK")),
            "WAR_LEAGUE": _parse_str(row.get("WAR_LEAGUE")),
            "QTD_MEMBROS": parse_int(row.get("QTD_MEMBROS")),
        }
        winners[data_tratada] = (data_coleta, rec, row)

    ordered_dates = sorted(winners.keys(), key=lambda d: (d, winners[d][1]["DATA_COLETA"]))
    rows_out = [winners[d][1] for d in ordered_dates]
    winning_raw = [winners[d][2] for d in ordered_dates]
    min_date, max_date, distinct_dates = _date_bounds(ordered_dates)
    non_null_blanks = _contar_blanks_nao_nulos(
        winning_raw,
        CLA_META_RAW_COLUMNS,
        CLA_META_RAW_COLUMN_TYPES,
    )

    df_clean = _construir_df_tipado(rows_out, CLA_META_RAW_COLUMNS, CLA_META_RAW_COLUMN_TYPES)
    stats = TableAuditStats(
        table_name=ABA_CLA_META_RAW,
        raw_rows=raw_rows,
        valid_rows=valid_rows,
        invalid_rows_skipped=invalid_rows_skipped,
        duplicates_found=duplicates_found,
        duplicates_resolved=duplicates_resolved,
        unique_rows=len(df_clean),
        min_date=min_date,
        max_date=max_date,
        distinct_dates=distinct_dates,
        nullable_int_nulls={},
        non_nullable_int_blanks=non_null_blanks,
        duplicate_examples=tuple(examples),
    )
    return df_clean, stats


def _log_table_audit(stats: TableAuditStats) -> None:
    periodo = (
        f"{stats.min_date}..{stats.max_date}"
        if stats.min_date and stats.max_date
        else "sem dados"
    )
    logger.info(
        "Auditoria %s: raw=%d valid=%d invalid_skipped=%d dup_found=%d dup_resolved=%d "
        "unique=%d periodo=%s dias=%d",
        stats.table_name,
        stats.raw_rows,
        stats.valid_rows,
        stats.invalid_rows_skipped,
        stats.duplicates_found,
        stats.duplicates_resolved,
        stats.unique_rows,
        periodo,
        stats.distinct_dates,
    )
    if stats.duplicate_examples:
        logger.info(
            "Exemplos de duplicatas resolvidas em %s: %s",
            stats.table_name,
            ", ".join(stats.duplicate_examples),
        )
    if stats.nullable_int_nulls:
        logger.info(
            "Nulos preservados (nullable_int) em %s: %s",
            stats.table_name,
            stats.nullable_int_nulls,
        )
    if stats.non_nullable_int_blanks:
        logger.warning(
            "Células vazias em colunas inteiras NOT NULL de %s (coagidas para 0 pelo schema): %s",
            stats.table_name,
            stats.non_nullable_int_blanks,
        )


def auditar_e_preparar_historico(
    df_dados: pd.DataFrame | None,
    df_snapshots: pd.DataFrame | None,
    df_cla_meta: pd.DataFrame | None,
    *,
    clan_tag: str,
) -> HistoricalAuditResult:
    """Executa auditoria e deduplicação determinística das 3 abas brutas do Sheets."""
    df_dados_clean, dados_stats = auditar_dados(df_dados)
    df_snaps_clean, snaps_stats = auditar_snapshots(df_snapshots)
    df_meta_clean, meta_stats = auditar_cla_meta(df_cla_meta, clan_tag=clan_tag)

    for st in (dados_stats, snaps_stats, meta_stats):
        _log_table_audit(st)

    candidatas_data = [
        d for d in (dados_stats.max_date, snaps_stats.max_date, meta_stats.max_date) if d
    ]
    latest_data_tratada = max(candidatas_data) if candidatas_data else ""
    candidatas_coleta = [
        str(df["DATA_COLETA"].max())
        for df in (df_dados_clean, df_snaps_clean, df_meta_clean)
        if not df.empty
    ]
    latest_data_coleta = max(candidatas_coleta) if candidatas_coleta else latest_data_tratada

    return HistoricalAuditResult(
        df_dados=df_dados_clean,
        df_snapshots=df_snaps_clean,
        df_cla_meta=df_meta_clean,
        dados_stats=dados_stats,
        snapshots_stats=snaps_stats,
        cla_meta_stats=meta_stats,
        latest_data_coleta=latest_data_coleta,
        latest_data_tratada=latest_data_tratada,
    )


def simular_roundtrip_postgres(
    audit: HistoricalAuditResult,
    *,
    clan_tag: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Simula em memória o round-trip bronze (preparação + SELECT) sem abrir conexão DB."""
    clan_tag_norm = normalizar_tag(clan_tag)
    fallback_dt = audit.latest_data_tratada or None

    linhas_dados = _preparar_linhas_dados(
        audit.df_dados,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )
    linhas_snaps = _preparar_linhas_snapshots(
        audit.df_snapshots,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )
    linhas_meta = _preparar_linhas_cla_meta(
        audit.df_cla_meta,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )

    idx_data_coleta = DADOS_COLUMNS.index("DATA_COLETA")
    rows_dados_select: list[tuple[Any, ...]] = []
    for row in linhas_dados:
        projected = list(row[2:])
        if not projected[idx_data_coleta]:
            projected[idx_data_coleta] = row[1].isoformat()
        rows_dados_select.append(tuple(projected))

    rows_snaps_select = [row[1:] for row in linhas_snaps]
    rows_meta_select = list(linhas_meta)

    df_dados_sim = _construir_df_leitura(rows_dados_select, DADOS_COLUMNS, DADOS_COLUMN_TYPES)
    df_snaps_sim = _construir_df_leitura(
        rows_snaps_select,
        SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
        SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    )
    df_meta_sim = _construir_df_leitura(
        rows_meta_select,
        CLA_META_RAW_COLUMNS,
        CLA_META_RAW_COLUMN_TYPES,
    )
    return df_dados_sim, df_snaps_sim, df_meta_sim


def _element_label(path: str, idx: int, a: Any, b: Any) -> str:
    ref = a if isinstance(a, dict) else (b if isinstance(b, dict) else None)
    if ref is not None:
        id_parts = [f"{k}={ref[k]}" for k in _LIST_ID_KEYS if k in ref and ref[k] != ""]
        if id_parts:
            return f"{path}[{idx}]({', '.join(id_parts)})"
    return f"{path}[{idx}]"


def _format_diff_value(val: Any, max_len: int = 120) -> str:
    if val is _MISSING:
        return "<MISSING>"
    texto = json.dumps(val, ensure_ascii=False)
    if len(texto) > max_len:
        return texto[: max_len - 3] + "..."
    return texto


def _comparar_valores(
    a: Any,
    b: Any,
    *,
    path: str,
    ignore_root_keys: set[str],
    diffs: list[DiffItem],
    total_ref: list[int],
    max_diffs: int,
) -> None:
    def _registrar(item_path: str, val_a: Any, val_b: Any, reason: str) -> None:
        total_ref[0] += 1
        if len(diffs) < max_diffs:
            diffs.append(
                DiffItem(
                    path=item_path,
                    sheets_value=val_a,
                    postgres_value=val_b,
                    reason=reason,
                )
            )

    if type(a) is not type(b):
        _registrar(path, a, b, f"tipo divergente ({type(a).__name__} != {type(b).__name__})")
        return

    if isinstance(a, dict):
        keys_a = set(a.keys())
        keys_b = set(b.keys())
        if path == "$":
            keys_a -= ignore_root_keys
            keys_b -= ignore_root_keys

        for key in sorted(keys_a - keys_b):
            _registrar(f"{path}.{key}", a[key], _MISSING, "chave ausente no PostgreSQL")
        for key in sorted(keys_b - keys_a):
            _registrar(f"{path}.{key}", _MISSING, b[key], "chave extra no PostgreSQL")
        for key in sorted(keys_a & keys_b):
            _comparar_valores(
                a[key],
                b[key],
                path=f"{path}.{key}",
                ignore_root_keys=ignore_root_keys,
                diffs=diffs,
                total_ref=total_ref,
                max_diffs=max_diffs,
            )
        return

    if isinstance(a, list):
        if len(a) != len(b):
            _registrar(path, len(a), len(b), f"tamanho de lista divergente ({len(a)} != {len(b)})")
        for idx in range(min(len(a), len(b))):
            item_path = _element_label(path, idx, a[idx], b[idx])
            _comparar_valores(
                a[idx],
                b[idx],
                path=item_path,
                ignore_root_keys=ignore_root_keys,
                diffs=diffs,
                total_ref=total_ref,
                max_diffs=max_diffs,
            )
        return

    if a != b:
        _registrar(path, a, b, "valor divergente")


def comparar_golden_json(
    sheets_payload: Any,
    postgres_payload: Any,
    *,
    ignore_root_keys: Sequence[str] = ("generated_at",),
    max_diffs: int = 50,
) -> tuple[list[DiffItem], int]:
    """Compara payloads Golden-File JSON recursivamente ignorando chaves raiz configuradas."""
    diffs: list[DiffItem] = []
    total_ref = [0]
    _comparar_valores(
        sheets_payload,
        postgres_payload,
        path="$",
        ignore_root_keys=set(ignore_root_keys),
        diffs=diffs,
        total_ref=total_ref,
        max_diffs=max(1, int(max_diffs)),
    )
    return diffs, total_ref[0]


def _contar_eventos_distintos(df_eventos: pd.DataFrame) -> dict[str, int]:
    contagens: dict[str, int] = {tipo: 0 for tipo in EVENT_TYPES_ORDER}
    if df_eventos is None or df_eventos.empty:
        return {"total": 0, **contagens}

    for tipo in EVENT_TYPES_ORDER:
        sub = df_eventos[df_eventos["TIPO_EVENTO"] == tipo]
        contagens[tipo] = int(sub["EVENTO_ID"].nunique()) if not sub.empty else 0

    total = int(df_eventos[["TIPO_EVENTO", "EVENTO_ID"]].drop_duplicates().shape[0])
    return {"total": total, **contagens}


def _extrair_totais(dedup_totals: Mapping[str, Any]) -> dict[str, int]:
    war_stars = int(dedup_totals.get("war_stars", 0))
    cwl_stars = int(dedup_totals.get("cwl_stars", 0))
    return {
        "total_donations": int(dedup_totals.get("total_donations", 0)),
        "total_received": int(dedup_totals.get("total_received", 0)),
        "war_stars": war_stars,
        "cwl_stars": cwl_stars,
        "total_stars": war_stars + cwl_stars,
        "capital_gold": int(dedup_totals.get("capital_gold", 0)),
        "war_attacks": int(dedup_totals.get("war_attacks", 0)),
        "cwl_attacks": int(dedup_totals.get("cwl_attacks", 0)),
        "capital_attacks": int(dedup_totals.get("capital_attacks", 0)),
        "clan_games_points_delta": int(dedup_totals.get("clan_games_points_delta", 0)),
    }


def _contar_nulos_nullable_int(df_snapshots: pd.DataFrame | None) -> dict[str, int]:
    if df_snapshots is None or df_snapshots.empty:
        return {col: 0 for col in NULLABLE_INT_SNAPSHOT_COLUMNS}
    return {col: int(df_snapshots[col].isna().sum()) for col in NULLABLE_INT_SNAPSHOT_COLUMNS}


def _gold_row_counts(analytical: AnalyticalDatasets) -> dict[str, int]:
    return {
        ABA_DIM_MEMBROS: int(len(analytical.dim_membros)),
        ABA_FATO_SEMANAL: int(len(analytical.fato_semanal)),
        ABA_FATO_EVENTOS: int(len(analytical.fato_eventos)),
        ABA_RESUMO_CLA: int(len(analytical.resumo_cla)),
    }


def calcular_metricas_reconciliacao(
    *,
    audit: HistoricalAuditResult,
    df_dados_pg: pd.DataFrame,
    df_snapshots_pg: pd.DataFrame,
    df_cla_meta_pg: pd.DataFrame,
    analytical_sheets: AnalyticalDatasets,
    analytical_pg: AnalyticalDatasets,
) -> ReconciliationMetrics:
    """Consolida métricas comparativas entre Sheets e PostgreSQL."""
    dedup_sheets = {k: int(v) for k, v in (analytical_sheets.dedup_totals or {}).items()}
    dedup_pg = {k: int(v) for k, v in (analytical_pg.dedup_totals or {}).items()}

    return ReconciliationMetrics(
        bronze_rows_sheets={
            ABA_DADOS: audit.dados_stats.unique_rows,
            ABA_SNAPSHOTS_ENRIQUECIDOS: audit.snapshots_stats.unique_rows,
            ABA_CLA_META_RAW: audit.cla_meta_stats.unique_rows,
        },
        bronze_rows_postgres={
            ABA_DADOS: int(len(df_dados_pg)),
            ABA_SNAPSHOTS_ENRIQUECIDOS: int(len(df_snapshots_pg)),
            ABA_CLA_META_RAW: int(len(df_cla_meta_pg)),
        },
        gold_rows_sheets=_gold_row_counts(analytical_sheets),
        gold_rows_postgres=_gold_row_counts(analytical_pg),
        nullable_int_nulls_sheets=dict(audit.snapshots_stats.nullable_int_nulls),
        nullable_int_nulls_postgres=_contar_nulos_nullable_int(df_snapshots_pg),
        dedup_totals_sheets=dedup_sheets,
        dedup_totals_postgres=dedup_pg,
        distinct_events_sheets=_contar_eventos_distintos(analytical_sheets.fato_eventos),
        distinct_events_postgres=_contar_eventos_distintos(analytical_pg.fato_eventos),
        totals_sheets=_extrair_totais(dedup_sheets),
        totals_postgres=_extrair_totais(dedup_pg),
    )


def _comparar_dicionarios_metricas(
    prefix: str,
    sheets_map: Mapping[str, Any],
    postgres_map: Mapping[str, Any],
) -> list[DiffItem]:
    diffs: list[DiffItem] = []
    for key in sorted(set(sheets_map.keys()) | set(postgres_map.keys())):
        val_s = sheets_map.get(key, _MISSING)
        val_p = postgres_map.get(key, _MISSING)
        if type(val_s) is not type(val_p) or val_s != val_p:
            diffs.append(
                DiffItem(
                    path=f"metrics.{prefix}.{key}",
                    sheets_value=val_s,
                    postgres_value=val_p,
                    reason="métrica de reconciliação divergente",
                )
            )
    return diffs


def comparar_metricas_reconciliacao(metrics: ReconciliationMetrics) -> list[DiffItem]:
    """Valida igualdade exata de todas as métricas de reconciliação."""
    diffs: list[DiffItem] = []
    diffs.extend(
        _comparar_dicionarios_metricas(
            "bronze_rows", metrics.bronze_rows_sheets, metrics.bronze_rows_postgres
        )
    )
    diffs.extend(
        _comparar_dicionarios_metricas(
            "gold_rows", metrics.gold_rows_sheets, metrics.gold_rows_postgres
        )
    )
    diffs.extend(
        _comparar_dicionarios_metricas(
            "nullable_int_nulls",
            metrics.nullable_int_nulls_sheets,
            metrics.nullable_int_nulls_postgres,
        )
    )
    diffs.extend(
        _comparar_dicionarios_metricas(
            "dedup_totals", metrics.dedup_totals_sheets, metrics.dedup_totals_postgres
        )
    )
    diffs.extend(
        _comparar_dicionarios_metricas(
            "distinct_events", metrics.distinct_events_sheets, metrics.distinct_events_postgres
        )
    )
    diffs.extend(
        _comparar_dicionarios_metricas("totals", metrics.totals_sheets, metrics.totals_postgres)
    )
    return diffs


def executar_shadow_diff(
    sheets_json_path: str | Path,
    postgres_json_path: str | Path,
    *,
    metrics: ReconciliationMetrics,
    max_diffs: int = 50,
) -> ShadowDiffResult:
    """Executa comparação Golden-File JSON (ignorando generated_at) + métricas."""
    sheets_payload = json.loads(Path(sheets_json_path).read_text(encoding="utf-8"))
    postgres_payload = json.loads(Path(postgres_json_path).read_text(encoding="utf-8"))

    json_diffs, total_json_diffs = comparar_golden_json(
        sheets_payload,
        postgres_payload,
        ignore_root_keys=("generated_at",),
        max_diffs=max_diffs,
    )
    metric_diffs = comparar_metricas_reconciliacao(metrics)
    total_diffs = total_json_diffs + len(metric_diffs)
    truncated = total_json_diffs > len(json_diffs)
    matched = total_diffs == 0
    return ShadowDiffResult(
        matched=matched,
        json_diffs=json_diffs,
        metric_diffs=metric_diffs,
        total_diffs=total_diffs,
        truncated=truncated,
        metrics=metrics,
    )


def formatar_relatorio_markdown(
    *,
    dry_run: bool,
    skip_gold: bool,
    clan_tag: str,
    timezone_name: str,
    migrations_applied: Sequence[str],
    etl_run_id: int | None,
    audit: HistoricalAuditResult,
    shadow_diff: ShadowDiffResult,
) -> str:
    """Gera relatório Markdown objetivo compatível com $GITHUB_STEP_SUMMARY (sem segredos)."""
    if shadow_diff.matched:
        status_titulo = (
            "🧪 DRY-RUN APROVADO — 100% Match"
            if dry_run
            else "✅ APROVADA — 100% Match"
        )
    else:
        status_titulo = "❌ FALHA — Divergências Detectadas"

    datas_validas = [
        d
        for d in (
            audit.dados_stats.min_date,
            audit.snapshots_stats.min_date,
            audit.cla_meta_stats.min_date,
        )
        if d
    ]
    min_global = min(datas_validas) if datas_validas else "—"
    max_global = audit.latest_data_tratada or "—"
    modo_label = "dry-run (sem escrita no PostgreSQL)" if dry_run else "migração real (migration_sheets)"
    migrations_label = ", ".join(migrations_applied) if migrations_applied else ("não executado (dry-run)" if dry_run else "nenhuma pendente")

    linhas: list[str] = [
        f"## Migração Histórica Sheets → PostgreSQL (Neon): {status_titulo}",
        "",
        f"- **CLAN_TAG:** `{clan_tag}`",
        f"- **TIMEZONE:** `{timezone_name}`",
        f"- **Modo:** {modo_label}",
        f"- **skip_gold:** `{skip_gold}`",
        f"- **Período histórico:** `{min_global}` .. `{max_global}`",
        f"- **Migrations aplicadas:** {migrations_label}",
    ]
    if etl_run_id is not None:
        linhas.append(f"- **bronze.etl_runs.run_id:** `{etl_run_id}`")

    linhas.extend(
        [
            "",
            "### 1. Auditoria e Deduplicação Histórica (Sheets)",
            "",
            "| Aba | Linhas Brutas | Inválidas Ignoradas | Duplicatas Encontradas | Duplicatas Resolvidas | Linhas Únicas | Período | Dias Distintos |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
        ]
    )
    for st in (audit.dados_stats, audit.snapshots_stats, audit.cla_meta_stats):
        periodo = f"`{st.min_date}` .. `{st.max_date}`" if st.min_date and st.max_date else "—"
        linhas.append(
            f"| `{st.table_name}` | {st.raw_rows} | {st.invalid_rows_skipped} | "
            f"{st.duplicates_found} | {st.duplicates_resolved} | {st.unique_rows} | "
            f"{periodo} | {st.distinct_dates} |"
        )

    alertas_brancos = [
        f"`{st.table_name}`: {st.non_nullable_int_blanks}"
        for st in (audit.dados_stats, audit.snapshots_stats, audit.cla_meta_stats)
        if st.non_nullable_int_blanks
    ]
    if alertas_brancos:
        linhas.append("")
        linhas.append(
            "> ⚠️ Células vazias detectadas em colunas inteiras `NOT NULL` (coagidas para `0` pelo schema): "
            + "; ".join(alertas_brancos)
        )

    metrics = shadow_diff.metrics
    linhas.extend(
        [
            "",
            "### 2. Preservação de `NULL` (`nullable_int` em `SNAPSHOTS_ENRIQUECIDOS`)",
            "",
            "| Coluna | Nulos (Sheets) | Nulos (PostgreSQL) | Status |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    for col in NULLABLE_INT_SNAPSHOT_COLUMNS:
        ns = metrics.nullable_int_nulls_sheets.get(col, 0)
        np = metrics.nullable_int_nulls_postgres.get(col, 0)
        ok = "OK" if ns == np else "DIVERGENTE"
        linhas.append(f"| `{col}` | {ns} | {np} | {ok} |")

    linhas.extend(
        [
            "",
            "### 3. Reconciliação de Linhas por Tabela",
            "",
            "| Camada | Tabela | Sheets (dedup) | PostgreSQL | Status |",
            "| --- | --- | ---: | ---: | --- |",
        ]
    )
    for tab in (ABA_DADOS, ABA_SNAPSHOTS_ENRIQUECIDOS, ABA_CLA_META_RAW):
        vs = metrics.bronze_rows_sheets.get(tab, 0)
        vp = metrics.bronze_rows_postgres.get(tab, 0)
        linhas.append(f"| bronze | `{tab}` | {vs} | {vp} | {'OK' if vs == vp else 'DIVERGENTE'} |")
    for tab in (ABA_DIM_MEMBROS, ABA_FATO_SEMANAL, ABA_FATO_EVENTOS, ABA_RESUMO_CLA):
        vs = metrics.gold_rows_sheets.get(tab, 0)
        vp = metrics.gold_rows_postgres.get(tab, 0)
        linhas.append(f"| gold | `{tab}` | {vs} | {vp} | {'OK' if vs == vp else 'DIVERGENTE'} |")

    linhas.extend(
        [
            "",
            "### 4. Reconciliação de Métricas e `dedup_totals`",
            "",
            "| Métrica | Sheets | PostgreSQL | Status |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    metricas_principais: list[tuple[str, int, int]] = [
        ("total_donations", metrics.totals_sheets["total_donations"], metrics.totals_postgres["total_donations"]),
        ("total_received", metrics.totals_sheets["total_received"], metrics.totals_postgres["total_received"]),
        ("war_stars", metrics.totals_sheets["war_stars"], metrics.totals_postgres["war_stars"]),
        ("cwl_stars", metrics.totals_sheets["cwl_stars"], metrics.totals_postgres["cwl_stars"]),
        ("total_stars", metrics.totals_sheets["total_stars"], metrics.totals_postgres["total_stars"]),
        ("capital_gold", metrics.totals_sheets["capital_gold"], metrics.totals_postgres["capital_gold"]),
        ("war_attacks", metrics.totals_sheets["war_attacks"], metrics.totals_postgres["war_attacks"]),
        ("cwl_attacks", metrics.totals_sheets["cwl_attacks"], metrics.totals_postgres["cwl_attacks"]),
        ("capital_attacks", metrics.totals_sheets["capital_attacks"], metrics.totals_postgres["capital_attacks"]),
        (
            "clan_games_points_delta",
            metrics.totals_sheets["clan_games_points_delta"],
            metrics.totals_postgres["clan_games_points_delta"],
        ),
    ]
    for label, vs, vp in metricas_principais:
        linhas.append(f"| `{label}` | {vs} | {vp} | {'OK' if vs == vp else 'DIVERGENTE'} |")

    linhas.extend(
        [
            "",
            "#### Eventos Distintos por Tipo",
            "",
            "| Tipo | Sheets | PostgreSQL | Status |",
            "| --- | ---: | ---: | --- |",
        ]
    )
    for key in ("total", *EVENT_TYPES_ORDER):
        vs = metrics.distinct_events_sheets.get(key, 0)
        vp = metrics.distinct_events_postgres.get(key, 0)
        linhas.append(f"| `{key}` | {vs} | {vp} | {'OK' if vs == vp else 'DIVERGENTE'} |")

    linhas.extend(
        [
            "",
            "### 5. Golden-File Shadow Diff (`dashboard_sheets.json` vs `dashboard_postgres.json`)",
            "",
            "- Chave ignorada na raiz: `generated_at`",
            f"- Total de divergências: `{shadow_diff.total_diffs}`",
        ]
    )
    if shadow_diff.matched:
        linhas.append("- Resultado: **100% idêntico** (estrutura, tipos, nulos e métricas).")
    else:
        linhas.extend(
            [
                "",
                "| Caminho | Sheets | PostgreSQL | Motivo |",
                "| --- | --- | --- | --- |",
            ]
        )
        for item in shadow_diff.metric_diffs + shadow_diff.json_diffs:
            linhas.append(
                f"| `{item.path}` | `{_format_diff_value(item.sheets_value)}` | "
                f"`{_format_diff_value(item.postgres_value)}` | {item.reason} |"
            )
        if shadow_diff.truncated:
            linhas.append("")
            linhas.append(
                f"> Lista de divergências JSON truncada; total geral encontrado: `{shadow_diff.total_diffs}`."
            )

    return "\n".join(linhas) + "\n"


def _escrever_summary_file(summary_file: str | Path, conteudo: str) -> None:
    destino = Path(summary_file)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("a", encoding="utf-8") as fh:
        fh.write(conteudo)


def run_migration(
    config: MigrationConfig | None = None,
    *,
    dry_run: bool = False,
    skip_gold: bool = False,
    gc: Any = None,
    conn: Any = None,
    conn_factory: Callable[[str], Any] | None = None,
    summary_file: str | Path | None = None,
) -> MigrationReport:
    """Executa leitura do Sheets, auditoria, carga Neon (ou dry-run) e Shadow Diff."""
    cfg = config or load_migration_config(require_database_url=(not dry_run and conn is None))
    pcfg = cfg.pipeline
    segredos = (cfg.database_url, pcfg.gcp_credentials_json, pcfg.spreadsheet_id)

    client = gc or criar_cliente_gspread(
        gcp_credentials_json=pcfg.gcp_credentials_json,
        gcp_credentials_path=pcfg.gcp_credentials_path,
    )
    planilha = client.open_by_key(pcfg.spreadsheet_id)

    logger.info("Lendo abas brutas do Google Sheets...")
    df_dados_raw, df_snapshots_raw, df_cla_meta_raw = ler_abas_brutas(planilha)

    logger.info("Auditando histórico e aplicando deduplicação determinística...")
    audit = auditar_e_preparar_historico(
        df_dados_raw,
        df_snapshots_raw,
        df_cla_meta_raw,
        clan_tag=pcfg.clan_tag,
    )

    logger.info("Modelando datasets Golden-File diretamente a partir do Sheets...")
    analytical_sheets = modelar_dados_analiticos(
        df_dados_raw,
        df_snapshots_raw,
        df_cla_meta_raw,
        health_config=pcfg.health_score,
        tz=pcfg.tz,
    )

    migrations_applied: list[str] = []
    etl_run_id: int | None = None
    bronze_inserted_flags: dict[str, bool] | None = None
    gold_counts: dict[str, int] | None = None

    with tempfile.TemporaryDirectory(prefix="coc_migration_shadow_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        sheets_json_path = tmp_path / "dashboard_sheets.json"
        postgres_json_path = tmp_path / "dashboard_postgres.json"
        no_badge_path = tmp_path / "no-clan-badge.png"

        exportar_dashboard_json(
            analytical_sheets,
            clan_tag=pcfg.clan_tag,
            health_config=pcfg.health_score,
            output_path=sheets_json_path,
            badge_path=no_badge_path,
            tz=pcfg.tz,
        )

        if dry_run:
            logger.info("Modo --dry-run ativo: simulando round-trip bronze sem gravar no Postgres.")
            df_dados_pg, df_snapshots_pg, df_cla_meta_pg = simular_roundtrip_postgres(
                audit,
                clan_tag=pcfg.clan_tag,
            )
            analytical_pg = modelar_dados_analiticos(
                df_dados_pg,
                df_snapshots_pg,
                df_cla_meta_pg,
                health_config=pcfg.health_score,
                tz=pcfg.tz,
            )
            exportar_dashboard_json(
                analytical_pg,
                clan_tag=pcfg.clan_tag,
                health_config=pcfg.health_score,
                output_path=postgres_json_path,
                badge_path=no_badge_path,
                tz=pcfg.tz,
            )
            metrics = calcular_metricas_reconciliacao(
                audit=audit,
                df_dados_pg=df_dados_pg,
                df_snapshots_pg=df_snapshots_pg,
                df_cla_meta_pg=df_cla_meta_pg,
                analytical_sheets=analytical_sheets,
                analytical_pg=analytical_pg,
            )
            shadow_diff = executar_shadow_diff(
                sheets_json_path,
                postgres_json_path,
                metrics=metrics,
            )
        else:
            if conn is None and not cfg.database_url:
                raise ValueError("Variável obrigatória ausente: DATABASE_URL.")
            deve_fechar_conn = conn is None
            factory = conn_factory or criar_conexao
            db_conn = conn if conn is not None else factory(str(cfg.database_url))
            try:
                logger.info("Aplicando migrations no PostgreSQL...")
                migrations_applied = aplicar_migrations(db_conn)
                if migrations_applied:
                    logger.info("Migrations aplicadas: %s", migrations_applied)
                else:
                    logger.info("Nenhuma migration pendente.")

                etl_run_id = iniciar_etl_run(
                    db_conn,
                    clan_tag=pcfg.clan_tag,
                    mode="migration_sheets",
                    data_tratada=audit.latest_data_tratada or None,
                )
                try:
                    datasets_historico = PipelineDatasets(
                        dados=audit.df_dados,
                        snapshots_enriquecidos=audit.df_snapshots,
                        cla_meta=audit.df_cla_meta,
                        data_coleta=audit.latest_data_coleta,
                        data_tratada=audit.latest_data_tratada,
                    )
                    logger.info("Carregando histórico deduplicado na camada bronze (idempotente)...")
                    bronze_inserted_flags = carregar_datasets_no_postgres(
                        datasets_historico,
                        clan_tag=pcfg.clan_tag,
                        conn=db_conn,
                    )

                    logger.info("Lendo camada bronze de volta do PostgreSQL para Shadow Diff...")
                    df_dados_pg, df_snapshots_pg, df_cla_meta_pg = ler_tabelas_brutas(
                        db_conn,
                        clan_tag=pcfg.clan_tag,
                    )
                    analytical_pg = modelar_dados_analiticos(
                        df_dados_pg,
                        df_snapshots_pg,
                        df_cla_meta_pg,
                        health_config=pcfg.health_score,
                        tz=pcfg.tz,
                    )

                    if skip_gold:
                        logger.info("Flag --skip-gold ativa: pulando materialização da camada gold.")
                        gold_counts = {}
                        rows_gold = 0
                    else:
                        logger.info("Materializando as 4 tabelas da camada gold...")
                        gold_counts = materializar_modelo_analitico_postgres(
                            db_conn,
                            analytical_pg,
                            clan_tag=pcfg.clan_tag,
                        )
                        rows_gold = sum(gold_counts.values())

                    exportar_dashboard_json(
                        analytical_pg,
                        clan_tag=pcfg.clan_tag,
                        health_config=pcfg.health_score,
                        output_path=postgres_json_path,
                        badge_path=no_badge_path,
                        tz=pcfg.tz,
                    )
                    metrics = calcular_metricas_reconciliacao(
                        audit=audit,
                        df_dados_pg=df_dados_pg,
                        df_snapshots_pg=df_snapshots_pg,
                        df_cla_meta_pg=df_cla_meta_pg,
                        analytical_sheets=analytical_sheets,
                        analytical_pg=analytical_pg,
                    )
                    shadow_diff = executar_shadow_diff(
                        sheets_json_path,
                        postgres_json_path,
                        metrics=metrics,
                    )

                    rows_bronze = (
                        len(audit.df_dados) + len(audit.df_snapshots) + len(audit.df_cla_meta)
                    )
                    finalizar_etl_run(
                        db_conn,
                        etl_run_id,
                        status="SUCCESS" if shadow_diff.matched else "FAILED",
                        rows_bronze=rows_bronze,
                        rows_gold=rows_gold,
                        error_message=(
                            None
                            if shadow_diff.matched
                            else f"Shadow Diff falhou com {shadow_diff.total_diffs} divergência(s)."
                        ),
                        data_tratada=audit.latest_data_tratada or None,
                    )
                except Exception as exc:
                    msg_sanitizada = sanitizar_mensagem_erro(str(exc), segredos)
                    try:
                        finalizar_etl_run(
                            db_conn,
                            etl_run_id,
                            status="FAILED",
                            rows_bronze=0,
                            rows_gold=0,
                            error_message=msg_sanitizada,
                            data_tratada=audit.latest_data_tratada or None,
                        )
                    except Exception:
                        logger.warning("Não foi possível atualizar bronze.etl_runs para FAILED.")
                    if msg_sanitizada != str(exc):
                        raise RuntimeError(f"{exc.__class__.__name__}: {msg_sanitizada}") from None
                    raise
            except Exception as exc:
                msg_sanitizada = sanitizar_mensagem_erro(str(exc), segredos)
                if msg_sanitizada != str(exc):
                    raise RuntimeError(f"{exc.__class__.__name__}: {msg_sanitizada}") from None
                raise
            finally:
                if deve_fechar_conn and hasattr(db_conn, "close"):
                    db_conn.close()

    summary_markdown = formatar_relatorio_markdown(
        dry_run=dry_run,
        skip_gold=skip_gold,
        clan_tag=pcfg.clan_tag,
        timezone_name=pcfg.timezone_name,
        migrations_applied=migrations_applied,
        etl_run_id=etl_run_id,
        audit=audit,
        shadow_diff=shadow_diff,
    )
    if summary_file is not None:
        _escrever_summary_file(summary_file, summary_markdown)

    return MigrationReport(
        dry_run=dry_run,
        skip_gold=skip_gold,
        clan_tag=pcfg.clan_tag,
        migrations_applied=migrations_applied,
        etl_run_id=etl_run_id,
        bronze_inserted_flags=bronze_inserted_flags,
        gold_counts=gold_counts,
        audit=audit,
        shadow_diff=shadow_diff,
        summary_markdown=summary_markdown,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Migra o histórico do Google Sheets para PostgreSQL (Neon) "
            "de forma idempotente e valida via Golden-File Shadow Diff."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Valida leitura, auditoria, transformação e Shadow Diff simulado sem gravar no Postgres.",
    )
    parser.add_argument(
        "--skip-gold",
        action="store_true",
        help="Pula a materialização das 4 tabelas da camada gold após carregar a bronze.",
    )
    parser.add_argument(
        "--summary-file",
        default=None,
        help="Caminho opcional (ex.: $GITHUB_STEP_SUMMARY) para gravar o resumo Markdown.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    segredos_env = (
        os.environ.get("DATABASE_URL"),
        os.environ.get("GCP_CREDENTIALS"),
        os.environ.get("SPREADSHEET_ID"),
    )
    try:
        report = run_migration(
            dry_run=args.dry_run,
            skip_gold=args.skip_gold,
            summary_file=args.summary_file,
        )
    except Exception as exc:
        msg = sanitizar_mensagem_erro(f"{exc.__class__.__name__}: {exc}", segredos_env)
        logger.error("Falha na migração: %s", msg)
        if args.summary_file:
            falha_md = (
                "## Migração Histórica Sheets → PostgreSQL (Neon): ❌ ERRO DE EXECUÇÃO\n\n"
                f"- **Erro:** `{msg}`\n"
            )
            try:
                _escrever_summary_file(args.summary_file, falha_md)
            except OSError:
                logger.warning("Não foi possível gravar resumo de erro em summary-file.")
        return 1

    print(report.summary_markdown, end="")
    return 0 if report.shadow_diff.matched else 1


if __name__ == "__main__":
    sys.exit(main())
