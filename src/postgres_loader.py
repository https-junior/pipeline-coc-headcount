"""Camada de persistência PostgreSQL (Neon) para arquitetura Medallion (bronze/silver/gold)."""

from __future__ import annotations

from datetime import date, datetime
import logging
import math
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

import pandas as pd
import psycopg

from src.analytics import AnalyticalDatasets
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
    DIM_MEMBROS_COLUMNS,
    DIM_MEMBROS_COLUMN_TYPES,
    FATO_EVENTOS_COLUMNS,
    FATO_EVENTOS_COLUMN_TYPES,
    FATO_SEMANAL_COLUMNS,
    FATO_SEMANAL_COLUMN_TYPES,
    RESUMO_CLA_COLUMNS,
    RESUMO_CLA_COLUMN_TYPES,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    normalizar_tag,
)
from src.transformer import PipelineDatasets

logger = logging.getLogger(__name__)

_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_BR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})")

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "sql" / "migrations"
ETL_RUN_STATUSES = frozenset({"RUNNING", "SUCCESS", "FAILED"})

# Mapeamentos explícitos 1-a-1 (coluna canônica Python/Sheets -> coluna snake_case Postgres)
DADOS_TO_SQL: dict[str, str] = {
    "NOME": "nome",
    "TAG": "tag",
    "CARGO": "cargo",
    "NÍVEL": "nivel",
    "TROFÉUS": "trofeus",
    "DOAÇÕES": "doacoes",
    "DOAÇÕES_RECEBIDAS": "doacoes_recebidas",
    "TAXA_DOAÇÃO": "taxa_doacao",
    "ATAQUES_GUERRA": "ataques_guerra",
    "ESTRELAS_GUERRA": "estrelas_guerra",
    "DESTRUIÇÃO_GUERRA": "destruicao_guerra",
    "ATAQUES_LIGA": "ataques_liga",
    "ESTRELAS_LIGA": "estrelas_liga",
    "DESTRUIÇÃO_LIGA": "destruicao_liga",
    "ATAQUES_CAPITAL": "ataques_capital",
    "OURO_CAPITAL": "ouro_capital",
    "DATA_COLETA": "data_coleta",
}

SNAPSHOTS_TO_SQL: dict[str, str] = {
    "DATA_COLETA": "data_coleta",
    "DATA_TRATADA": "data_tratada",
    "TAG": "tag",
    "CV": "cv",
    "LIGA_TROFEUS": "liga_trofeus",
    "RANK_CLA": "rank_cla",
    "GUERRA_ESTADO": "guerra_estado",
    "GUERRA_END_TIME": "guerra_end_time",
    "ESCALADO_GUERRA": "escalado_guerra",
    "GUERRA_LIMITE_ATAQUES": "guerra_limite_ataques",
    "LIGA_TEMPORADA": "liga_temporada",
    "LIGA_DIAS_ESCALADO": "liga_dias_escalado",
    "CAPITAL_START_TIME": "capital_start_time",
    "CAPITAL_ESTADO": "capital_estado",
    "CAPITAL_LIMITE_ATAQUES": "capital_limite_ataques",
    "ESCUDO_GUERRA": "escudo_guerra",
    "ESTRELAS_GUERRA_TOTAL": "estrelas_guerra_total",
    "CONTRIBUICAO_CAPITAL_TOTAL": "contribuicao_capital_total",
    "PONTOS_JOGOS_CLA": "pontos_jogos_cla",
}

CLA_META_TO_SQL: dict[str, str] = {
    "DATA_COLETA": "data_coleta",
    "DATA_TRATADA": "data_tratada",
    "CLAN_TAG": "clan_tag",
    "CLAN_NOME": "clan_nome",
    "CLAN_LEVEL": "clan_level",
    "CLAN_POINTS": "clan_points",
    "CLAN_CAPITAL_POINTS": "clan_capital_points",
    "WAR_WIN_STREAK": "war_win_streak",
    "WAR_LEAGUE": "war_league",
    "QTD_MEMBROS": "qtd_membros",
}

DIM_MEMBROS_TO_SQL: dict[str, str] = {
    "TAG": "tag",
    "NOME_ATUAL": "nome_atual",
    "CARGO_ATUAL": "cargo_atual",
    "NIVEL_ATUAL": "nivel_atual",
    "TROFEUS_ATUAIS": "trofeus_atuais",
    "CV_ATUAL": "cv_atual",
    "LIGA_TROFEUS_ATUAL": "liga_trofeus_atual",
    "ESCUDO_GUERRA": "escudo_guerra",
    "STATUS": "status",
    "DATA_ENTRADA": "data_entrada",
    "DATA_ULTIMA_PRESENCA": "data_ultima_presenca",
    "DIAS_NO_CLA_TOTAL": "dias_no_cla_total",
    "DIAS_CONSECUTIVOS_ATUAIS": "dias_consecutivos_atuais",
    "QTD_RETORNOS": "qtd_retornos",
    "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR": "semanas_seguidas_sem_contribuir",
    "HEALTH_SCORE_ATUAL": "health_score_atual",
    "TEMPORADA_DOACAO_ATUAL": "temporada_doacao_atual",
    "DOACOES_TEMPORADA_ATUAL": "doacoes_temporada_atual",
    "RECEBIDAS_TEMPORADA_ATUAL": "recebidas_temporada_atual",
    "TAXA_DOACAO_TEMPORADA_ATUAL": "taxa_doacao_temporada_atual",
}

