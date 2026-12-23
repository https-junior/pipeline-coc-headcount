"""Testes de configuração obrigatória (sem fallbacks hardcoded) e validação de TIMEZONE."""

from __future__ import annotations

from dataclasses import fields
from datetime import timezone
from zoneinfo import ZoneInfo

import pytest

import src.config as config_mod
from src.config import (
    DEFAULT_TIMEZONE,
    DEFAULT_TIMEZONE_NAME,
    HealthScoreConfig,
    PipelineConfig,
    load_config,
    resolver_timezone,
)


def test_fallbacks_hardcoded_foram_removidos():
    assert not hasattr(config_mod, "DEFAULT_SPREADSHEET_ID")
    assert not hasattr(config_mod, "DEFAULT_CLAN_TAG")
    assert not hasattr(config_mod, "DEFAULT_GCP_CREDENTIALS_PATH")
    assert not hasattr(config_mod, "DEFAULT_DATABASE_URL")

    field_names = {f.name for f in fields(PipelineConfig)}
    assert "database_url" in field_names
    assert "gcp_credentials_json" not in field_names
    assert "gcp_credentials_path" not in field_names
    assert "spreadsheet_id" not in field_names


@pytest.mark.parametrize(
    ("env", "faltantes"),
    [
        ({}, ["DATABASE_URL", "CLAN_TAG"]),
        ({"DATABASE_URL": "   ", "CLAN_TAG": ""}, ["DATABASE_URL", "CLAN_TAG"]),
        ({"CLAN_TAG": "#ABC123"}, ["DATABASE_URL"]),
        ({"DATABASE_URL": "postgresql://u:p@host/db"}, ["CLAN_TAG"]),
    ],
)
def test_load_config_falha_sem_variaveis_obrigatorias(env, faltantes):
    with pytest.raises(ValueError) as exc_info:
        load_config(env)
    msg = str(exc_info.value)
    for var in faltantes:
        assert var in msg
    assert "Settings → Secrets and variables → Actions" in msg
    assert "Secrets" in msg
    assert "Variables" in msg
    assert ".env" in msg


@pytest.mark.parametrize("tz_env", [None, "", "   "])
def test_load_config_timezone_padrao_sao_paulo(tz_env):
    env = {"DATABASE_URL": "  postgresql://u:p@host/db  ", "CLAN_TAG": "abc123"}
    if tz_env is not None:
        env["TIMEZONE"] = tz_env
    cfg = load_config(env)
    assert cfg.database_url == "postgresql://u:p@host/db"
    assert cfg.clan_tag == "#ABC123"
    assert cfg.timezone_name == DEFAULT_TIMEZONE_NAME == "America/Sao_Paulo"
    assert cfg.tz == ZoneInfo("America/Sao_Paulo")


@pytest.mark.parametrize("tz_name", ["UTC", "Europe/Lisbon", "  Europe/Lisbon  "])
def test_load_config_timezone_customizado(tz_name):
    cfg = load_config(
        {
            "DATABASE_URL": "postgresql://u:p@host/db",
            "CLAN_TAG": "#XYZ999",
            "TIMEZONE": tz_name,
        }
    )
    esperado = tz_name.strip()
    assert cfg.timezone_name == esperado
    assert cfg.tz == ZoneInfo(esperado)


@pytest.mark.parametrize("tz_invalido", ["Mars/Olympus", "Invalid/Zone"])
def test_load_config_e_pipeline_config_rejeitam_timezone_invalido(tz_invalido):
    with pytest.raises(ValueError, match=tz_invalido):
        load_config(
            {
                "DATABASE_URL": "postgresql://u:p@host/db",
                "CLAN_TAG": "#XYZ999",
                "TIMEZONE": tz_invalido,
            }
        )

    with pytest.raises(ValueError, match=tz_invalido):
        PipelineConfig(
            supercell_email="bot@example.com",
            supercell_password="secret",
            database_url="postgresql://u:p@host/db",
            clan_tag="#XYZ999",
            timezone_name=tz_invalido,
        )


def test_pipeline_config_rejeita_database_url_vazio_e_oculta_no_repr():
    with pytest.raises(ValueError, match="DATABASE_URL"):
        PipelineConfig(
            supercell_email="bot@example.com",
            supercell_password="supercell-password-secret",
            database_url="   ",
            clan_tag="#XYZ999",
        )

    with pytest.raises(ValueError, match="DATABASE_URL"):
        PipelineConfig(
            supercell_email="bot@example.com",
            supercell_password="supercell-password-secret",
            database_url=None,  # type: ignore[arg-type]
            clan_tag="#XYZ999",
        )

    db_url = "postgresql://neon_user:super_secret_pg_pass@ep-demo.aws.neon.tech/neondb"
    cfg = PipelineConfig(
        supercell_email="bot@example.com",
        supercell_password="supercell-password-secret",
        database_url=f"  {db_url}  ",
        clan_tag="#XYZ999",
    )
    assert cfg.database_url == db_url
    cfg_repr = repr(cfg)
    assert db_url not in cfg_repr
    assert "super_secret_pg_pass" not in cfg_repr
    assert "supercell-password-secret" not in cfg_repr


def test_resolver_timezone_tipos_e_erros():
    assert resolver_timezone(None) == DEFAULT_TIMEZONE
    assert resolver_timezone(timezone.utc) is timezone.utc
    assert resolver_timezone("UTC") == ZoneInfo("UTC")

    with pytest.raises(ValueError, match="TIMEZONE"):
        resolver_timezone("   ")

    with pytest.raises(ValueError, match="Fuso horário inválido"):
        resolver_timezone(123)  # type: ignore[arg-type]


_BASE_ENV = {"DATABASE_URL": "postgresql://u:p@host/db", "CLAN_TAG": "#ABC123"}


def test_health_score_config_defaults_e_overrides_por_env():
    cfg = load_config(_BASE_ENV).health_score
    assert cfg.meta_doacoes_fator == 1.5
    assert cfg.meta_doacoes_min == 100
    assert cfg.meta_doacoes_max == 250
    assert cfg.limiar_ativo_doacao_pct == 0.20

    env = {
        **_BASE_ENV,
        "META_DOACOES_FATOR": "2.0",
        "META_DOACOES_MIN": "80",
        "META_DOACOES_MAX": "300",
        "LIMIAR_ATIVO_DOACAO_PCT": "0.25",
    }
    cfg = load_config(env).health_score
    assert (cfg.meta_doacoes_fator, cfg.meta_doacoes_min, cfg.meta_doacoes_max) == (2.0, 80, 300)
    assert cfg.limiar_ativo_doacao_pct == 0.25


@pytest.mark.parametrize(
    "kwargs",
    [
        {"meta_doacoes_min": 300, "meta_doacoes_max": 250},
        {"meta_doacoes_min": -1},
        {"meta_doacoes_fator": -0.1},
        {"limiar_ativo_doacao_pct": 1.5},
        {"limiar_ativo_doacao_pct": -0.1},
    ],
)
def test_health_score_config_rejeita_parametros_invalidos(kwargs):
    with pytest.raises(ValueError):
        HealthScoreConfig(**kwargs)
