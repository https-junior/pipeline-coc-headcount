"""Configurações, constantes, esquemas canônicos e utilitários de tag."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta, timezone
import os
from typing import Mapping
from urllib.parse import quote, unquote

FUSO_BR = timezone(timedelta(hours=-3))

DEFAULT_SPREADSHEET_ID = "1o3bdP8zR0X2oylsa3b5lU_guf1_KCUIaA0jOg1KOVpM"
DEFAULT_CLAN_TAG = "#2C8UR0G0L"
DEFAULT_GCP_CREDENTIALS_PATH = "credenciais.json"
SUPERCELL_KEY_NAME = "GitHub_Automacao"

ABA_DADOS = "DADOS"
ABA_SNAPSHOTS_ENRIQUECIDOS = "SNAPSHOTS_ENRIQUECIDOS"
ABA_CLA_META_RAW = "CLA_META_RAW"

# Esquema imutável da aba DADOS (A:Q). A aba BASE_TRATADA depende de ={DADOS!A:Q}.
DADOS_COLUMNS: list[str] = [
    "NOME",
    "TAG",
    "CARGO",
    "NÍVEL",
    "TROFÉUS",
    "DOAÇÕES",
    "DOAÇÕES_RECEBIDAS",
    "TAXA_DOAÇÃO",
    "ATAQUES_GUERRA",
    "ESTRELAS_GUERRA",
    "DESTRUIÇÃO_GUERRA",
    "ATAQUES_LIGA",
    "ESTRELAS_LIGA",
    "DESTRUIÇÃO_LIGA",
    "ATAQUES_CAPITAL",
    "OURO_CAPITAL",
    "DATA_COLETA",
]

DADOS_COLUMN_TYPES: dict[str, str] = {
    "NOME": "str",
    "TAG": "str",
    "CARGO": "str",
    "NÍVEL": "int",
    "TROFÉUS": "int",
    "DOAÇÕES": "int",
    "DOAÇÕES_RECEBIDAS": "int",
    "TAXA_DOAÇÃO": "float",
    "ATAQUES_GUERRA": "int",
    "ESTRELAS_GUERRA": "int",
    "DESTRUIÇÃO_GUERRA": "int",
    "ATAQUES_LIGA": "int",
    "ESTRELAS_LIGA": "int",
    "DESTRUIÇÃO_LIGA": "int",
    "ATAQUES_CAPITAL": "int",
    "OURO_CAPITAL": "int",
    "DATA_COLETA": "str",
}

SNAPSHOTS_ENRIQUECIDOS_COLUMNS: list[str] = [
    "DATA_COLETA",
    "DATA_TRATADA",
    "TAG",
    "CV",
    "LIGA_TROFEUS",
    "RANK_CLA",
    "GUERRA_ESTADO",
    "GUERRA_END_TIME",
    "ESCALADO_GUERRA",
    "GUERRA_LIMITE_ATAQUES",
    "LIGA_TEMPORADA",
    "LIGA_DIAS_ESCALADO",
    "CAPITAL_START_TIME",
    "CAPITAL_ESTADO",
    "CAPITAL_LIMITE_ATAQUES",
    "ESCUDO_GUERRA",
    "ESTRELAS_GUERRA_TOTAL",
    "CONTRIBUICAO_CAPITAL_TOTAL",
    "PONTOS_JOGOS_CLA",
]

SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES: dict[str, str] = {
    "DATA_COLETA": "str",
    "DATA_TRATADA": "str",
    "TAG": "str",
    "CV": "int",
    "LIGA_TROFEUS": "str",
    "RANK_CLA": "int",
    "GUERRA_ESTADO": "str",
    "GUERRA_END_TIME": "str",
    "ESCALADO_GUERRA": "int",
    "GUERRA_LIMITE_ATAQUES": "int",
    "LIGA_TEMPORADA": "str",
    "LIGA_DIAS_ESCALADO": "int",
    "CAPITAL_START_TIME": "str",
    "CAPITAL_ESTADO": "str",
    "CAPITAL_LIMITE_ATAQUES": "int",
    "ESCUDO_GUERRA": "str",
    "ESTRELAS_GUERRA_TOTAL": "nullable_int",
    "CONTRIBUICAO_CAPITAL_TOTAL": "nullable_int",
    "PONTOS_JOGOS_CLA": "nullable_int",
}

CLA_META_RAW_COLUMNS: list[str] = [
    "DATA_COLETA",
    "DATA_TRATADA",
    "CLAN_TAG",
    "CLAN_NOME",
    "CLAN_LEVEL",
    "CLAN_POINTS",
    "CLAN_CAPITAL_POINTS",
    "WAR_WIN_STREAK",
    "WAR_LEAGUE",
    "QTD_MEMBROS",
]

CLA_META_RAW_COLUMN_TYPES: dict[str, str] = {
    "DATA_COLETA": "str",
    "DATA_TRATADA": "str",
    "CLAN_TAG": "str",
    "CLAN_NOME": "str",
    "CLAN_LEVEL": "int",
    "CLAN_POINTS": "int",
    "CLAN_CAPITAL_POINTS": "int",
    "WAR_WIN_STREAK": "int",
    "WAR_LEAGUE": "str",
    "QTD_MEMBROS": "int",
}


def normalizar_tag(tag: str) -> str:
    """Normaliza uma tag do Clash of Clans para o formato '#ABC123'."""
    if not isinstance(tag, str):
        raise ValueError("Tag inválida: esperado string.")
    limpa = unquote(tag).strip().upper()
    if not limpa:
        raise ValueError("Tag não pode ser vazia.")
    if not limpa.startswith("#"):
        limpa = f"#{limpa}"
    if len(limpa) == 1:
        raise ValueError("Tag não pode conter apenas '#'.")
    return limpa


def codificar_tag_url(tag: str) -> str:
    """Codifica uma tag para uso em URL da API Clash of Clans ('%23...')."""
    return quote(normalizar_tag(tag), safe="")


@dataclass(frozen=True)
class PipelineConfig:
    """Configuração de execução carregada a partir de variáveis de ambiente."""

    supercell_email: str
    supercell_password: str
    gcp_credentials_json: str | None
    gcp_credentials_path: str
    spreadsheet_id: str
    clan_tag: str
    http_timeout: float = 15.0
    http_max_retries: int = 5
    http_backoff_factor: float = 2.0


def load_config(environ: Mapping[str, str] | None = None) -> PipelineConfig:
    """Carrega PipelineConfig a partir de environ (default: os.environ)."""
    env = os.environ if environ is None else environ

    spreadsheet_id = (env.get("SPREADSHEET_ID") or "").strip() or DEFAULT_SPREADSHEET_ID
    raw_clan_tag = (env.get("CLAN_TAG") or "").strip() or DEFAULT_CLAN_TAG
    gcp_json = (env.get("GCP_CREDENTIALS") or "").strip() or None
    gcp_path = (env.get("GCP_CREDENTIALS_PATH") or "").strip() or DEFAULT_GCP_CREDENTIALS_PATH

    return PipelineConfig(
        supercell_email=(env.get("SUPERCELL_EMAIL") or "").strip(),
        supercell_password=(env.get("SUPERCELL_PASSWORD") or ""),
        gcp_credentials_json=gcp_json,
        gcp_credentials_path=gcp_path,
        spreadsheet_id=spreadsheet_id,
        clan_tag=normalizar_tag(raw_clan_tag),
        http_timeout=float(env.get("HTTP_TIMEOUT_SECONDS") or 15.0),
        http_max_retries=int(env.get("HTTP_MAX_RETRIES") or 5),
        http_backoff_factor=float(env.get("HTTP_BACKOFF_FACTOR") or 2.0),
    )