FATO_SEMANAL_TO_SQL: dict[str, str] = {
    "SEMANA_ISO": "semana_iso",
    "INICIO_SEMANA": "inicio_semana",
    "FIM_SEMANA": "fim_semana",
    "TAG": "tag",
    "NOME": "nome",
    "CARGO": "cargo",
    "DIAS_PRESENTES_SEMANA": "dias_presentes_semana",
    "DOACOES_SEMANA": "doacoes_semana",
    "DOACOES_RECEBIDAS_SEMANA": "doacoes_recebidas_semana",
    "GUERRAS_ESCALADO": "guerras_escalado",
    "ATAQUES_GUERRA": "ataques_guerra",
    "GUERRA_ATAQUES_POSSIVEIS": "guerra_ataques_possiveis",
    "ESTRELAS_GUERRA": "estrelas_guerra",
    "DESTRUICAO_GUERRA": "destruicao_guerra",
    "APROVEITAMENTO_GUERRA_PCT": "aproveitamento_guerra_pct",
    "ATAQUES_LIGA": "ataques_liga",
    "LIGA_ATAQUES_POSSIVEIS": "liga_ataques_possiveis",
    "ESTRELAS_LIGA": "estrelas_liga",
    "DESTRUICAO_LIGA": "destruicao_liga",
    "APROVEITAMENTO_LIGA_PCT": "aproveitamento_liga_pct",
    "ATAQUES_CAPITAL": "ataques_capital",
    "CAPITAL_ATAQUES_POSSIVEIS": "capital_ataques_possiveis",
    "OURO_CAPITAL": "ouro_capital",
    "APROVEITAMENTO_CAPITAL_PCT": "aproveitamento_capital_pct",
    "ATIVO_GUERRA": "ativo_guerra",
    "ATIVO_LIGA": "ativo_liga",
    "ATIVO_CAPITAL": "ativo_capital",
    "ATIVO_DOACAO": "ativo_doacao",
    "ATIVO_GERAL": "ativo_geral",
    "META_DOACOES_SEMANA": "meta_doacoes_semana",
    "LIMIAR_ATIVO_DOACAO_SEMANA": "limiar_ativo_doacao_semana",
    "HEALTH_SCORE_SEMANAL": "health_score_semanal",
}

FATO_EVENTOS_TO_SQL: dict[str, str] = {
    "TIPO_EVENTO": "tipo_evento",
    "EVENTO_ID": "evento_id",
    "DATA_INICIO": "data_inicio",
    "DATA_FIM": "data_fim",
    "SEMANA_ISO": "semana_iso",
    "TAG": "tag",
    "NOME": "nome",
    "ESCALADO": "escalado",
    "ATAQUES": "ataques",
    "LIMITE_ATAQUES": "limite_ataques",
    "APROVEITAMENTO_PCT": "aproveitamento_pct",
    "ESTRELAS": "estrelas",
    "DESTRUICAO": "destruicao",
    "OURO_CAPITAL": "ouro_capital",
    "DOACOES": "doacoes",
    "DOACOES_RECEBIDAS": "doacoes_recebidas",
    "PONTOS_JOGOS_CLA": "pontos_jogos_cla",
    "ORIGEM_ID": "origem_id",
}

RESUMO_CLA_TO_SQL: dict[str, str] = {
    "DATA_TRATADA": "data_tratada",
    "SEMANA_ISO": "semana_iso",
    "INICIO_SEMANA": "inicio_semana",
    "HEADCOUNT": "headcount",
    "ENTRADAS": "entradas",
    "SAIDAS": "saidas",
    "TURNOVER_PCT": "turnover_pct",
    "MEMBROS_ATIVOS_SEMANA": "membros_ativos_semana",
    "PCT_ATIVOS_SEMANA": "pct_ativos_semana",
    "HEALTH_SCORE_MEDIO_SEMANA": "health_score_medio_semana",
    "TEMPORADA_DOACAO": "temporada_doacao",
    "DOACOES_DIA_DELTA": "doacoes_dia_delta",
    "DOACOES_TEMPORADA_ACUM": "doacoes_temporada_acum",
    "GUERRA_ATIVA": "guerra_ativa",
    "LIGA_ATIVA": "liga_ativa",
    "CLAN_LEVEL": "clan_level",
    "CLAN_POINTS": "clan_points",
    "CLAN_CAPITAL_POINTS": "clan_capital_points",
    "WAR_WIN_STREAK": "war_win_streak",
    "WAR_LEAGUE": "war_league",
    "TROFEUS_MEDIOS": "trofeus_medios",
}

