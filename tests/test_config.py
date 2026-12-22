"""Testes de configuração obrigatória (sem fallbacks hardcoded) e validação de TIMEZONE."""

from __future__ import annotations

from datetime import timezone
from zoneinfo import ZoneInfo

import pytest

import src.config as config_mod
from src.config import (
    DEFAULT_TIMEZONE,
    DEFAULT_TIMEZONE_NAME,
    PipelineConfig,
    load_config,
    resolver_timezone,
)


def test_fallbacks_hardcoded_foram_removidos():
    assert not hasattr(config_mod, "DEFAULT_SPREADSHEET_ID")
    assert not hasattr(config_mod, "DEFAULT_CLAN_TAG")


@pytest.mark.parametrize(
    ("env", "faltantes"),
    [
        ({}, ["SPREADSHEET_ID", "CLAN_TAG"]),
        ({"SPREADSHEET_ID": "   ", "CLAN_TAG": ""}, ["SPREADSHEET_ID", "CLAN_TAG"]),
        ({"CLAN_TAG": "#ABC123"}, ["SPREADSHEET_ID"]),
        ({"SPREADSHEET_ID": "SHEET_OK"}, ["CLAN_TAG"]),
    ],
)
def test_load_config_falha_sem_variaveis_obrigatorias(env, faltantes):
    with pytest.raises(ValueError) as exc_info:
        load_config(env)
    msg = str(exc_info.value)
    for var in faltantes:
        assert var in msg
    assert "Settings → Secrets and variables → Actions → Variables" in msg
    assert ".env" in msg


@pytest.mark.parametrize("tz_env", [None, "", "   "])
def test_load_config_timezone_padrao_sao_paulo(tz_env):
    env = {"SPREADSHEET_ID": "SHEET_ID_TEST", "CLAN_TAG": "abc123"}
    if tz_env is not None:
        env["TIMEZONE"] = tz_env
    cfg = load_config(env)
    assert cfg.spreadsheet_id == "SHEET_ID_TEST"
    assert cfg.clan_tag == "#ABC123"
    assert cfg.timezone_name == DEFAULT_TIMEZONE_NAME == "America/Sao_Paulo"
    assert cfg.tz == ZoneInfo("America/Sao_Paulo")


@pytest.mark.parametrize("tz_name", ["UTC", "Europe/Lisbon", "  Europe/Lisbon  "])
def test_load_config_timezone_customizado(tz_name):
    cfg = load_config(
        {
            "SPREADSHEET_ID": "SHEET_ID_TEST",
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
                "SPREADSHEET_ID": "SHEET_ID_TEST",
                "CLAN_TAG": "#XYZ999",
                "TIMEZONE": tz_invalido,
            }
        )

    with pytest.raises(ValueError, match=tz_invalido):
        PipelineConfig(
            supercell_email="bot@example.com",
            supercell_password="secret",
            gcp_credentials_json=None,
            gcp_credentials_path="credenciais.json",
            spreadsheet_id="SHEET_ID_TEST",
            clan_tag="#XYZ999",
            timezone_name=tz_invalido,
        )


def test_resolver_timezone_tipos_e_erros():
    assert resolver_timezone(None) == DEFAULT_TIMEZONE
    assert resolver_timezone(timezone.utc) is timezone.utc
    assert resolver_timezone("UTC") == ZoneInfo("UTC")

    with pytest.raises(ValueError, match="TIMEZONE"):
        resolver_timezone("   ")

    with pytest.raises(ValueError, match="Fuso horário inválido"):
        resolver_timezone(123)  # type: ignore[arg-type]
