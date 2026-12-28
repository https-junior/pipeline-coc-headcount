"""Testes unitários de deduplicação, backfill histórico, regras de guerra e Health Score."""

from __future__ import annotations

import pandas as pd
import pytest

from src.analytics import modelar_dados_analiticos, parse_float, parse_int
from src.config import (
    CLA_META_RAW_COLUMNS,
    DADOS_COLUMNS,
    HealthScoreConfig,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
)


def _dados_row(
    *,
    nome: str = "Player",
    tag: str,
    cargo: str = "MEMBRO",
    nivel: int = 120,
    trofeus: int = 1000,
    doacoes: int = 0,
    recebidas: int = 0,
    taxa: object = 0.0,
    wa: int = 0,
    ws: int = 0,
    wd: int = 0,
    la: int = 0,
    ls: int = 0,
    ld: int = 0,
    ca: int = 0,
    cg: int = 0,
    data_coleta: str,
) -> dict:
    return {
        "NOME": nome,
        "TAG": tag,
        "CARGO": cargo,
        "NÍVEL": nivel,
        "TROFÉUS": trofeus,
        "DOAÇÕES": doacoes,
        "DOAÇÕES_RECEBIDAS": recebidas,
        "TAXA_DOAÇÃO": taxa,
        "ATAQUES_GUERRA": wa,
        "ESTRELAS_GUERRA": ws,
        "DESTRUIÇÃO_GUERRA": wd,
        "ATAQUES_LIGA": la,
        "ESTRELAS_LIGA": ls,
        "DESTRUIÇÃO_LIGA": ld,
        "ATAQUES_CAPITAL": ca,
        "OURO_CAPITAL": cg,
        "DATA_COLETA": data_coleta,
    }


def _snap_row(
    *,
    data_coleta: str,
    data_tratada: str,
    tag: str,
    cv: int = 14,
    liga_trofeus: str = "Titan League",
    rank_cla: int = 1,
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
    estrelas_total: int | None = 500,
    capital_total: int | None = 100000,
    pontos_jogos: int | None = None,
) -> dict:
    return {
        "DATA_COLETA": data_coleta,
        "DATA_TRATADA": data_tratada,
        "TAG": tag,
        "CV": cv,
        "LIGA_TROFEUS": liga_trofeus,
        "RANK_CLA": rank_cla,
        "GUERRA_ESTADO": guerra_estado,
        "GUERRA_END_TIME": guerra_end_time,
        "ESCALADO_GUERRA": escalado_guerra,
        "GUERRA_LIMITE_ATAQUES": guerra_limite,
        "LIGA_TEMPORADA": liga_temporada,
        "LIGA_DIAS_ESCALADO": liga_dias_escalado,
        "CAPITAL_START_TIME": capital_start_time,
        "CAPITAL_ESTADO": capital_estado,
        "CAPITAL_LIMITE_ATAQUES": capital_limite,
        "ESCUDO_GUERRA": escudo_guerra,
        "ESTRELAS_GUERRA_TOTAL": estrelas_total,
        "CONTRIBUICAO_CAPITAL_TOTAL": capital_total,
        "PONTOS_JOGOS_CLA": pontos_jogos,
    }


def test_parse_helpers_pt_br():
    assert parse_float("1,9896") == pytest.approx(1.9896)
    assert parse_float("1.234,56") == pytest.approx(1234.56)
    assert parse_int("1337") == 1337
    assert parse_int("") == 0