# Tipos efetivos de coluna para persistência no Postgres (datas viram DATE nativo)
_SNAPSHOTS_PG_TYPES: dict[str, str] = {
    **SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    "DATA_TRATADA": "date",
}
_CLA_META_PG_TYPES: dict[str, str] = {
    **CLA_META_RAW_COLUMN_TYPES,
    "DATA_TRATADA": "date",
}
_DIM_MEMBROS_PG_TYPES: dict[str, str] = {
    **DIM_MEMBROS_COLUMN_TYPES,
    "DATA_ENTRADA": "date",
    "DATA_ULTIMA_PRESENCA": "date",
}
_FATO_SEMANAL_PG_TYPES: dict[str, str] = {
    **FATO_SEMANAL_COLUMN_TYPES,
    "INICIO_SEMANA": "date",
    "FIM_SEMANA": "date",
}
_FATO_EVENTOS_PG_TYPES: dict[str, str] = {
    **FATO_EVENTOS_COLUMN_TYPES,
    "DATA_INICIO": "date",
    "DATA_FIM": "date",
}
_RESUMO_CLA_PG_TYPES: dict[str, str] = {
    **RESUMO_CLA_COLUMN_TYPES,
    "DATA_TRATADA": "date",
    "INICIO_SEMANA": "date",
}


class SchemaValidationError(ValueError):
    """Lançada quando as colunas de um DataFrame divergem do esquema canônico esperado."""


def _is_missing(valor: Any) -> bool:
    if valor is None:
        return True
    try:
        return bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False


def _limpar_numero_str(texto: str) -> str:
    limpo = texto.strip().replace("\u00a0", "").replace(" ", "")
    if not limpo:
        return ""
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    return limpo


def extrair_data_iso(valor: Any) -> str | None:
    """Extrai e valida data YYYY-MM-DD de date, datetime ou string ISO / DD/MM/YYYY."""
    if _is_missing(valor) or isinstance(valor, bool):
        return None
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()

    texto = str(valor).strip()
    if not texto:
        return None

    candidato: str | None = None
    match_iso = _ISO_DATE_RE.match(texto)
    if match_iso:
        candidato = match_iso.group(1)
    else:
        match_br = _BR_DATE_RE.match(texto)
        if match_br:
            dia, mes, ano = match_br.groups()
            candidato = f"{ano}-{mes}-{dia}"

    if candidato is None:
        return None
    try:
        return date.fromisoformat(candidato).isoformat()
    except ValueError:
        return None


def extrair_data_tratada(valor: Any, *, fallback: date | str | None = None) -> date:
    """Converte valor (ou fallback) em datetime.date, validando o calendário."""
    iso = extrair_data_iso(valor)
    if iso is not None:
        return date.fromisoformat(iso)
    if fallback is not None:
        iso_fb = extrair_data_iso(fallback)
        if iso_fb is not None:
            return date.fromisoformat(iso_fb)
    raise ValueError(
        "Não foi possível extrair uma data válida (YYYY-MM-DD ou DD/MM/YYYY)."
    )


def converter_valor_pg(valor: Any, tipo: str) -> Any:
    """Converte um valor de DataFrame para tipo nativo Python compatível com psycopg v3."""
    missing = _is_missing(valor)

    if tipo == "int":
        if missing or isinstance(valor, bool):
            return 0
        if isinstance(valor, int):
            return int(valor)
        if isinstance(valor, float):
            return 0 if not math.isfinite(valor) else int(round(valor))
        limpo = _limpar_numero_str(str(valor))
        if not limpo:
            return 0
        num = float(limpo)
        return 0 if not math.isfinite(num) else int(round(num))

    if tipo == "nullable_int":
        if missing or isinstance(valor, bool):
            return None
        if isinstance(valor, int):
            return int(valor)
        if isinstance(valor, float):
            return None if not math.isfinite(valor) else int(round(valor))
        limpo = _limpar_numero_str(str(valor))
        if not limpo:
            return None
        num = float(limpo)
        return None if not math.isfinite(num) else int(round(num))

    if tipo == "float":
        if missing or isinstance(valor, bool):
            return 0.0
        if isinstance(valor, (int, float)):
            num = float(valor)
            return 0.0 if not math.isfinite(num) else num
        limpo = _limpar_numero_str(str(valor))
        if not limpo:
            return 0.0
        num = float(limpo)
        return 0.0 if not math.isfinite(num) else num

    if tipo == "nullable_float":
        if missing or isinstance(valor, bool):
            return None
        if isinstance(valor, (int, float)):
            num = float(valor)
            return None if not math.isfinite(num) else num
        limpo = _limpar_numero_str(str(valor))
        if not limpo:
            return None
        num = float(limpo)
        return None if not math.isfinite(num) else num

    if tipo == "str":
        if missing:
            return ""
        return str(valor)

    if tipo == "date":
        return extrair_data_tratada(valor)

    raise ValueError(f"Tipo de coluna não suportado: {tipo}")


