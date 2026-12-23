"""Testes do schema e segurança do JSON exportado para o dashboard web."""

from __future__ import annotations

from datetime import datetime, timezone
import json

import pandas as pd

from src.analytics import modelar_dados_analiticos
from src.config import CLA_META_RAW_COLUMNS, DADOS_COLUMNS, HealthScoreConfig
from src.dashboard_export import exportar_dashboard_json


def test_exportar_dashboard_json_schema_sem_nan_e_sem_segredos(tmp_path):
    df_dados = pd.DataFrame(
        [
            {
                "NOME": "Alpha",
                "TAG": "#AAA111",
                "CARGO": "LÍDER",
                "NÍVEL": 150,
                "TROFÉUS": 3500,
                "DOAÇÕES": 300,
                "DOAÇÕES_RECEBIDAS": 100,
                "TAXA_DOAÇÃO": 3.0,
                "ATAQUES_GUERRA": 2,
                "ESTRELAS_GUERRA": 6,
                "DESTRUIÇÃO_GUERRA": 200,
                "ATAQUES_LIGA": 0,
                "ESTRELAS_LIGA": 0,
                "DESTRUIÇÃO_LIGA": 0,
                "ATAQUES_CAPITAL": 6,
                "OURO_CAPITAL": 14000,
                "DATA_COLETA": "2026-12-19 10:00:00",
            }
        ],
        columns=DADOS_COLUMNS,
    )
    df_meta = pd.DataFrame(
        [
            {
                "DATA_COLETA": "2026-12-19 10:00:00",
                "DATA_TRATADA": "2026-12-19",
                "CLAN_TAG": "#2C8UR0G0L",
                "CLAN_NOME": "Novo Império",
                "CLAN_LEVEL": 10,
                "CLAN_POINTS": 55000,
                "CLAN_CAPITAL_POINTS": 2400,
                "WAR_WIN_STREAK": 2,
                "WAR_LEAGUE": "Crystal League III",
                "QTD_MEMBROS": 1,
            }
        ],
        columns=CLA_META_RAW_COLUMNS,
    )

    analytical = modelar_dados_analiticos(df_dados, df_cla_meta=df_meta)
    destino = tmp_path / "docs" / "data" / "dashboard.json"
    caminho = exportar_dashboard_json(
        analytical,
        clan_tag="#2C8UR0G0L",
        health_config=HealthScoreConfig(),
        output_path=destino,
        generated_at=datetime(2026, 12, 21, 15, 0, 0, tzinfo=timezone.utc),
    )

    assert caminho == destino
    raw_text = destino.read_text(encoding="utf-8")
    assert "NaN" not in raw_text
    assert "Infinity" not in raw_text
    assert "database_url" not in raw_text.lower()
    assert "postgresql://" not in raw_text.lower()
    assert "private_key" not in raw_text

    payload = json.loads(raw_text)
    assert set(payload.keys()) == {
        "schema_version",
        "generated_at",
        "clan_summary",
        "members",
        "weekly_matrix",
        "events",
        "donation_seasons",
        "history_series",
    }
    assert payload["schema_version"] == "2.0"
    assert payload["generated_at"].endswith("-03:00")
    assert payload["clan_summary"]["clan_name"] == "Novo Império"
    assert payload["clan_summary"]["clan_badge_path"] == ""
    assert payload["clan_summary"]["dedup_totals"] == analytical.dedup_totals
    assert payload["clan_summary"]["dedup_totals"]["war_attacks"] == 2
    assert payload["clan_summary"]["dedup_totals"]["capital_attacks"] == 6
    assert len(payload["members"]) == 1
    assert len(payload["weekly_matrix"]) == 1
    assert len(payload["history_series"]) == 1
    assert payload["weekly_matrix"][0]["cwl_attack_rate_pct"] is None
    assert payload["donation_seasons"][0]["total_donations"] == 300

    row = payload["weekly_matrix"][0]
    assert type(row["donation_goal_week"]) is int
    assert type(row["donation_active_threshold_week"]) is int
    assert row["donation_goal_week"] == 150
    assert row["donation_active_threshold_week"] == 30
    hs_cfg = payload["clan_summary"]["health_score_config"]
    for key in ("meta_doacoes_fator", "meta_doacoes_min", "meta_doacoes_max", "limiar_ativo_doacao_pct"):
        assert key in hs_cfg
    assert "meta_doacoes_semanal" not in hs_cfg
    assert "limiar_ativo_doacao_semanal" not in hs_cfg