def test_capital_deduplicacao_4_dias_e_unificacao_backfill_oficial():
    # Sex 2026-12-18 (0/0/0), Sáb 19, Dom 20 (backfill) e Seg 21 (snapshot oficial com mesmo startTime).
    # Também inclui #BBB que ataca no Sáb e sai antes da Seg, e um dia Sex pré-reset (2026-12-11? testado em bloco separado).
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", ca=0, cg=0, data_coleta="2026-12-18 04:05:00"),
            _dados_row(tag="#BBB", ca=0, cg=0, data_coleta="2026-12-18 04:05:00"),
            _dados_row(tag="#AAA", ca=4, cg=9000, data_coleta="2026-12-19 04:00:00"),
            _dados_row(tag="#BBB", ca=6, cg=14000, data_coleta="2026-12-19 04:00:00"),
            _dados_row(tag="#AAA", ca=6, cg=13500, data_coleta="2026-12-20 04:00:00"),
            _dados_row(tag="#AAA", ca=6, cg=13500, data_coleta="2026-12-21 04:46:55"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps = pd.DataFrame(
        [
            _snap_row(
                data_coleta="2026-12-21 12:13:46",  # timestamp diferente do DADOS!
                data_tratada="2026-12-21",
                tag="#AAA",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ended",
                capital_limite=6,
            )
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )

    res = modelar_dados_analiticos(dados, snaps)
    cap_ev = res.fato_eventos[res.fato_eventos["TIPO_EVENTO"] == "CAPITAL"]

    assert cap_ev["EVENTO_ID"].unique().tolist() == ["CAPITAL_2026-12-18"]
    assert cap_ev["ORIGEM_ID"].unique().tolist() == ["OFICIAL"]
    assert len(cap_ev) == 2
    assert res.dedup_totals["capital_raids_count"] == 1
    assert res.dedup_totals["capital_attacks"] == 12
    assert res.dedup_totals["capital_gold"] == 27500

    # Em FATO_SEMANAL, a raid pertence exclusivamente à semana 2026-W51; W52 (Seg 21) tem 0 possíveis
    w51 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W51"]
    w52 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W52"]
    assert int(w51["ATAQUES_CAPITAL"].sum()) == 12
    assert int(w51["OURO_CAPITAL"].sum()) == 27500
    assert int(w52["CAPITAL_ATAQUES_POSSIVEIS"].sum()) == 0
    assert pd.isna(w52.iloc[0]["APROVEITAMENTO_CAPITAL_PCT"])


def test_capital_sexta_madrugada_pre_reset_nao_cria_raid_falsa():
    # Raid 2026-09-04 repete até Sex 2026-09-11 (coleta antes das 04:00 BRT); nova raid só aparece no Sáb 12
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", ca=6, cg=12000, data_coleta="2026-09-07 03:30:00"),
            _dados_row(tag="#AAA", ca=6, cg=12000, data_coleta="2026-09-10 03:30:00"),
            _dados_row(tag="#AAA", ca=6, cg=12000, data_coleta="2026-09-11 03:30:00"),
            _dados_row(tag="#AAA", ca=3, cg=6000, data_coleta="2026-09-12 03:30:00"),
            _dados_row(tag="#AAA", ca=6, cg=13000, data_coleta="2026-09-14 03:30:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    res = modelar_dados_analiticos(dados)
    cap_ev = res.fato_eventos[res.fato_eventos["TIPO_EVENTO"] == "CAPITAL"]
    assert cap_ev["EVENTO_ID"].tolist() == ["CAPITAL_2026-09-04", "CAPITAL_2026-09-11"]
    assert cap_ev["OURO_CAPITAL"].tolist() == [12000, 13000]


def test_capital_membro_novo_segunda_pos_encerramento_nao_penalizado():
    # Raid Sex 2026-12-18..Seg 2026-12-21 (encerra 04:00 BRT):
    # - #AAA ataca tarde no domingo (só aparece na coleta de Seg 21 com estado 'ended') -> contabilizado em W51
    # - #BBB esteve presente no Dom 20 ('ongoing') e não atacou -> elegível (6 possíveis, 0 ataques) em W51
    # - #NEW entra na Seg 21 à tarde (já com estado 'ended') -> NÃO deve aparecer em W51 nem ser penalizado
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", ca=0, cg=0, data_coleta="2026-12-20 14:17:00"),
            _dados_row(tag="#BBB", ca=0, cg=0, data_coleta="2026-12-20 14:17:00"),
            _dados_row(tag="#AAA", ca=6, cg=14000, data_coleta="2026-12-21 14:17:00"),
            _dados_row(tag="#BBB", ca=0, cg=0, data_coleta="2026-12-21 14:17:00"),
            _dados_row(tag="#NEW", ca=0, cg=0, data_coleta="2026-12-21 14:17:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps = pd.DataFrame(
        [
            _snap_row(
                data_coleta="2026-12-20 14:17:00",
                data_tratada="2026-12-20",
                tag="#AAA",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ongoing",
                capital_limite=6,
            ),
            _snap_row(
                data_coleta="2026-12-20 14:17:00",
                data_tratada="2026-12-20",
                tag="#BBB",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ongoing",
                capital_limite=0,
            ),
            _snap_row(
                data_coleta="2026-12-21 14:17:00",
                data_tratada="2026-12-21",
                tag="#AAA",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ended",
                capital_limite=6,
            ),
            _snap_row(
                data_coleta="2026-12-21 14:17:00",
                data_tratada="2026-12-21",
                tag="#BBB",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ended",
                capital_limite=0,
            ),
            _snap_row(
                data_coleta="2026-12-21 14:17:00",
                data_tratada="2026-12-21",
                tag="#NEW",
                capital_start_time="20261218T070000.000Z",
                capital_estado="ended",
                capital_limite=0,
            ),
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )

    res = modelar_dados_analiticos(dados, snaps)
    w51 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W51"].set_index("TAG")
    w52 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W52"].set_index("TAG")

    # #AAA teve os ataques tardios de domingo contabilizados em W51
    assert int(w51.loc["#AAA", "ATAQUES_CAPITAL"]) == 6
    assert int(w51.loc["#AAA", "CAPITAL_ATAQUES_POSSIVEIS"]) == 6
    assert int(w51.loc["#AAA", "OURO_CAPITAL"]) == 14000

    # #BBB esteve no domingo com raid 'ongoing' e não atacou -> elegível com 0/6 em W51
    assert int(w51.loc["#BBB", "ATAQUES_CAPITAL"]) == 0
    assert int(w51.loc["#BBB", "CAPITAL_ATAQUES_POSSIVEIS"]) == 6

    # #NEW entrou na segunda com raid já 'ended' -> não aparece em W51 e tem 0 possíveis em W52
    assert "#NEW" not in w51.index
    assert int(w52.loc["#NEW", "CAPITAL_ATAQUES_POSSIVEIS"]) == 0
    assert pd.isna(w52.loc["#NEW", "APROVEITAMENTO_CAPITAL_PCT"])


def test_cwl_deduplicacao_12_dias_atravessando_duas_semanas():
    # 2026-11-04..08 (W45: chega a 5 ataques), 09..10 (W46: chega a 7 ataques), 11..15 (W46 repetido)
    rows = []
    atks_seq = [
        ("2026-11-04", 1, 3, 100),
        ("2026-11-05", 2, 6, 200),
        ("2026-11-06", 3, 8, 280),
        ("2026-11-07", 4, 11, 380),
        ("2026-11-08", 5, 13, 460),
        ("2026-11-09", 6, 16, 560),
        ("2026-11-10", 7, 19, 660),
        ("2026-11-11", 7, 19, 660),
        ("2026-11-12", 7, 19, 660),
        ("2026-11-13", 7, 19, 660),
        ("2026-11-14", 7, 19, 660),
        ("2026-11-15", 7, 19, 660),
    ]
    for d, la, ls, ld in atks_seq:
        rows.append(_dados_row(tag="#AAA", la=la, ls=ls, ld=ld, data_coleta=f"{d} 05:00:00"))

    res = modelar_dados_analiticos(pd.DataFrame(rows, columns=DADOS_COLUMNS))
    cwl_ev = res.fato_eventos[res.fato_eventos["TIPO_EVENTO"] == "LIGA"]
    assert len(cwl_ev) == 1
    assert cwl_ev.iloc[0]["EVENTO_ID"] == "LIGA_2026-11"
    assert int(cwl_ev.iloc[0]["ATAQUES"]) == 7
    assert int(cwl_ev.iloc[0]["ESTRELAS"]) == 19
    assert cwl_ev.iloc[0]["DATA_FIM"] == "2026-11-10"

    w45 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W45"].iloc[0]
    w46 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W46"].iloc[0]
    assert int(w45["ATAQUES_LIGA"]) == 5
    assert int(w45["ESTRELAS_LIGA"]) == 13
    assert int(w46["ATAQUES_LIGA"]) == 2
    assert int(w46["ESTRELAS_LIGA"]) == 6
    assert int(res.fato_semanal["ATAQUES_LIGA"].sum()) == int(cwl_ev["ATAQUES"].sum())
    assert int(res.fato_semanal["ESTRELAS_LIGA"].sum()) == int(cwl_ev["ESTRELAS"].sum())


def test_cwl_aproveitamento_backfill_usa_limite_7_e_oficial_usa_dias_escalado():
    # 1) Backfill sem snapshots: #AAA faz 7 ataques (100%) e #BBB faz 5 ataques (5/7 = 71.4%)
    dados_bf = pd.DataFrame(
        [
            _dados_row(tag="#AAA", la=5, ls=14, ld=480, data_coleta="2026-11-08 05:00:00"),
            _dados_row(tag="#BBB", la=3, ls=8, ld=270, data_coleta="2026-11-08 05:00:00"),
            _dados_row(tag="#AAA", la=7, ls=20, ld=680, data_coleta="2026-11-10 05:00:00"),
            _dados_row(tag="#BBB", la=5, ls=13, ld=450, data_coleta="2026-11-10 05:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    res_bf = modelar_dados_analiticos(dados_bf)
    cwl_bf = res_bf.fato_eventos[res_bf.fato_eventos["TIPO_EVENTO"] == "LIGA"].set_index("TAG")

    assert int(cwl_bf.loc["#AAA", "LIMITE_ATAQUES"]) == 7
    assert float(cwl_bf.loc["#AAA", "APROVEITAMENTO_PCT"]) == pytest.approx(100.0)
    assert int(cwl_bf.loc["#BBB", "LIMITE_ATAQUES"]) == 7
    assert float(cwl_bf.loc["#BBB", "APROVEITAMENTO_PCT"]) == pytest.approx(71.4)
    assert int(res_bf.fato_semanal["LIGA_ATAQUES_POSSIVEIS"].sum()) == int(cwl_bf["LIMITE_ATAQUES"].sum())

    # 2) Oficial com snapshot: #AAA escalado 4 dias e faz 4 ataques (100%); #BBB escalado 7 e faz 5 (71.4%)
    dados_of = pd.DataFrame(
        [
            _dados_row(tag="#AAA", la=4, ls=12, ld=400, data_coleta="2026-12-10 05:00:00"),
            _dados_row(tag="#BBB", la=5, ls=13, ld=450, data_coleta="2026-12-10 05:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps_of = pd.DataFrame(
        [
            _snap_row(
                data_coleta="2026-12-10 05:00:00",
                data_tratada="2026-12-10",
                tag="#AAA",
                liga_temporada="2026-12",
                liga_dias_escalado=4,
            ),
            _snap_row(
                data_coleta="2026-12-10 05:00:00",
                data_tratada="2026-12-10",
                tag="#BBB",
                liga_temporada="2026-12",
                liga_dias_escalado=7,
            ),
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )
    res_of = modelar_dados_analiticos(dados_of, snaps_of)
    cwl_of = res_of.fato_eventos[res_of.fato_eventos["TIPO_EVENTO"] == "LIGA"].set_index("TAG")

    assert int(cwl_of.loc["#AAA", "LIMITE_ATAQUES"]) == 4
    assert float(cwl_of.loc["#AAA", "APROVEITAMENTO_PCT"]) == pytest.approx(100.0)
    assert int(cwl_of.loc["#BBB", "LIMITE_ATAQUES"]) == 7
    assert float(cwl_of.loc["#BBB", "APROVEITAMENTO_PCT"]) == pytest.approx(71.4)


def test_guerra_preparation_ignorada_e_inwar_warended_deduplicada():
    # Dia 15: preparation com ESCALADO_GUERRA=1 e 0 ataques -> NÃO gera evento nem penaliza!
    # Dia 16: inWar (mesmo endTime) com #AAA=1 atk, #BBB=0 atk -> penaliza #BBB
    # Dia 17: warEnded (mesmo endTime) com #AAA=2 atk, #BBB=0 atk -> mesmo evento, sem duplicar
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", doacoes=250, data_coleta="2026-12-15 10:00:00"),
            _dados_row(tag="#BBB", doacoes=250, data_coleta="2026-12-15 10:00:00"),
            _dados_row(tag="#AAA", wa=1, ws=3, wd=100, doacoes=250, data_coleta="2026-12-16 10:00:00"),
            _dados_row(tag="#BBB", wa=0, ws=0, wd=0, doacoes=250, data_coleta="2026-12-16 10:00:00"),
            _dados_row(tag="#AAA", wa=2, ws=6, wd=200, doacoes=250, data_coleta="2026-12-17 10:00:00"),
            _dados_row(tag="#BBB", wa=0, ws=0, wd=0, doacoes=250, data_coleta="2026-12-17 10:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps = pd.DataFrame(
        [
            _snap_row(
                data_coleta="2026-12-15 10:00:00",
                data_tratada="2026-12-15",
                tag="#AAA",
                guerra_estado="preparation",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
            _snap_row(
                data_coleta="2026-12-15 10:00:00",
                data_tratada="2026-12-15",
                tag="#BBB",
                guerra_estado="preparation",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
            _snap_row(
                data_coleta="2026-12-16 10:00:00",
                data_tratada="2026-12-16",
                tag="#AAA",
                guerra_estado="inWar",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
            _snap_row(
                data_coleta="2026-12-16 10:00:00",
                data_tratada="2026-12-16",
                tag="#BBB",
                guerra_estado="inWar",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
            _snap_row(
                data_coleta="2026-12-17 10:00:00",
                data_tratada="2026-12-17",
                tag="#AAA",
                guerra_estado="warEnded",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
            _snap_row(
                data_coleta="2026-12-17 10:00:00",
                data_tratada="2026-12-17",
                tag="#BBB",
                guerra_estado="warEnded",
                guerra_end_time="20261217T180000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
            ),
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )

    # 1) Somente dia em preparation -> zero eventos de guerra e zero penalização
    only_prep = modelar_dados_analiticos(dados.iloc[:2], snaps.iloc[:2])
    assert len(only_prep.fato_eventos[only_prep.fato_eventos["TIPO_EVENTO"] == "GUERRA"]) == 0
    assert int(only_prep.fato_semanal["GUERRA_ATAQUES_POSSIVEIS"].sum()) == 0
    assert all(pd.isna(v) for v in only_prep.fato_semanal["APROVEITAMENTO_GUERRA_PCT"].tolist())
    assert only_prep.fato_semanal["HEALTH_SCORE_SEMANAL"].tolist() == [100.0, 100.0]

    # 2) Transição preparation -> inWar -> warEnded -> 1 único evento, #AAA 100%, #BBB 0%
    full = modelar_dados_analiticos(dados, snaps)
    war_ev = full.fato_eventos[full.fato_eventos["TIPO_EVENTO"] == "GUERRA"]
    assert war_ev["EVENTO_ID"].unique().tolist() == ["GUERRA_20261217T180000.000Z"]
    assert war_ev["DATA_INICIO"].unique().tolist() == ["2026-12-16"]
    by_tag = full.fato_semanal.set_index("TAG")
    assert float(by_tag.loc["#AAA", "APROVEITAMENTO_GUERRA_PCT"]) == 100.0
    assert float(by_tag.loc["#BBB", "APROVEITAMENTO_GUERRA_PCT"]) == 0.0
    assert float(by_tag.loc["#AAA", "HEALTH_SCORE_SEMANAL"]) == 100.0
    assert float(by_tag.loc["#BBB", "HEALTH_SCORE_SEMANAL"]) < 100.0


def test_reset_mensal_doacoes_e_drop_individual_e_taxa_ptbr():
    dados = pd.DataFrame(
        [
            # Temporada 2026-11
            _dados_row(tag="#AAA", doacoes=100, recebidas=50, taxa="2,0000", data_coleta="2026-11-28 05:00:00"),
            _dados_row(tag="#BBB", doacoes=80, recebidas=40, taxa="2,0000", data_coleta="2026-11-28 05:00:00"),
            _dados_row(tag="#CCC", doacoes=50, recebidas=20, taxa="2,5000", data_coleta="2026-11-28 05:00:00"),
            # #BBB sai e volta no mesmo dia (drop individual = 1/3 < 50% do clã)
            _dados_row(tag="#AAA", doacoes=150, recebidas=50, taxa="3,0000", data_coleta="2026-11-29 05:00:00"),
            _dados_row(tag="#BBB", doacoes=20, recebidas=10, taxa="2,0000", data_coleta="2026-11-29 05:00:00"),
            _dados_row(tag="#CCC", doacoes=50, recebidas=20, taxa="2,5000", data_coleta="2026-11-29 05:00:00"),
            # Reset coletivo em 2026-11-30 (temporada 2026-12)
            _dados_row(tag="#AAA", doacoes=0, recebidas=0, taxa="0", data_coleta="2026-11-30 05:00:00"),
            _dados_row(tag="#BBB", doacoes=0, recebidas=0, taxa="0", data_coleta="2026-11-30 05:00:00"),
            _dados_row(tag="#CCC", doacoes=0, recebidas=0, taxa="0", data_coleta="2026-11-30 05:00:00"),
            _dados_row(tag="#AAA", doacoes=60, recebidas=30, taxa="2,0000", data_coleta="2026-12-01 05:00:00"),
            _dados_row(tag="#BBB", doacoes=10, recebidas=20, taxa="0,5000", data_coleta="2026-12-01 05:00:00"),
            _dados_row(tag="#CCC", doacoes=0, recebidas=0, taxa="0", data_coleta="2026-12-01 05:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    res = modelar_dados_analiticos(dados)
    assert [s["season"] for s in res.donation_seasons] == ["2026-11", "2026-12"]
    assert res.donation_seasons[0]["total_donations"] == 300  # #AAA: 150, #BBB: 80 + 20 = 100, #CCC: 50
    assert res.donation_seasons[1]["total_donations"] == 70
    assert res.donation_seasons[1]["is_current"] is True

    # W49: recebidas=50, 2 doadores -> meta=100 (piso), limiar=20: #AAA ativo (60), #BBB inativo (10)
    w49 = res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W49"].set_index("TAG")
    assert int(w49.loc["#AAA", "ATIVO_DOACAO"]) == 1
    assert int(w49.loc["#AAA", "ATIVO_GERAL"]) == 1
    assert int(w49.loc["#BBB", "ATIVO_DOACAO"]) == 0
    assert int(w49.loc["#BBB", "ATIVO_GERAL"]) == 0


def test_backfill_sem_snapshots_dim_membros_retornos_e_gap_de_coleta():
    # Dias coletados: 10, 11, 13 (12 NÃO coletado -> não pode contar como retorno!), 14 (AAA ausente), 15 (AAA retorna)
    dados = pd.DataFrame(
        [
            _dados_row(nome="AlphaOld", cargo="MEMBRO", tag="#AAA", data_coleta="2026-10-10 05:00:00"),
            _dados_row(nome="Bravo", cargo="LÍDER", tag="#BBB", data_coleta="2026-10-10 05:00:00"),
            _dados_row(nome="AlphaOld", cargo="MEMBRO", tag="#AAA", data_coleta="2026-10-11 05:00:00"),
            _dados_row(nome="Bravo", cargo="LÍDER", tag="#BBB", data_coleta="2026-10-11 05:00:00"),
            _dados_row(nome="AlphaNew", cargo="ANCIÃO", tag="#AAA", data_coleta="2026-10-13 05:00:00"),
            _dados_row(nome="Bravo", cargo="LÍDER", tag="#BBB", data_coleta="2026-10-13 05:00:00"),
            _dados_row(nome="Bravo", cargo="LÍDER", tag="#BBB", data_coleta="2026-10-14 05:00:00"),
            _dados_row(nome="AlphaNew", cargo="COLÍDER", tag="#AAA", data_coleta="2026-10-15 05:00:00"),
            _dados_row(nome="Bravo", cargo="LÍDER", tag="#BBB", data_coleta="2026-10-15 05:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    res_none = modelar_dados_analiticos(dados, df_snapshots=None, df_cla_meta=None)
    res_empty = modelar_dados_analiticos(
        dados,
        df_snapshots=pd.DataFrame(columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS),
        df_cla_meta=pd.DataFrame(columns=CLA_META_RAW_COLUMNS),
    )
    assert len(res_none.dim_membros) == 2
    assert len(res_empty.dim_membros) == 2

    dim = res_none.dim_membros.set_index("TAG")
    assert dim.loc["#AAA", "NOME_ATUAL"] == "AlphaNew"
    assert dim.loc["#AAA", "CARGO_ATUAL"] == "COLÍDER"
    assert int(dim.loc["#AAA", "QTD_RETORNOS"]) == 1
    assert int(dim.loc["#AAA", "DIAS_NO_CLA_TOTAL"]) == 4
    assert int(dim.loc["#AAA", "DIAS_CONSECUTIVOS_ATUAIS"]) == 1
    assert int(dim.loc["#BBB", "QTD_RETORNOS"]) == 0
    assert int(dim.loc["#BBB", "DIAS_CONSECUTIVOS_ATUAIS"]) == 5


def test_jogos_cla_delta_ignora_saldo_inicial_e_tolera_none():
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", data_coleta="2026-12-20 05:00:00"),
            _dados_row(tag="#AAA", data_coleta="2026-12-21 05:00:00"),
            _dados_row(tag="#AAA", data_coleta="2026-12-22 05:00:00"),
            _dados_row(tag="#BBB", data_coleta="2026-12-20 05:00:00"),
            _dados_row(tag="#BBB", data_coleta="2026-12-21 05:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps = pd.DataFrame(
        [
            _snap_row(data_coleta="2026-12-20 05:00:00", data_tratada="2026-12-20", tag="#AAA", pontos_jogos=50000),
            _snap_row(data_coleta="2026-12-21 05:00:00", data_tratada="2026-12-21", tag="#AAA", pontos_jogos=54000),
            _snap_row(data_coleta="2026-12-22 05:00:00", data_tratada="2026-12-22", tag="#AAA", pontos_jogos=54000),
            _snap_row(data_coleta="2026-12-20 05:00:00", data_tratada="2026-12-20", tag="#BBB", pontos_jogos=None),
            _snap_row(data_coleta="2026-12-21 05:00:00", data_tratada="2026-12-21", tag="#BBB", pontos_jogos=12000),
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )
    res = modelar_dados_analiticos(dados, snaps)
    jg = res.fato_eventos[res.fato_eventos["TIPO_EVENTO"] == "JOGOS_CLA"]
    assert len(jg) == 1
    assert jg.iloc[0]["TAG"] == "#AAA"
    assert int(jg.iloc[0]["PONTOS_JOGOS_CLA"]) == 4000


def test_health_score_redistribuicao_limites_e_semana_incompleta():
    # Semana W50 completa (4 dias): #AAA doa 0 (inativo), #BBB doa 100 (ativo)
    # Semana W51 incompleta (1 dia): #AAA ainda 0 -> NÃO deve incrementar streak para 2
    rows = []
    for d in ("2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"):
        rows.append(_dados_row(tag="#AAA", doacoes=0, data_coleta=f"{d} 05:00:00"))
        rows.append(_dados_row(tag="#BBB", doacoes=100 if d == "2026-12-11" else 0, data_coleta=f"{d} 05:00:00"))
    rows.append(_dados_row(tag="#AAA", doacoes=0, data_coleta="2026-12-14 05:00:00"))
    rows.append(_dados_row(tag="#BBB", doacoes=0, data_coleta="2026-12-14 05:00:00"))

    cfg = HealthScoreConfig(
        peso_doacoes=50.0,
        peso_guerra=0.0,
        peso_liga=0.0,
        peso_capital=0.0,
        peso_consistencia=50.0,
        meta_doacoes_min=200,
        meta_doacoes_max=200,
        limiar_ativo_doacao_pct=0.25,  # limiar = 50
    )
    res = modelar_dados_analiticos(pd.DataFrame(rows, columns=DADOS_COLUMNS), health_config=cfg)
    dim = res.dim_membros.set_index("TAG")
    assert int(dim.loc["#AAA", "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR"]) == 1
    assert int(dim.loc["#BBB", "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR"]) == 0
    # W50 de #BBB: doações = 100/200 = 50, consistência = 100 -> média 50/50 = 75.0
    w50_b = res.fato_semanal[
        (res.fato_semanal["SEMANA_ISO"] == "2026-W50") & (res.fato_semanal["TAG"] == "#BBB")
    ].iloc[0]
    assert float(w50_b["HEALTH_SCORE_SEMANAL"]) == 75.0
    assert float(dim.loc["#BBB", "HEALTH_SCORE_ATUAL"]) == 75.0
    assert all(0.0 <= float(s) <= 100.0 for s in res.fato_semanal["HEALTH_SCORE_SEMANAL"].tolist())


def test_modelar_dados_analiticos_respeita_timezone_em_timestamps_api():
    dados = pd.DataFrame(
        [
            _dados_row(tag="#AAA", wa=2, ws=6, wd=200, ca=6, cg=12000, data_coleta="2026-07-17 12:00:00"),
        ],
        columns=DADOS_COLUMNS,
    )
    snaps = pd.DataFrame(
        [
            _snap_row(
                data_coleta="2026-07-17 12:00:00",
                data_tratada="2026-07-17",
                tag="#AAA",
                guerra_estado="warEnded",
                guerra_end_time="20260717T233000.000Z",
                escalado_guerra=1,
                guerra_limite=2,
                capital_start_time="20260717T013000.000Z",
                capital_estado="ongoing",
                capital_limite=6,
            )
        ],
        columns=SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    )

    # America/Sao_Paulo (UTC-3): 2026-07-17T23:30Z -> 2026-07-17; 2026-07-17T01:30Z -> 2026-07-16
    res_br = modelar_dados_analiticos(dados, snaps)
    war_br = res_br.fato_eventos[res_br.fato_eventos["TIPO_EVENTO"] == "GUERRA"].iloc[0]
    cap_br = res_br.fato_eventos[res_br.fato_eventos["TIPO_EVENTO"] == "CAPITAL"].iloc[0]
    assert war_br["DATA_FIM"] == "2026-07-17"
    assert cap_br["EVENTO_ID"] == "CAPITAL_2026-07-16"

    # UTC: ambas permanecem em 2026-07-17
    res_utc = modelar_dados_analiticos(dados, snaps, tz="UTC")
    war_utc = res_utc.fato_eventos[res_utc.fato_eventos["TIPO_EVENTO"] == "GUERRA"].iloc[0]
    cap_utc = res_utc.fato_eventos[res_utc.fato_eventos["TIPO_EVENTO"] == "CAPITAL"].iloc[0]
    assert war_utc["DATA_FIM"] == "2026-07-17"
    assert cap_utc["EVENTO_ID"] == "CAPITAL_2026-07-17"

    # Europe/Lisbon (WEST UTC+1 em julho): 2026-07-17T23:30Z -> 2026-07-18; 2026-07-17T01:30Z -> 2026-07-17
    res_pt = modelar_dados_analiticos(dados, snaps, tz="Europe/Lisbon")
    war_pt = res_pt.fato_eventos[res_pt.fato_eventos["TIPO_EVENTO"] == "GUERRA"].iloc[0]
    cap_pt = res_pt.fato_eventos[res_pt.fato_eventos["TIPO_EVENTO"] == "CAPITAL"].iloc[0]
    assert war_pt["DATA_FIM"] == "2026-07-18"
    assert cap_pt["EVENTO_ID"] == "CAPITAL_2026-07-17"



# ---------------------------------------------------------------------------
# Meta de doações dinâmica e limiar ativo
# ---------------------------------------------------------------------------


def _fato_semana(membros: dict, dias=("2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"), cfg=None):
    """membros: tag -> (doacoes, recebidas). Primeiro dia zerado; valores finais no último dia."""
    rows = []
    for d in dias:
        for tag, (doa, rec) in membros.items():
            final = d == dias[-1]
            rows.append(
                _dados_row(
                    tag=tag,
                    doacoes=doa if final else 0,
                    recebidas=rec if final else 0,
                    data_coleta=f"{d} 05:00:00",
                )
            )
    res = modelar_dados_analiticos(pd.DataFrame(rows, columns=DADOS_COLUMNS), health_config=cfg)
    return res, res.fato_semanal[res.fato_semanal["SEMANA_ISO"] == "2026-W50"].set_index("TAG")


def test_meta_doacoes_piso_100():
    _, w = _fato_semana({"#A": (30, 30), "#B": (30, 30), "#C": (30, 30)})
    assert set(w["META_DOACOES_SEMANA"]) == {100}
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {20}


def test_meta_doacoes_intermediaria_arredondada():
    membros = {f"#M{i:02d}": (10, 82) for i in range(24)}
    membros["#M24"] = (10, 93)  # total recebidas = 24*82 + 93 = 2061
    _, w = _fato_semana(membros)
    assert set(w["META_DOACOES_SEMANA"]) == {124}  # 1.5 * 2061/25 = 123.66
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {25}


def test_meta_doacoes_teto_250():
    _, w = _fato_semana({"#A": (5, 1000), "#B": (5, 1000)})
    assert set(w["META_DOACOES_SEMANA"]) == {250}
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {50}


def test_meta_doacoes_fallback_sem_doadores_ou_sem_recebidas():
    _, w = _fato_semana({"#A": (0, 500), "#B": (0, 0)})
    assert set(w["META_DOACOES_SEMANA"]) == {100}
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {20}
    _, w = _fato_semana({"#A": (50, 0), "#B": (60, 0)})
    assert set(w["META_DOACOES_SEMANA"]) == {100}
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {20}


def test_meta_doacoes_semana_parcial_aplica_formula_e_preserva_protecao():
    res, w = _fato_semana(
        {"#A": (10, 150), "#B": (10, 150), "#C": (0, 0)},
        dias=("2026-12-08", "2026-12-09"),
    )
    assert set(w["META_DOACOES_SEMANA"]) == {225}  # 1.5 * 300/2, sem forçar piso
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {45}
    dim = res.dim_membros.set_index("TAG")
    assert int(dim.loc["#C", "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR"]) == 0


def test_doadores_ativos_sem_circularidade():
    # A não doa (fora do denominador); B doa abaixo do limiar (dentro); C acima.
    _, w = _fato_semana({"#A": (0, 0), "#B": (10, 100), "#C": (200, 200)})
    assert set(w["META_DOACOES_SEMANA"]) == {225}  # 1.5 * 300/2 (denominador = 2)
    assert set(w["LIMIAR_ATIVO_DOACAO_SEMANA"]) == {45}
    assert int(w.loc["#A", "ATIVO_DOACAO"]) == 0
    assert int(w.loc["#B", "ATIVO_DOACAO"]) == 0
    assert int(w.loc["#C", "ATIVO_DOACAO"]) == 1


def test_nota_pilar_doacoes_e_transicao_do_limiar():
    cfg = HealthScoreConfig(
        peso_doacoes=100.0,
        peso_guerra=0.0,
        peso_liga=0.0,
        peso_capital=0.0,
        peso_consistencia=0.0,
    )
    _, w = _fato_semana({"#A": (19, 0), "#B": (20, 0), "#C": (300, 0)}, cfg=cfg)
    assert set(w["META_DOACOES_SEMANA"]) == {100}
    assert int(w.loc["#A", "ATIVO_DOACAO"]) == 0
    assert int(w.loc["#B", "ATIVO_DOACAO"]) == 1
    assert int(w.loc["#A", "ATIVO_GERAL"]) == 0
    assert int(w.loc["#B", "ATIVO_GERAL"]) == 1
    assert float(w.loc["#A", "HEALTH_SCORE_SEMANAL"]) == 19.0
    assert float(w.loc["#B", "HEALTH_SCORE_SEMANAL"]) == 20.0
    assert float(w.loc["#C", "HEALTH_SCORE_SEMANAL"]) == 100.0


def test_dataset_vazio_preserva_colunas_meta_e_limiar():
    res = modelar_dados_analiticos(pd.DataFrame(columns=DADOS_COLUMNS))
    for col in ("META_DOACOES_SEMANA", "LIMIAR_ATIVO_DOACAO_SEMANA"):
        assert col in res.fato_semanal.columns
        assert pd.api.types.is_integer_dtype(res.fato_semanal[col])