def _validar_colunas(
    df: pd.DataFrame,
    expected_columns: Sequence[str],
    nome_tabela: str,
) -> None:
    esperado = list(expected_columns)
    encontrado = df.columns.tolist()
    if encontrado != esperado:
        raise SchemaValidationError(
            f"Colunas do DataFrame divergentes para '{nome_tabela}'. "
            f"Esperado: {esperado}. Encontrado: {encontrado}."
        )


def _validar_status_etl(status: str) -> str:
    norm = str(status or "").strip().upper()
    if norm not in ETL_RUN_STATUSES:
        raise ValueError(
            f"Status de execução ETL inválido: '{status}'. "
            f"Valores aceitos: {sorted(ETL_RUN_STATUSES)}."
        )
    return norm


def _validar_mode_etl(mode: str) -> str:
    limpo = str(mode or "").strip()
    if not limpo:
        raise ValueError("Campo 'mode' da execução ETL não pode ser vazio.")
    return limpo


def _sql_insert(
    tabela: str,
    sql_columns: Sequence[str],
    *,
    conflict_columns: Sequence[str] | None = None,
) -> str:
    cols = ", ".join(sql_columns)
    placeholders = ", ".join(["%s"] * len(sql_columns))
    sql = f"INSERT INTO {tabela} ({cols}) VALUES ({placeholders})"
    if conflict_columns is not None:
        conflito = ", ".join(conflict_columns)
        sql += f" ON CONFLICT ({conflito}) DO NOTHING"
    return sql


def _preparar_linhas_dados(
    df: pd.DataFrame,
    *,
    clan_tag_norm: str,
    fallback_data_tratada: str | date | None,
) -> list[tuple[Any, ...]]:
    _validar_colunas(df, DADOS_COLUMNS, "bronze.raw_member_daily")
    linhas: list[tuple[Any, ...]] = []
    idx_data_coleta = DADOS_COLUMNS.index("DATA_COLETA")
    idx_tag = DADOS_COLUMNS.index("TAG")

    for raw_row in df.itertuples(index=False, name=None):
        data_tratada = extrair_data_tratada(
            raw_row[idx_data_coleta],
            fallback=fallback_data_tratada,
        )
        valores: list[Any] = [clan_tag_norm, data_tratada]
        for idx, (col, val) in enumerate(zip(DADOS_COLUMNS, raw_row)):
            if idx == idx_tag:
                valores.append(normalizar_tag(str(val)))
            else:
                valores.append(converter_valor_pg(val, DADOS_COLUMN_TYPES[col]))
        linhas.append(tuple(valores))
    return linhas


def _preparar_linhas_snapshots(
    df: pd.DataFrame,
    *,
    clan_tag_norm: str,
    fallback_data_tratada: str | date | None,
) -> list[tuple[Any, ...]]:
    _validar_colunas(df, SNAPSHOTS_ENRIQUECIDOS_COLUMNS, "bronze.raw_member_snapshot")
    linhas: list[tuple[Any, ...]] = []
    idx_data_coleta = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("DATA_COLETA")
    idx_data_tratada = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("DATA_TRATADA")
    idx_tag = SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("TAG")

    for raw_row in df.itertuples(index=False, name=None):
        data_fallback = extrair_data_iso(raw_row[idx_data_coleta]) or fallback_data_tratada
        data_tratada = extrair_data_tratada(
            raw_row[idx_data_tratada],
            fallback=data_fallback,
        )
        valores: list[Any] = [clan_tag_norm]
        for idx, (col, val) in enumerate(zip(SNAPSHOTS_ENRIQUECIDOS_COLUMNS, raw_row)):
            if idx == idx_data_tratada:
                valores.append(data_tratada)
            elif idx == idx_tag:
                valores.append(normalizar_tag(str(val)))
            else:
                valores.append(converter_valor_pg(val, _SNAPSHOTS_PG_TYPES[col]))
        linhas.append(tuple(valores))
    return linhas


