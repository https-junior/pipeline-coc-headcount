"""Testes de preservação de DADOS, tipagem pós-merge e montagem de SNAPSHOTS_ENRIQUECIDOS/CLA_META_RAW."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from src.config import (
    CLA_META_RAW_COLUMNS,
    CLA_META_RAW_COLUMN_TYPES,
    DADOS_COLUMNS,
    DADOS_COLUMN_TYPES,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES,
)
from src.transformer import calcular_taxa_doacao, dataframe_to_rows, transformar_tudo


@pytest.mark.parametrize(
    ("doacoes", "recebidas", "esperado"),
    [
        (0, 0, 0.0),
        (50, 0, 1.0),
        (0, 50, 0.0),
        (100, 30, 3.3333),
        (1500, 500, 3.0),
    ],
)
def test_calcular_taxa_doacao(doacoes, recebidas, esperado):
    assert calcular_taxa_doacao(doacoes, recebidas) == esperado


def test_dados_preserva_17_colunas_exatas_e_tipagem_int_pos_merge(
    sample_clan_payload,
    sample_current_war_payload,
    sample_league_group_payload,
    sample_cwl_wars_payload,
    sample_capital_payload,
    sample_players_payload,
):
    agora_utc = datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc)  # 19:17:05 BRT
    ds = transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra=sample_current_war_payload,
        dados_liga_grupo=sample_league_group_payload,
        guerras_cwl=sample_cwl_wars_payload,
        dados_capital=sample_capital_payload,
        perfis_jogadores=sample_players_payload,
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=agora_utc,
    )

    assert ds.dados.columns.tolist() == DADOS_COLUMNS
    assert len(DADOS_COLUMNS) == 17
    assert ds.data_coleta == "2026-12-21 19:17:05"
    assert ds.data_tratada == "2026-12-21"

    rows = dataframe_to_rows(ds.dados, DADOS_COLUMN_TYPES)
    assert len(rows) == 3

    by_tag = {row[DADOS_COLUMNS.index("TAG")]: dict(zip(DADOS_COLUMNS, row)) for row in rows}
    alpha = by_tag["#AAA111"]
    bravo = by_tag["#BBB222"]
    charlie = by_tag["#CCC333"]

    # Verifica que todas as colunas inteiras são int nativo (não float!) mesmo após left merge
    for col, col_type in DADOS_COLUMN_TYPES.items():
        if col_type == "int":
            for rec in (alpha, bravo, charlie):
                assert type(rec[col]) is int, f"Coluna {col} esperava int, recebeu {type(rec[col])}"
        elif col_type == "float":
            for rec in (alpha, bravo, charlie):
                assert type(rec[col]) is float

    assert alpha["CARGO"] == "LÍDER"
    assert alpha["ATAQUES_GUERRA"] == 2
    assert alpha["ESTRELAS_GUERRA"] == 5
    assert alpha["DESTRUIÇÃO_GUERRA"] == 185
    assert alpha["ATAQUES_LIGA"] == 2
    assert alpha["ESTRELAS_LIGA"] == 5
    assert alpha["DESTRUIÇÃO_LIGA"] == 178
    assert alpha["ATAQUES_CAPITAL"] == 6
    assert alpha["OURO_CAPITAL"] == 14500

    assert bravo["CARGO"] == "COLÍDER"
    assert bravo["TAXA_DOAÇÃO"] == 1.0
    assert bravo["ATAQUES_CAPITAL"] == 0  # ausente no left merge -> int 0
    assert bravo["OURO_CAPITAL"] == 0

    assert charlie["CARGO"] == "MEMBRO"
    assert charlie["TAXA_DOAÇÃO"] == 0.0
    assert charlie["ATAQUES_GUERRA"] == 0
    assert charlie["ATAQUES_LIGA"] == 0
    assert charlie["ATAQUES_CAPITAL"] == 2


def test_snapshots_enriquecidos_e_tolerancia_a_falha_em_players(
    sample_clan_payload,
    sample_current_war_payload,
    sample_league_group_payload,
    sample_cwl_wars_payload,
    sample_capital_payload,
    sample_players_payload,
):
    agora_utc = datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc)
    ds = transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra=sample_current_war_payload,
        dados_liga_grupo=sample_league_group_payload,
        guerras_cwl=sample_cwl_wars_payload,
        dados_capital=sample_capital_payload,
        perfis_jogadores=sample_players_payload,
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=agora_utc,
    )

    assert ds.snapshots_enriquecidos.columns.tolist() == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    rows = dataframe_to_rows(ds.snapshots_enriquecidos, SNAPSHOTS_ENRIQUECIDOS_COLUMN_TYPES)
    by_tag = {
        row[SNAPSHOTS_ENRIQUECIDOS_COLUMNS.index("TAG")]: dict(zip(SNAPSHOTS_ENRIQUECIDOS_COLUMNS, row))
        for row in rows
    }

    alpha = by_tag["#AAA111"]
    assert alpha["DATA_COLETA"] == "2026-12-21 19:17:05"
    assert alpha["DATA_TRATADA"] == "2026-12-21"
    assert alpha["CV"] == 16
    assert alpha["LIGA_TROFEUS"] == "Titan League 25"  # via leagueTier
    assert alpha["RANK_CLA"] == 1
    assert alpha["GUERRA_ESTADO"] == "inWar"
    assert alpha["GUERRA_END_TIME"] == "20261222T180000.000Z"
    assert alpha["ESCALADO_GUERRA"] == 1
    assert alpha["GUERRA_LIMITE_ATAQUES"] == 2
    assert alpha["LIGA_TEMPORADA"] == "2026-12"
    assert alpha["LIGA_DIAS_ESCALADO"] == 2  # warEnded + inWar; preparation ignorada
    assert alpha["CAPITAL_START_TIME"] == "20261218T070000.000Z"
    assert alpha["CAPITAL_ESTADO"] == "ended"
    assert alpha["CAPITAL_LIMITE_ATAQUES"] == 6  # 5 + 1
    assert alpha["ESCUDO_GUERRA"] == "in"
    assert type(alpha["ESTRELAS_GUERRA_TOTAL"]) is int and alpha["ESTRELAS_GUERRA_TOTAL"] == 950
    assert (
        type(alpha["CONTRIBUICAO_CAPITAL_TOTAL"]) is int
        and alpha["CONTRIBUICAO_CAPITAL_TOTAL"] == 420000
    )
    assert type(alpha["PONTOS_JOGOS_CLA"]) is int and alpha["PONTOS_JOGOS_CLA"] == 84500

    # Bravo teve falha individual em /players/{tag} -> "" em vez de 0/NaN; demais campos preservados
    bravo = by_tag["#BBB222"]
    assert bravo["LIGA_TROFEUS"] == "Master League I"  # fallback legado "league"
    assert bravo["ESCALADO_GUERRA"] == 1
    assert bravo["LIGA_DIAS_ESCALADO"] == 1  # escalado mesmo com 0 ataques
    assert bravo["CAPITAL_LIMITE_ATAQUES"] == 0
    assert bravo["ESCUDO_GUERRA"] == ""
    assert bravo["ESTRELAS_GUERRA_TOTAL"] == ""
    assert bravo["CONTRIBUICAO_CAPITAL_TOTAL"] == ""
    assert bravo["PONTOS_JOGOS_CLA"] == ""

    # Charlie não está escalado na guerra nem na CWL, e perfil não tem 'Games Champion' -> 0
    charlie = by_tag["#CCC333"]
    assert charlie["LIGA_TROFEUS"] == ""
    assert charlie["ESCALADO_GUERRA"] == 0
    assert charlie["GUERRA_LIMITE_ATAQUES"] == 0
    assert charlie["LIGA_DIAS_ESCALADO"] == 0
    assert charlie["CAPITAL_LIMITE_ATAQUES"] == 5
    assert charlie["ESCUDO_GUERRA"] == "out"
    assert type(charlie["ESTRELAS_GUERRA_TOTAL"]) is int and charlie["ESTRELAS_GUERRA_TOTAL"] == 120
    assert type(charlie["PONTOS_JOGOS_CLA"]) is int and charlie["PONTOS_JOGOS_CLA"] == 0


def test_cla_meta_raw_uma_linha_diaria(sample_clan_payload):
    agora_utc = datetime(2026, 12, 21, 22, 17, 5, tzinfo=timezone.utc)
    ds = transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra={"state": "notInWar"},
        dados_liga_grupo=None,
        guerras_cwl=[],
        dados_capital=None,
        perfis_jogadores={},
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=agora_utc,
    )

    assert ds.cla_meta.columns.tolist() == CLA_META_RAW_COLUMNS
    rows = dataframe_to_rows(ds.cla_meta, CLA_META_RAW_COLUMN_TYPES)
    assert len(rows) == 1
    meta = dict(zip(CLA_META_RAW_COLUMNS, rows[0]))
    assert meta == {
        "DATA_COLETA": "2026-12-21 19:17:05",
        "DATA_TRATADA": "2026-12-21",
        "CLAN_TAG": "#2C8UR0G0L",
        "CLAN_NOME": "Clã Teste",
        "CLAN_LEVEL": 15,
        "CLAN_POINTS": 32100,
        "CLAN_CAPITAL_POINTS": 1850,
        "WAR_WIN_STREAK": 4,
        "WAR_LEAGUE": "Crystal League III",
        "QTD_MEMBROS": 3,
    }
    assert type(meta["CLAN_LEVEL"]) is int
    assert type(meta["QTD_MEMBROS"]) is int


@pytest.mark.parametrize(
    ("tz", "esperado_coleta", "esperado_tratada"),
    [
        (None, "2026-07-15 20:30:05", "2026-07-15"),
        ("UTC", "2026-07-15 23:30:05", "2026-07-15"),
        ("Europe/Lisbon", "2026-07-16 00:30:05", "2026-07-16"),
    ],
)
def test_transformar_tudo_respeita_timezone_customizado(
    sample_clan_payload,
    tz,
    esperado_coleta,
    esperado_tratada,
):
    dt_utc = datetime(2026, 7, 15, 23, 30, 5, tzinfo=timezone.utc)
    ds = transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra={"state": "notInWar"},
        dados_liga_grupo=None,
        guerras_cwl=[],
        dados_capital=None,
        perfis_jogadores={},
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=dt_utc,
        tz=tz,
    )
    assert ds.data_coleta == esperado_coleta
    assert ds.data_tratada == esperado_tratada
    assert ds.dados["DATA_COLETA"].unique().tolist() == [esperado_coleta]
    assert ds.snapshots_enriquecidos["DATA_TRATADA"].unique().tolist() == [esperado_tratada]
    assert ds.cla_meta["DATA_TRATADA"].unique().tolist() == [esperado_tratada]

