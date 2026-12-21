"""Carga segura e idempotente no Google Sheets com validação de cabeçalhos."""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Mapping

import gspread
import pandas as pd

from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    CLA_META_RAW_COLUMNS,
    CLA_META_RAW_COLUMN_TYPES,
    DADOS_COLUMNS,
    DADOS_COLUMN_TYPES,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
)
from src.transformer import PipelineDatasets, dataframe_to_rows

logger = logging.getLogger(__name__)

_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_BR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})")


class HeaderValidationError(ValueError):
    """Lançada quando os cabeçalhos do DataFrame ou da aba não conferem com o esperado."""


def criar_cliente_gspread(
    gcp_credentials_json: str | None = None,
    gcp_credentials_path: str | None = None,
) -> gspread.Client:
    """Autentica no Google Sheets em memória via GCP_CREDENTIALS (fallback local para dev)."""
    if gcp_credentials_json and gcp_credentials_json.strip():
        try:
            credenciais = json.loads(gcp_credentials_json)
        except json.JSONDecodeError as exc:
            raise ValueError("GCP_CREDENTIALS contém JSON inválido.") from exc
        if not isinstance(credenciais, dict):
            raise ValueError("GCP_CREDENTIALS deve representar um objeto JSON válido.")
        logger.info("Autenticando no Google Sheets via GCP_CREDENTIALS em memória.")
        return gspread.service_account_from_dict(credenciais)

    if gcp_credentials_path and os.path.isfile(gcp_credentials_path):
        logger.info("Autenticando no Google Sheets via arquivo local de desenvolvimento.")
        return gspread.service_account(filename=gcp_credentials_path)

    raise RuntimeError(
        "Credenciais GCP não encontradas. Defina a variável de ambiente GCP_CREDENTIALS "
        "ou forneça o arquivo local para desenvolvimento."
    )


def extrair_data_iso(valor: Any) -> str | None:
    """Extrai a data em formato YYYY-MM-DD de valores ISO ou DD/MM/YYYY."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    match_iso = _ISO_DATE_RE.match(texto)
    if match_iso:
        return match_iso.group(1)
    match_br = _BR_DATE_RE.match(texto)
    if match_br:
        dia, mes, ano = match_br.groups()
        return f"{ano}-{mes}-{dia}"
    return None


def _limpar_celulas_finais_vazias(cabecalhos: list[str]) -> list[str]:
    resultado = list(cabecalhos)
    while resultado and not str(resultado[-1]).strip():
        resultado.pop()
    return resultado


def validar_cabecalhos(
    cabecalhos_existentes: list[str],
    cabecalhos_esperados: list[str],
    nome_aba: str,
) -> None:
    """Valida ordem e nomes exatos dos cabeçalhos de uma aba não vazia."""
    limpos = _limpar_celulas_finais_vazias(cabecalhos_existentes)
    if limpos and limpos != cabecalhos_esperados:
        raise HeaderValidationError(
            f"Cabeçalhos inválidos na aba '{nome_aba}'. "
            f"Esperado: {cabecalhos_esperados}. Encontrado: {limpos}."
        )


def obter_ou_criar_aba(
    planilha: Any,
    nome_aba: str,
    num_cols: int,
    *,
    criar_se_nao_existir: bool,
) -> Any:
    """Retorna a aba pelo nome ou cria-a se permitido."""
    try:
        return planilha.worksheet(nome_aba)
    except gspread.WorksheetNotFound:
        if not criar_se_nao_existir:
            raise
        logger.info("Criando nova aba '%s' (%d colunas).", nome_aba, num_cols)
        return planilha.add_worksheet(title=nome_aba, rows=1000, cols=num_cols)


def carregar_aba(
    planilha: Any,
    nome_aba: str,
    df: pd.DataFrame,
    expected_headers: list[str],
    column_types: Mapping[str, str],
    data_referencia: str,
    date_column_name: str,
    *,
    criar_se_nao_existir: bool = False,
) -> bool:
    """Valida cabeçalhos, garante idempotência diária e faz append em lote com value_input_option='RAW'."""
    if df.columns.tolist() != expected_headers:
        raise HeaderValidationError(
            f"Colunas do DataFrame divergentes para aba '{nome_aba}'. "
            f"Esperado: {expected_headers}. Encontrado: {df.columns.tolist()}."
        )

    aba = obter_ou_criar_aba(
        planilha,
        nome_aba,
        len(expected_headers),
        criar_se_nao_existir=criar_se_nao_existir,
    )

    cabecalho_atual = _limpar_celulas_finais_vazias(aba.row_values(1))
    linhas_para_inserir: list[list[Any]] = []

    if cabecalho_atual:
        validar_cabecalhos(cabecalho_atual, expected_headers, nome_aba)
        col_idx = expected_headers.index(date_column_name) + 1
        valores_data = aba.col_values(col_idx)[1:]
        if any(extrair_data_iso(v) == data_referencia for v in valores_data):
            logger.info(
                "Idempotência: aba '%s' já possui registro para %s. Inserção ignorada.",
                nome_aba,
                data_referencia,
            )
            return False
    else:
        logger.info("Aba '%s' vazia detectada. Inserindo cabeçalhos.", nome_aba)
        linhas_para_inserir.append(expected_headers)

    linhas_para_inserir.extend(dataframe_to_rows(df, column_types))

    # RAW preserva DATA_COLETA como string ISO para DATEVALUE(Q2:Q) em BASE_TRATADA,
    # mantendo int e float nativos como números no Google Sheets.
    aba.append_rows(linhas_para_inserir, value_input_option="RAW")
    logger.info("Aba '%s': %d linha(s) de dados inserida(s).", nome_aba, len(df))
    return True


def carregar_datasets_no_sheets(
    datasets: PipelineDatasets,
    *,
    spreadsheet_id: str,
    gcp_credentials_json: str | None = None,
    gcp_credentials_path: str | None = None,
    gc: gspread.Client | None = None,
) -> dict[str, bool]:
    """Abre a planilha via SPREADSHEET_ID e carrega DADOS, SNAPSHOTS_ENRIQUECIDOS e CLA_META_RAW."""
    client = gc or criar_cliente_gspread(
        gcp_credentials_json=gcp_credentials_json,
        gcp_credentials_path=gcp_credentials_path,
    )
    planilha = client.open_by_key(spreadsheet_id)

    resultado = {
        ABA_DADOS: carregar_aba(
            planilha,
            ABA_DADOS,
            datasets.dados,
            DADOS_COLUMNS,
            DADOS_COLUMN_TYPES,
            datasets.data_tratada,
            "DATA_COLETA",
            criar_se_nao_existir=False,
        ),
        ABA_SNAPSHOTS_ENRIQUECIDOS: carregar_aba(
            planilha,
            ABA_SNAPSHOTS_ENRIQUECIDOS,
            datasets.snapshots_enriquecidos,
            SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
            SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
            datasets.data_tratada,
            "DATA_TRATADA",
            criar_se_nao_existir=True,
        ),
        ABA_CLA_META_RAW: carregar_aba(
            planilha,
            ABA_CLA_META_RAW,
            datasets.cla_meta,
            CLA_META_RAW_COLUMNS,
            CLA_META_RAW_COLUMN_TYPES,
            datasets.data_tratada,
            "DATA_TRATADA",
            criar_se_nao_existir=True,
        ),
    }
    return resultado