def _preparar_linhas_cla_meta(
    df: pd.DataFrame,
    *,
    clan_tag_norm: str,
    fallback_data_tratada: str | date | None,
) -> list[tuple[Any, ...]]:
    _validar_colunas(df, CLA_META_RAW_COLUMNS, "bronze.raw_clan_meta")
    linhas: list[tuple[Any, ...]] = []
    idx_data_coleta = CLA_META_RAW_COLUMNS.index("DATA_COLETA")
    idx_data_tratada = CLA_META_RAW_COLUMNS.index("DATA_TRATADA")
    idx_clan_tag = CLA_META_RAW_COLUMNS.index("CLAN_TAG")

    for raw_row in df.itertuples(index=False, name=None):
        raw_ctag = "" if _is_missing(raw_row[idx_clan_tag]) else str(raw_row[idx_clan_tag]).strip()
        if raw_ctag:
            ctag_linha = normalizar_tag(raw_ctag)
            if ctag_linha != clan_tag_norm:
                raise ValueError(
                    f"CLAN_TAG divergente em CLA_META_RAW: esperado '{clan_tag_norm}', "
                    f"encontrado '{ctag_linha}'."
                )
        data_fallback = extrair_data_iso(raw_row[idx_data_coleta]) or fallback_data_tratada
        data_tratada = extrair_data_tratada(
            raw_row[idx_data_tratada],
            fallback=data_fallback,
        )
        valores: list[Any] = []
        for idx, (col, val) in enumerate(zip(CLA_META_RAW_COLUMNS, raw_row)):
            if idx == idx_data_tratada:
                valores.append(data_tratada)
            elif idx == idx_clan_tag:
                valores.append(clan_tag_norm)
            else:
                valores.append(converter_valor_pg(val, _CLA_META_PG_TYPES[col]))
        linhas.append(tuple(valores))
    return linhas


def _preparar_linhas_gold(
    df: pd.DataFrame,
    *,
    clan_tag_norm: str,
    nome_tabela: str,
    columns: Sequence[str],
    pg_types: Mapping[str, str],
) -> list[tuple[Any, ...]]:
    _validar_colunas(df, columns, nome_tabela)
    idx_tag = list(columns).index("TAG") if "TAG" in columns else None
    linhas: list[tuple[Any, ...]] = []
    for raw_row in df.itertuples(index=False, name=None):
        valores: list[Any] = [clan_tag_norm]
        for idx, (col, val) in enumerate(zip(columns, raw_row)):
            if idx_tag is not None and idx == idx_tag:
                valores.append(normalizar_tag(str(val)))
            else:
                valores.append(converter_valor_pg(val, pg_types[col]))
        linhas.append(tuple(valores))
    return linhas


def _executar_insert_idempotente(
    cur: Any,
    sql: str,
    linhas: Sequence[tuple[Any, ...]],
) -> bool:
    if not linhas:
        return False
    cur.executemany(sql, linhas)
    rowcount = getattr(cur, "rowcount", 0)
    return bool(rowcount is not None and rowcount > 0)


def _construir_df_leitura(
    rows: Sequence[Sequence[Any]],
    columns: Sequence[str],
    column_types: Mapping[str, str],
) -> pd.DataFrame:
    col_list = list(columns)
    if not rows:
        data: dict[str, pd.Series] = {}
        for col in col_list:
            tipo = column_types[col]
            if tipo == "int":
                data[col] = pd.Series(dtype="int64")
            elif tipo == "nullable_int":
                data[col] = pd.Series(pd.array([], dtype="Int64"))
            elif tipo == "float":
                data[col] = pd.Series(dtype="float64")
            elif tipo == "nullable_float":
                data[col] = pd.Series(pd.array([], dtype="Float64"))
            else:
                data[col] = pd.Series(dtype="object")
        return pd.DataFrame(data, columns=col_list)

    col_values: dict[str, list[Any]] = {col: [] for col in col_list}
    for row in rows:
        for col, val in zip(col_list, row):
            tipo = column_types[col]
            if isinstance(val, datetime):
                col_values[col].append(val.date().isoformat())
            elif isinstance(val, date):
                col_values[col].append(val.isoformat())
            elif tipo == "int":
                col_values[col].append(0 if _is_missing(val) else int(val))
            elif tipo == "nullable_int":
                col_values[col].append(None if _is_missing(val) else int(val))
            elif tipo == "float":
                col_values[col].append(0.0 if _is_missing(val) else float(val))
            elif tipo == "nullable_float":
                col_values[col].append(None if _is_missing(val) else float(val))
            elif tipo == "str":
                col_values[col].append("" if _is_missing(val) else str(val))
            else:
                raise ValueError(f"Tipo de coluna não suportado: {tipo}")

    data_typed: dict[str, Any] = {}
    for col in col_list:
        tipo = column_types[col]
        vals = col_values[col]
        if tipo == "int":
            data_typed[col] = pd.Series(vals, dtype="int64")
        elif tipo == "nullable_int":
            data_typed[col] = pd.array(vals, dtype="Int64")
        elif tipo == "float":
            data_typed[col] = pd.Series(vals, dtype="float64")
        elif tipo == "nullable_float":
            data_typed[col] = pd.array(vals, dtype="Float64")
        else:
            data_typed[col] = pd.Series(vals, dtype="object")

    return pd.DataFrame(data_typed, columns=col_list)