def test_exportar_dashboard_json_clan_badge_path_quando_existe(tmp_path):
    df_dados = pd.DataFrame(
        [
            {
                "NOME": "Alpha",
                "TAG": "#AAA111",
                "CARGO": "LÍDER",
                "NÍVEL": 150,
                "TROFÉUS": 3500,
                "DOAÇÕES": 300,
                "DOAÇÕES_RECEBIDAS": 100,
                "TAXA_DOAÇÃO": 3.0,
                "ATAQUES_GUERRA": 0,
                "ESTRELAS_GUERRA": 0,
                "DESTRUIÇÃO_GUERRA": 0,
                "ATAQUES_LIGA": 0,
                "ESTRELAS_LIGA": 0,
                "DESTRUIÇÃO_LIGA": 0,
                "ATAQUES_CAPITAL": 0,
                "OURO_CAPITAL": 0,
                "DATA_COLETA": "2026-12-19 10:00:00",
            }
        ],
        columns=DADOS_COLUMNS,
    )
    analytical = modelar_dados_analiticos(df_dados)

    destino = tmp_path / "docs" / "data" / "dashboard.json"
    badge = tmp_path / "docs" / "data" / "clan-badge.png"
    badge.parent.mkdir(parents=True, exist_ok=True)
    badge.write_bytes(b"\x89PNG\r\n\x1a\nvalid-png-bytes")

    exportar_dashboard_json(
        analytical,
        clan_tag="#2C8UR0G0L",
        output_path=destino,
    )
    payload = json.loads(destino.read_text(encoding="utf-8"))
    assert payload["clan_summary"]["clan_badge_path"] == "./data/clan-badge.png"

    # Arquivo vazio (0 bytes) não deve ser exposto como brasão válido
    badge.write_bytes(b"")
    exportar_dashboard_json(
        analytical,
        clan_tag="#2C8UR0G0L",
        output_path=destino,
    )
    payload_empty = json.loads(destino.read_text(encoding="utf-8"))
    assert payload_empty["clan_summary"]["clan_badge_path"] == ""


def test_exportar_dashboard_json_respeita_timezone_customizado(tmp_path):
    analytical = modelar_dados_analiticos(pd.DataFrame(columns=DADOS_COLUMNS))
    instante_utc = datetime(2026, 7, 15, 23, 30, 0, tzinfo=timezone.utc)

    destino_default = tmp_path / "default.json"
    exportar_dashboard_json(
        analytical,
        clan_tag="#TEST123",
        output_path=destino_default,
        generated_at=instante_utc,
    )
    assert json.loads(destino_default.read_text(encoding="utf-8"))["generated_at"] == "2026-07-15T20:30:00-03:00"

    destino_utc = tmp_path / "utc.json"
    exportar_dashboard_json(
        analytical,
        clan_tag="#TEST123",
        output_path=destino_utc,
        generated_at=instante_utc,
        tz="UTC",
    )
    assert json.loads(destino_utc.read_text(encoding="utf-8"))["generated_at"] == "2026-07-15T23:30:00+00:00"

    destino_lisbon = tmp_path / "lisbon.json"
    exportar_dashboard_json(
        analytical,
        clan_tag="#TEST123",
        output_path=destino_lisbon,
        generated_at=instante_utc,
        tz="Europe/Lisbon",
    )
    assert json.loads(destino_lisbon.read_text(encoding="utf-8"))["generated_at"] == "2026-07-16T00:30:00+01:00"

