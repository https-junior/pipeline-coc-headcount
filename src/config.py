"""Configurações, constantes, esquemas canônicos e utilitários de tag."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import tzinfo
import os
from typing import Mapping
from urllib.parse import quote, unquote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_TIMEZONE_NAME = "America/Sao_Paulo"
DEFAULT_TIMEZONE = ZoneInfo(DEFAULT_TIMEZONE_NAME)
FUSO_BR = DEFAULT_TIMEZONE

SUPERCELL_KEY_NAME = "GitHub_Automacao"

ABA_DADOS = "DADOS"
ABA_SNAPSHOTS_ENRIQUECIDOS = "SNAPSHOTS_ENRIQUECIDOS"
ABA_CLA_META_RAW = "CLA_META_RAW"
ABA_DIM_MEMBROS = "DIM_MEMBROS"
ABA_FATO_SEMANAL = "FATO_SEMANAL"
ABA_FATO_EVENTOS = "FATO_EVENTOS"
ABA_RESUMO_CLA = "RESUMO_CLA"

DEFAULT_DASHBOARD_JSON_PATH = "docs/data/dashboard.json"
DEFAULT_CLAN_BADGE_PATH = "docs/data/clan-badge.png"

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

DIM_MEMBROS_COLUMNS: list[str] = [
    "TAG",
    "NOME_ATUAL",
    "CARGO_ATUAL",
    "NIVEL_ATUAL",
    "TROFEUS_ATUAIS",
    "CV_ATUAL",
    "LIGA_TROFEUS_ATUAL",
    "ESCUDO_GUERRA",
    "STATUS",
    "DATA_ENTRADA",
    "DATA_ULTIMA_PRESENCA",
    "DIAS_NO_CLA_TOTAL",
    "DIAS_CONSECUTIVOS_ATUAIS",
    "QTD_RETORNOS",
    "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR",
    "HEALTH_SCORE_ATUAL",
    "TEMPORADA_DOACAO_ATUAL",
    "DOACOES_TEMPORADA_ATUAL",
    "RECEBIDAS_TEMPORADA_ATUAL",
    "TAXA_DOACAO_TEMPORADA_ATUAL",
]

DIM_MEMBROS_COLUMN_TYPES: dict[str, str] = {
    "TAG": "str",
    "NOME_ATUAL": "str",
    "CARGO_ATUAL": "str",
    "NIVEL_ATUAL": "int",
    "TROFEUS_ATUAIS": "int",
    "CV_ATUAL": "nullable_int",
    "LIGA_TROFEUS_ATUAL": "str",
    "ESCUDO_GUERRA": "str",
    "STATUS": "str",
    "DATA_ENTRADA": "str",
    "DATA_ULTIMA_PRESENCA": "str",
    "DIAS_NO_CLA_TOTAL": "int",
    "DIAS_CONSECUTIVOS_ATUAIS": "int",
    "QTD_RETORNOS": "int",
    "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR": "int",
    "HEALTH_SCORE_ATUAL": "float",
    "TEMPORADA_DOACAO_ATUAL": "str",
    "DOACOES_TEMPORADA_ATUAL": "int",
    "RECEBIDAS_TEMPORADA_ATUAL": "int",
    "TAXA_DOACAO_TEMPORADA_ATUAL": "float",
}

FATO_SEMANAL_COLUMNS: list[str] = [
    "SEMANA_ISO",
    "INICIO_SEMANA",
    "FIM_SEMANA",
    "TAG",
    "NOME",
    "CARGO",
    "DIAS_PRESENTES_SEMANA",
    "DOACOES_SEMANA",
    "DOACOES_RECEBIDAS_SEMANA",
    "GUERRAS_ESCALADO",
    "ATAQUES_GUERRA",
    "GUERRA_ATAQUES_POSSIVEIS",
    "ESTRELAS_GUERRA",
    "DESTRUICAO_GUERRA",
    "APROVEITAMENTO_GUERRA_PCT",
    "ATAQUES_LIGA",
    "LIGA_ATAQUES_POSSIVEIS",
    "ESTRELAS_LIGA",
    "DESTRUICAO_LIGA",
    "APROVEITAMENTO_LIGA_PCT",
    "ATAQUES_CAPITAL",
    "CAPITAL_ATAQUES_POSSIVEIS",
    "OURO_CAPITAL",
    "APROVEITAMENTO_CAPITAL_PCT",
    "ATIVO_GUERRA",
    "ATIVO_LIGA",
    "ATIVO_CAPITAL",
    "ATIVO_DOACAO",
    "ATIVO_GERAL",
    "META_DOACOES_SEMANA",
    "LIMIAR_ATIVO_DOACAO_SEMANA",
    "HEALTH_SCORE_SEMANAL",
]

FATO_SEMANAL_COLUMN_TYPES: dict[str, str] = {
    "SEMANA_ISO": "str",
    "INICIO_SEMANA": "str",
    "FIM_SEMANA": "str",
    "TAG": "str",
    "NOME": "str",
    "CARGO": "str",
    "DIAS_PRESENTES_SEMANA": "int",
    "DOACOES_SEMANA": "int",
    "DOACOES_RECEBIDAS_SEMANA": "int",
    "GUERRAS_ESCALADO": "int",
    "ATAQUES_GUERRA": "int",
    "GUERRA_ATAQUES_POSSIVEIS": "int",
    "ESTRELAS_GUERRA": "int",
    "DESTRUICAO_GUERRA": "int",
    "APROVEITAMENTO_GUERRA_PCT": "nullable_float",
    "ATAQUES_LIGA": "int",
    "LIGA_ATAQUES_POSSIVEIS": "int",
    "ESTRELAS_LIGA": "int",
    "DESTRUICAO_LIGA": "int",
    "APROVEITAMENTO_LIGA_PCT": "nullable_float",
    "ATAQUES_CAPITAL": "int",
    "CAPITAL_ATAQUES_POSSIVEIS": "int",
    "OURO_CAPITAL": "int",
    "APROVEITAMENTO_CAPITAL_PCT": "nullable_float",
    "ATIVO_GUERRA": "int",
    "ATIVO_LIGA": "int",
    "ATIVO_CAPITAL": "int",
    "ATIVO_DOACAO": "int",
    "ATIVO_GERAL": "int",
    "META_DOACOES_SEMANA": "int",
    "LIMIAR_ATIVO_DOACAO_SEMANA": "int",
    "HEALTH_SCORE_SEMANAL": "float",
}

FATO_EVENTOS_COLUMNS: list[str] = [
    "TIPO_EVENTO",
    "EVENTO_ID",
    "DATA_INICIO",
    "DATA_FIM",
    "SEMANA_ISO",
    "TAG",
    "NOME",
    "ESCALADO",
    "ATAQUES",
    "LIMITE_ATAQUES",
    "APROVEITAMENTO_PCT",
    "ESTRELAS",
    "DESTRUICAO",
    "OURO_CAPITAL",
    "DOACOES",
    "DOACOES_RECEBIDAS",
    "PONTOS_JOGOS_CLA",
    "ORIGEM_ID",
]

FATO_EVENTOS_COLUMN_TYPES: dict[str, str] = {
    "TIPO_EVENTO": "str",
    "EVENTO_ID": "str",
    "DATA_INICIO": "str",
    "DATA_FIM": "str",
    "SEMANA_ISO": "str",
    "TAG": "str",
    "NOME": "str",
    "ESCALADO": "int",
    "ATAQUES": "int",
    "LIMITE_ATAQUES": "int",
    "APROVEITAMENTO_PCT": "nullable_float",
    "ESTRELAS": "int",
    "DESTRUICAO": "int",
    "OURO_CAPITAL": "int",
    "DOACOES": "int",
    "DOACOES_RECEBIDAS": "int",
    "PONTOS_JOGOS_CLA": "int",
    "ORIGEM_ID": "str",
}

RESUMO_CLA_COLUMNS: list[str] = [
    "DATA_TRATADA",
    "SEMANA_ISO",
    "INICIO_SEMANA",
    "HEADCOUNT",
    "ENTRADAS",
    "SAIDAS",
    "TURNOVER_PCT",
    "MEMBROS_ATIVOS_SEMANA",
    "PCT_ATIVOS_SEMANA",
    "HEALTH_SCORE_MEDIO_SEMANA",
    "TEMPORADA_DOACAO",
    "DOACOES_DIA_DELTA",
    "DOACOES_TEMPORADA_ACUM",
    "GUERRA_ATIVA",
    "LIGA_ATIVA",
    "CLAN_LEVEL",
    "CLAN_POINTS",
    "CLAN_CAPITAL_POINTS",
    "WAR_WIN_STREAK",
    "WAR_LEAGUE",
    "TROFEUS_MEDIOS",
]

RESUMO_CLA_COLUMN_TYPES: dict[str, str] = {
    "DATA_TRATADA": "str",
    "SEMANA_ISO": "str",
    "INICIO_SEMANA": "str",
    "HEADCOUNT": "int",
    "ENTRADAS": "int",
    "SAIDAS": "int",
    "TURNOVER_PCT": "float",
    "MEMBROS_ATIVOS_SEMANA": "int",
    "PCT_ATIVOS_SEMANA": "float",
    "HEALTH_SCORE_MEDIO_SEMANA": "float",
    "TEMPORADA_DOACAO": "str",
    "DOACOES_DIA_DELTA": "int",
    "DOACOES_TEMPORADA_ACUM": "int",
    "GUERRA_ATIVA": "int",
    "LIGA_ATIVA": "int",
    "CLAN_LEVEL": "nullable_int",
    "CLAN_POINTS": "nullable_int",
    "CLAN_CAPITAL_POINTS": "nullable_int",
    "WAR_WIN_STREAK": "nullable_int",
    "WAR_LEAGUE": "str",
    "TROFEUS_MEDIOS": "float",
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


def resolver_timezone(tz: tzinfo | str | None = None) -> tzinfo:
    """Resolve e valida um fuso horário IANA (padrão: America/Sao_Paulo)."""
    if tz is None:
        return DEFAULT_TIMEZONE
    if isinstance(tz, tzinfo):
        return tz
    if not isinstance(tz, str):
        raise ValueError(
            "Fuso horário inválido: esperado nome IANA (str), objeto tzinfo ou None."
        )
    nome = tz.strip()
    if not nome:
        raise ValueError(
            "Variável TIMEZONE não pode ser vazia. Informe um fuso horário IANA válido "
            "(ex.: 'America/Sao_Paulo', 'UTC', 'Europe/Lisbon')."
        )
    try:
        return ZoneInfo(nome)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(
            f"Fuso horário inválido em TIMEZONE: '{nome}'. Informe um fuso horário IANA "
            "válido (ex.: 'America/Sao_Paulo', 'UTC', 'Europe/Lisbon')."
        ) from exc


@dataclass(frozen=True)
class HealthScoreConfig:
    """Pesos, limiares e metas configuráveis do Clan Health Score (0-100)."""

    peso_doacoes: float = 20.0
    peso_guerra: float = 25.0
    peso_liga: float = 25.0
    peso_capital: float = 20.0
    peso_consistencia: float = 10.0
    meta_doacoes_fator: float = 1.5
    meta_doacoes_min: int = 100
    meta_doacoes_max: int = 250
    limiar_ativo_doacao_pct: float = 0.20
    meta_ataques_capital: int = 6
    meta_ouro_capital: int = 12000
    janelas_consistencia_semanas: int = 4
    min_dias_semana_consolidada: int = 4

    def __post_init__(self) -> None:
        if self.meta_doacoes_min < 0:
            raise ValueError("meta_doacoes_min deve ser >= 0.")
        if self.meta_doacoes_max < self.meta_doacoes_min:
            raise ValueError("meta_doacoes_max deve ser >= meta_doacoes_min.")
        if self.meta_doacoes_fator < 0:
            raise ValueError("meta_doacoes_fator deve ser >= 0.")
        if not 0.0 <= self.limiar_ativo_doacao_pct <= 1.0:
            raise ValueError("limiar_ativo_doacao_pct deve estar entre 0.0 e 1.0.")


@dataclass(frozen=True)
class PipelineConfig:
    """Configuração de execução carregada a partir de variáveis de ambiente."""

    supercell_email: str
    supercell_password: str = field(repr=False)
    database_url: str = field(repr=False)
    clan_tag: str
    http_timeout: float = 15.0
    http_max_retries: int = 5
    http_backoff_factor: float = 2.0
    dashboard_json_path: str = DEFAULT_DASHBOARD_JSON_PATH
    clan_badge_path: str = DEFAULT_CLAN_BADGE_PATH
    health_score: HealthScoreConfig = HealthScoreConfig()
    timezone_name: str = DEFAULT_TIMEZONE_NAME

    def __post_init__(self) -> None:
        if not isinstance(self.database_url, str) or not self.database_url.strip():
            raise ValueError(
                "Variável obrigatória ausente: DATABASE_URL. "
                "Configure em Settings → Secrets and variables → Actions → Secrets "
                "(ou no arquivo .env / ambiente local)."
            )
        object.__setattr__(self, "database_url", self.database_url.strip())
        if isinstance(self.timezone_name, str):
            object.__setattr__(self, "timezone_name", self.timezone_name.strip())
        resolver_timezone(self.timezone_name)

    @property
    def tz(self) -> tzinfo:
        """Retorna o objeto tzinfo validado correspondente a timezone_name."""
        return resolver_timezone(self.timezone_name)


def load_config(environ: Mapping[str, str] | None = None) -> PipelineConfig:
    """Carrega PipelineConfig a partir de environ (default: os.environ)."""
    env = os.environ if environ is None else environ

    database_url = (env.get("DATABASE_URL") or "").strip()
    raw_clan_tag = (env.get("CLAN_TAG") or "").strip()
    faltantes: list[str] = []
    if not database_url:
        faltantes.append("DATABASE_URL")
    if not raw_clan_tag:
        faltantes.append("CLAN_TAG")
    if faltantes:
        nomes = ", ".join(faltantes)
        raise ValueError(
            f"Variável(is) obrigatória(s) ausente(s): {nomes}. "
            "Configure em Settings → Secrets and variables → Actions "
            "(Secrets para DATABASE_URL e Variables para CLAN_TAG, "
            "ou no arquivo .env / ambiente local)."
        )

    timezone_name = (env.get("TIMEZONE") or "").strip() or DEFAULT_TIMEZONE_NAME
    resolver_timezone(timezone_name)

    dashboard_json_path = (env.get("DASHBOARD_JSON_PATH") or "").strip() or DEFAULT_DASHBOARD_JSON_PATH
    clan_badge_path = (env.get("CLAN_BADGE_PATH") or "").strip() or DEFAULT_CLAN_BADGE_PATH

    health_score = HealthScoreConfig(
        peso_doacoes=float(env.get("PESO_DOACOES") or 20.0),
        peso_guerra=float(env.get("PESO_GUERRA") or 25.0),
        peso_liga=float(env.get("PESO_LIGA") or 25.0),
        peso_capital=float(env.get("PESO_CAPITAL") or 20.0),
        peso_consistencia=float(env.get("PESO_CONSISTENCIA") or 10.0),
        meta_doacoes_fator=float(env.get("META_DOACOES_FATOR") or 1.5),
        meta_doacoes_min=int(env.get("META_DOACOES_MIN") or 100),
        meta_doacoes_max=int(env.get("META_DOACOES_MAX") or 250),
        limiar_ativo_doacao_pct=float(env.get("LIMIAR_ATIVO_DOACAO_PCT") or 0.20),
        meta_ataques_capital=int(env.get("META_ATAQUES_CAPITAL") or 6),
        meta_ouro_capital=int(env.get("META_OURO_CAPITAL") or 12000),
        janelas_consistencia_semanas=int(env.get("JANELAS_CONSISTENCIA_SEMANAS") or 4),
        min_dias_semana_consolidada=int(env.get("MIN_DIAS_SEMANA_CONSOLIDADA") or 4),
    )

    return PipelineConfig(
        supercell_email=(env.get("SUPERCELL_EMAIL") or "").strip(),
        supercell_password=(env.get("SUPERCELL_PASSWORD") or ""),
        database_url=database_url,
        clan_tag=normalizar_tag(raw_clan_tag),
        http_timeout=float(env.get("HTTP_TIMEOUT_SECONDS") or 15.0),
        http_max_retries=int(env.get("HTTP_MAX_RETRIES") or 5),
        http_backoff_factor=float(env.get("HTTP_BACKOFF_FACTOR") or 2.0),
        dashboard_json_path=dashboard_json_path,
        clan_badge_path=clan_badge_path,
        health_score=health_score,
        timezone_name=timezone_name,
    )