def criar_conexao(database_url: str, **kwargs: Any) -> psycopg.Connection[Any]:
    """Abre conexão psycopg v3 com prepare_threshold=None (compatível com pooler Neon/PgBouncer)."""
    if not isinstance(database_url, str) or not database_url.strip():
        raise ValueError(
            "Variável DATABASE_URL ausente ou vazia. Informe a string de conexão PostgreSQL."
        )
    if "prepare_threshold" in kwargs:
        if kwargs["prepare_threshold"] is not None:
            raise ValueError(
                "prepare_threshold deve ser None para compatibilidade com PgBouncer/pooler Neon."
            )
        kwargs.pop("prepare_threshold")
    return psycopg.connect(database_url.strip(), prepare_threshold=None, **kwargs)


def aplicar_migrations(
    conn: Any,
    migrations_dir: str | Path | None = None,
) -> list[str]:
    """Aplica arquivos sql/migrations/*.sql em ordem, de forma idempotente e transacional."""
    diretorio = Path(migrations_dir) if migrations_dir is not None else DEFAULT_MIGRATIONS_DIR
    if not diretorio.is_dir():
        raise FileNotFoundError(f"Diretório de migrations não encontrado: '{diretorio}'.")

    arquivos = sorted(diretorio.glob("*.sql"))

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS public.schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            cur.execute("SELECT version FROM public.schema_migrations ORDER BY version")
            aplicadas = {str(row[0]) for row in cur.fetchall()}

    novas_aplicadas: list[str] = []
    for arquivo in arquivos:
        versao = arquivo.name
        if versao in aplicadas:
            logger.debug("Migration '%s' já aplicada; pulando.", versao)
            continue
        sql_text = arquivo.read_text(encoding="utf-8")
        logger.info("Aplicando migration '%s'...", versao)
        with conn.transaction():
            with conn.cursor() as cur:
                if sql_text.strip():
                    cur.execute(sql_text)
                cur.execute(
                    "INSERT INTO public.schema_migrations (version) VALUES (%s)",
                    (versao,),
                )
        novas_aplicadas.append(versao)
        logger.info("Migration '%s' aplicada com sucesso.", versao)

    return novas_aplicadas


def carregar_datasets_no_postgres(
    datasets: PipelineDatasets,
    *,
    clan_tag: str,
    conn: Any,
) -> dict[str, bool]:
    """Carrega raw_member_daily, raw_member_snapshot e raw_clan_meta em transação única idempotente."""
    clan_tag_norm = normalizar_tag(clan_tag)
    fallback_dt = datasets.data_tratada

    linhas_dados = _preparar_linhas_dados(
        datasets.dados,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )
    linhas_snapshots = _preparar_linhas_snapshots(
        datasets.snapshots_enriquecidos,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )
    linhas_cla_meta = _preparar_linhas_cla_meta(
        datasets.cla_meta,
        clan_tag_norm=clan_tag_norm,
        fallback_data_tratada=fallback_dt,
    )

    sql_dados = _sql_insert(
        "bronze.raw_member_daily",
        ["clan_tag", "data_tratada"] + [DADOS_TO_SQL[c] for c in DADOS_COLUMNS],
        conflict_columns=("clan_tag", "data_tratada", "tag"),
    )
    sql_snapshots = _sql_insert(
        "bronze.raw_member_snapshot",
        ["clan_tag"] + [SNAPSHOTS_TO_SQL[c] for c in SNAPSHOTS_ENRIQUECIDOS_COLUMNS],
        conflict_columns=("clan_tag", "data_tratada", "tag"),
    )
    sql_cla_meta = _sql_insert(
        "bronze.raw_clan_meta",
        [CLA_META_TO_SQL[c] for c in CLA_META_RAW_COLUMNS],
        conflict_columns=("clan_tag", "data_tratada"),
    )

    with conn.transaction():
        with conn.cursor() as cur:
            inseriu_dados = _executar_insert_idempotente(cur, sql_dados, linhas_dados)
            inseriu_snapshots = _executar_insert_idempotente(cur, sql_snapshots, linhas_snapshots)
            inseriu_meta = _executar_insert_idempotente(cur, sql_cla_meta, linhas_cla_meta)

    resultado = {
        ABA_DADOS: inseriu_dados,
        ABA_SNAPSHOTS_ENRIQUECIDOS: inseriu_snapshots,
        ABA_CLA_META_RAW: inseriu_meta,
    }
    logger.info("Carga bronze no PostgreSQL concluída para %s: %s", clan_tag_norm, resultado)
    return resultado


def ler_tabelas_brutas(
    conn: Any,
    *,
    clan_tag: str,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Lê bronze do PostgreSQL retornando DataFrames compatíveis com src/analytics.py."""
    clan_tag_norm = normalizar_tag(clan_tag)

    dados_select_cols = [
        (
            "CASE WHEN data_coleta <> '' THEN data_coleta "
            "ELSE to_char(data_tratada, 'YYYY-MM-DD') END AS data_coleta"
            if col == "DATA_COLETA"
            else DADOS_TO_SQL[col]
        )
        for col in DADOS_COLUMNS
    ]
    snaps_select_cols = [SNAPSHOTS_TO_SQL[col] for col in SNAPSHOTS_ENRIQUECIDOS_COLUMNS]
    meta_select_cols = [CLA_META_TO_SQL[col] for col in CLA_META_RAW_COLUMNS]

    sql_dados = (
        f"SELECT {', '.join(dados_select_cols)} "
        "FROM bronze.raw_member_daily "
        "WHERE clan_tag = %s "
        "ORDER BY data_tratada ASC, data_coleta ASC, tag ASC"
    )
    sql_snaps = (
        f"SELECT {', '.join(snaps_select_cols)} "
        "FROM bronze.raw_member_snapshot "
        "WHERE clan_tag = %s "
        "ORDER BY data_tratada ASC, data_coleta ASC, tag ASC"
    )
    sql_meta = (
        f"SELECT {', '.join(meta_select_cols)} "
        "FROM bronze.raw_clan_meta "
        "WHERE clan_tag = %s "
        "ORDER BY data_tratada ASC, data_coleta ASC"
    )

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(sql_dados, (clan_tag_norm,))
            rows_dados = cur.fetchall()
            cur.execute(sql_snaps, (clan_tag_norm,))
            rows_snaps = cur.fetchall()
            cur.execute(sql_meta, (clan_tag_norm,))
            rows_meta = cur.fetchall()

    df_dados = _construir_df_leitura(rows_dados, DADOS_COLUMNS, DADOS_COLUMN_TYPES)
    df_snaps = _construir_df_leitura(
        rows_snaps,
        SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
        SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
    )
    df_meta = _construir_df_leitura(rows_meta, CLA_META_RAW_COLUMNS, CLA_META_RAW_COLUMN_TYPES)
    return df_dados, df_snaps, df_meta


def materializar_modelo_analitico_postgres(
    conn: Any,
    analytical: AnalyticalDatasets,
    *,
    clan_tag: str,
) -> dict[str, int]:
    """Substitui atomicamente as 4 tabelas gold do clan_tag em uma única transação."""
    clan_tag_norm = normalizar_tag(clan_tag)

    linhas_dim = _preparar_linhas_gold(
        analytical.dim_membros,
        clan_tag_norm=clan_tag_norm,
        nome_tabela="gold.dim_membros",
        columns=DIM_MEMBROS_COLUMNS,
        pg_types=_DIM_MEMBROS_PG_TYPES,
    )
    linhas_semanal = _preparar_linhas_gold(
        analytical.fato_semanal,
        clan_tag_norm=clan_tag_norm,
        nome_tabela="gold.fato_semanal",
        columns=FATO_SEMANAL_COLUMNS,
        pg_types=_FATO_SEMANAL_PG_TYPES,
    )
    linhas_eventos = _preparar_linhas_gold(
        analytical.fato_eventos,
        clan_tag_norm=clan_tag_norm,
        nome_tabela="gold.fato_eventos",
        columns=FATO_EVENTOS_COLUMNS,
        pg_types=_FATO_EVENTOS_PG_TYPES,
    )
    linhas_resumo = _preparar_linhas_gold(
        analytical.resumo_cla,
        clan_tag_norm=clan_tag_norm,
        nome_tabela="gold.resumo_cla",
        columns=RESUMO_CLA_COLUMNS,
        pg_types=_RESUMO_CLA_PG_TYPES,
    )

    sql_dim = _sql_insert(
        "gold.dim_membros",
        ["clan_tag"] + [DIM_MEMBROS_TO_SQL[c] for c in DIM_MEMBROS_COLUMNS],
    )
    sql_semanal = _sql_insert(
        "gold.fato_semanal",
        ["clan_tag"] + [FATO_SEMANAL_TO_SQL[c] for c in FATO_SEMANAL_COLUMNS],
    )
    sql_eventos = _sql_insert(
        "gold.fato_eventos",
        ["clan_tag"] + [FATO_EVENTOS_TO_SQL[c] for c in FATO_EVENTOS_COLUMNS],
    )
    sql_resumo = _sql_insert(
        "gold.resumo_cla",
        ["clan_tag"] + [RESUMO_CLA_TO_SQL[c] for c in RESUMO_CLA_COLUMNS],
    )

    with conn.transaction():
        with conn.cursor() as cur:
            # DELETE respeitando FKs: filhos antes do pai (gold.dim_membros)
            cur.execute("DELETE FROM gold.fato_eventos WHERE clan_tag = %s", (clan_tag_norm,))
            cur.execute("DELETE FROM gold.fato_semanal WHERE clan_tag = %s", (clan_tag_norm,))
            cur.execute("DELETE FROM gold.dim_membros WHERE clan_tag = %s", (clan_tag_norm,))
            cur.execute("DELETE FROM gold.resumo_cla WHERE clan_tag = %s", (clan_tag_norm,))

            # Bulk INSERT na ordem pai -> filhos
            if linhas_dim:
                cur.executemany(sql_dim, linhas_dim)
            if linhas_semanal:
                cur.executemany(sql_semanal, linhas_semanal)
            if linhas_eventos:
                cur.executemany(sql_eventos, linhas_eventos)
            if linhas_resumo:
                cur.executemany(sql_resumo, linhas_resumo)

    contagens = {
        ABA_DIM_MEMBROS: len(linhas_dim),
        ABA_FATO_SEMANAL: len(linhas_semanal),
        ABA_FATO_EVENTOS: len(linhas_eventos),
        ABA_RESUMO_CLA: len(linhas_resumo),
    }
    logger.info("Camada gold materializada para %s: %s", clan_tag_norm, contagens)
    return contagens


def iniciar_etl_run(
    conn: Any,
    *,
    clan_tag: str,
    mode: str,
    data_tratada: date | str | None = None,
) -> int:
    """Abre um registro de execução com status RUNNING em bronze.etl_runs e retorna run_id."""
    clan_tag_norm = normalizar_tag(clan_tag)
    mode_norm = _validar_mode_etl(mode)
    data_ref = extrair_data_tratada(data_tratada) if data_tratada is not None else None

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bronze.etl_runs (clan_tag, data_tratada, mode, status)
                VALUES (%s, %s, %s, 'RUNNING')
                RETURNING run_id
                """,
                (clan_tag_norm, data_ref, mode_norm),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("Falha ao obter run_id ao registrar início em bronze.etl_runs.")
    return int(row[0])


def finalizar_etl_run(
    conn: Any,
    run_id: int,
    *,
    status: str,
    rows_bronze: int = 0,
    rows_gold: int = 0,
    error_message: str | None = None,
    data_tratada: date | str | None = None,
) -> None:
    """Atualiza um registro existente em bronze.etl_runs com status final e contagens."""
    status_norm = _validar_status_etl(status)
    data_ref = extrair_data_tratada(data_tratada) if data_tratada is not None else None

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE bronze.etl_runs
                SET status = %s,
                    rows_bronze = %s,
                    rows_gold = %s,
                    error_message = %s,
                    data_tratada = COALESCE(%s, data_tratada),
                    finished_at = now()
                WHERE run_id = %s
                """,
                (
                    status_norm,
                    int(rows_bronze),
                    int(rows_gold),
                    error_message,
                    data_ref,
                    int(run_id),
                ),
            )


def registrar_etl_run(
    conn: Any,
    *,
    clan_tag: str,
    mode: str,
    status: str,
    data_tratada: date | str | None = None,
    rows_bronze: int = 0,
    rows_gold: int = 0,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    error_message: str | None = None,
) -> int:
    """Insere um registro completo de execução em bronze.etl_runs e retorna run_id."""
    clan_tag_norm = normalizar_tag(clan_tag)
    mode_norm = _validar_mode_etl(mode)
    status_norm = _validar_status_etl(status)
    data_ref = extrair_data_tratada(data_tratada) if data_tratada is not None else None

    with conn.transaction():
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO bronze.etl_runs (
                    clan_tag,
                    data_tratada,
                    mode,
                    status,
                    rows_bronze,
                    rows_gold,
                    started_at,
                    finished_at,
                    error_message
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    COALESCE(%s, now()),
                    %s,
                    %s
                )
                RETURNING run_id
                """,
                (
                    clan_tag_norm,
                    data_ref,
                    mode_norm,
                    status_norm,
                    int(rows_bronze),
                    int(rows_gold),
                    started_at,
                    finished_at,
                    error_message,
                ),
            )
            row = cur.fetchone()
    if row is None:
        raise RuntimeError("Falha ao obter run_id ao registrar execução em bronze.etl_runs.")
    return int(row[0])
