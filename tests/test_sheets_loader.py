"""Testes de credenciais em memória, open_by_key, validação de cabeçalhos e idempotência diária."""

from __future__ import annotations

from datetime import datetime, timezone
import json

import gspread
import pytest

from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    CLA_META_RAW_COLUMNS,
    DADOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
)
from src.sheets_loader import (
    HeaderValidationError,
    carregar_datasets_no_sheets,
    criar_cliente_gspread,
    extrair_data_iso,
)
from src.transformer import transformar_tudo
from tests.conftest import FakeGspreadClient, FakeSpreadsheet, FakeWorksheet


def _make_datasets(sample_clan_payload, sample_players_payload, day: int = 21):
    dt = datetime(2026, 12, day, 22, 17, 5, tzinfo=timezone.utc)
    return transformar_tudo(
        dados_cla=sample_clan_payload,
        dados_guerra={"state": "notInWar"},
        dados_liga_grupo=None,
        guerras_cwl=[],
        dados_capital=None,
        perfis_jogadores=sample_players_payload,
        clan_tag="#2C8UR0G0L",
        data_coleta_dt=dt,
    )


def test_criar_cliente_gspread_em_memoria(monkeypatch):
    captured = {}

    def fake_from_dict(info):
        captured["info"] = info
        return "CLIENT_IN_MEMORY"

    monkeypatch.setattr(gspread, "service_account_from_dict", fake_from_dict)
    raw = json.dumps({"type": "service_account", "project_id": "demo"})
    result = criar_cliente_gspread(gcp_credentials_json=raw, gcp_credentials_path="nao_existe.json")
    assert result == "CLIENT_IN_MEMORY"
    assert captured["info"]["project_id"] == "demo"


def test_criar_cliente_gspread_fallback_local(monkeypatch, tmp_path):
    cred_file = tmp_path / "credenciais.json"
    cred_file.write_text("{}", encoding="utf-8")
    captured = {}

    def fake_from_file(filename):
        captured["filename"] = filename
        return "CLIENT_FROM_FILE"

    monkeypatch.setattr(gspread, "service_account", fake_from_file)
    result = criar_cliente_gspread(gcp_credentials_json=None, gcp_credentials_path=str(cred_file))
    assert result == "CLIENT_FROM_FILE"
    assert captured["filename"] == str(cred_file)


def test_criar_cliente_gspread_json_invalido_nao_vaza_segredo():
    with pytest.raises(ValueError, match="JSON inválido") as exc_info:
        criar_cliente_gspread(gcp_credentials_json="SECRET_RAW_CONTENT{")
    assert "SECRET_RAW_CONTENT" not in str(exc_info.value)


def test_criar_cliente_gspread_ausente():
    with pytest.raises(RuntimeError, match="Credenciais GCP não encontradas"):
        criar_cliente_gspread(gcp_credentials_json=None, gcp_credentials_path="/caminho/inexistente.json")


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("2026-12-21 19:17:05", "2026-12-21"),
        ("2026-12-21", "2026-12-21"),
        ("21/12/2026", "2026-12-21"),
        ("", None),
        ("invalido", None),
    ],
)
def test_extrair_data_iso(valor, esperado):
    assert extrair_data_iso(valor) == esperado


def test_carregar_datasets_cria_abas_novas_e_usa_open_by_key_e_raw(
    sample_clan_payload,
    sample_players_payload,
):
    datasets = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[list(DADOS_COLUMNS)])
    spreadsheet = FakeSpreadsheet({ABA_DADOS: ws_dados})
    gc = FakeGspreadClient({"SHEET_ID_123": spreadsheet})

    resultado = carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID_123", gc=gc)

    assert gc.opened_by_key == ["SHEET_ID_123"]
    assert gc.opened_by_name == []
    assert resultado == {
        ABA_DADOS: True,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }
    assert ws_dados.append_calls[0][1] == "RAW"
    assert spreadsheet.worksheets[ABA_SNAPSHOTS_ENRIQUECIDOS].rows[0] == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    assert spreadsheet.worksheets[ABA_CLA_META_RAW].rows[0] == CLA_META_RAW_COLUMNS
    assert len(spreadsheet.worksheets[ABA_CLA_META_RAW].rows) == 2  # cabeçalho + 1 linha diária

    # Reexecução no mesmo dia é idempotente e não duplica nenhuma aba
    resultado_repetido = carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID_123", gc=gc)
    assert resultado_repetido == {
        ABA_DADOS: False,
        ABA_SNAPSHOTS_ENRIQUECIDOS: False,
        ABA_CLA_META_RAW: False,
    }
    assert len(ws_dados.rows) == 4  # cabeçalho + 3 membros
    assert len(spreadsheet.worksheets[ABA_SNAPSHOTS_ENRIQUECIDOS].rows) == 4
    assert len(spreadsheet.worksheets[ABA_CLA_META_RAW].rows) == 2


def test_idempotencia_parcial_e_novo_dia(sample_clan_payload, sample_players_payload):
    datasets_dia_21 = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    linha_existente_dados = [""] * 16 + ["2026-12-21 04:46:55"]
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[list(DADOS_COLUMNS), linha_existente_dados])
    spreadsheet = FakeSpreadsheet({ABA_DADOS: ws_dados})
    gc = FakeGspreadClient({"SHEET_ID_123": spreadsheet})

    # DADOS já tem dia 21 -> pula; abas novas ainda não têm -> cria e insere
    res1 = carregar_datasets_no_sheets(datasets_dia_21, spreadsheet_id="SHEET_ID_123", gc=gc)
    assert res1 == {
        ABA_DADOS: False,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }

    # Dia 22 -> insere em todas as abas
    datasets_dia_22 = _make_datasets(sample_clan_payload, sample_players_payload, day=22)
    res2 = carregar_datasets_no_sheets(datasets_dia_22, spreadsheet_id="SHEET_ID_123", gc=gc)
    assert res2 == {
        ABA_DADOS: True,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }


def test_validacao_cabecalho_bloqueia_insercao_em_dados_divergente(
    sample_clan_payload,
    sample_players_payload,
):
    datasets = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    cabecalho_errado = list(DADOS_COLUMNS) + ["COLUNA_EXTRA"]
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[cabecalho_errado])
    spreadsheet = FakeSpreadsheet({ABA_DADOS: ws_dados})
    gc = FakeGspreadClient({"SHEET_ID_123": spreadsheet})

    with pytest.raises(HeaderValidationError, match="DADOS"):
        carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID_123", gc=gc)
    assert ws_dados.append_calls == []


def test_validacao_cabecalho_bloqueia_insercao_em_snapshots_divergente(
    sample_clan_payload,
    sample_players_payload,
):
    datasets = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[list(DADOS_COLUMNS)])
    ws_enr = FakeWorksheet(ABA_SNAPSHOTS_ENRIQUECIDOS, rows=[["ERRADO", "CABECALHO"]])
    spreadsheet = FakeSpreadsheet({ABA_DADOS: ws_dados, ABA_SNAPSHOTS_ENRIQUECIDOS: ws_enr})
    gc = FakeGspreadClient({"SHEET_ID_123": spreadsheet})

    with pytest.raises(HeaderValidationError, match=ABA_SNAPSHOTS_ENRIQUECIDOS):
        carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID_123", gc=gc)
    assert ws_enr.append_calls == []


def test_ler_abas_brutas_e_materializar_modelo_e_limpar_filtro(
    sample_clan_payload,
    sample_players_payload,
):
    from src.analytics import modelar_dados_analiticos
    from src.config import (
        ABA_DIM_MEMBROS,
        ABA_FATO_EVENTOS,
        ABA_FATO_SEMANAL,
        ABA_RESUMO_CLA,
        DIM_MEMBROS_COLUMNS,
    )
    from src.sheets_loader import (
        ler_abas_brutas,
        limpar_filtro_basico_aba,
        materializar_modelo_analitico,
    )

    datasets = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    ws_dados = FakeWorksheet(ABA_DADOS, rows=[list(DADOS_COLUMNS)], sheet_id=0)
    spreadsheet = FakeSpreadsheet(
        {ABA_DADOS: ws_dados},
        basic_filters={ABA_DADOS: {"range": {"endColumnIndex": 17, "endRowIndex": 151}}},
    )
    gc = FakeGspreadClient({"SHEET_ID_123": spreadsheet})
    carregar_datasets_no_sheets(datasets, spreadsheet_id="SHEET_ID_123", gc=gc)

    df_dados, df_snaps, df_meta = ler_abas_brutas(spreadsheet)
    assert len(df_dados) == 3
    assert len(df_snaps) == 3
    assert len(df_meta) == 1

    analytical = modelar_dados_analiticos(df_dados, df_snaps, df_meta)
    res_mat = materializar_modelo_analitico(spreadsheet, analytical, limpar_filtro_dados=True)
    assert res_mat["filtro_dados_limpo"] is True
    assert ABA_DADOS not in spreadsheet.basic_filters
    assert len(ws_dados.rows) == 4  # dados de DADOS preservados!
    assert res_mat[ABA_DIM_MEMBROS] == 3
    assert res_mat[ABA_FATO_SEMANAL] == 3
    assert res_mat[ABA_RESUMO_CLA] == 1
    assert spreadsheet.worksheets[ABA_DIM_MEMBROS].rows[0] == DIM_MEMBROS_COLUMNS
    assert spreadsheet.worksheets[ABA_DIM_MEMBROS].update_calls[0][2] == "RAW"
    assert ABA_FATO_EVENTOS in spreadsheet.worksheets

    # Segunda limpeza de filtro é no-op
    assert limpar_filtro_basico_aba(spreadsheet, ABA_DADOS) is False


def test_carregar_datasets_cria_aba_dados_automaticamente_e_idempotente(
    sample_clan_payload,
    sample_players_payload,
):
    datasets = _make_datasets(sample_clan_payload, sample_players_payload, day=21)
    spreadsheet = FakeSpreadsheet({"Página1": FakeWorksheet("Página1")})
    gc = FakeGspreadClient({"NEW_SHEET_ID": spreadsheet})

    resultado = carregar_datasets_no_sheets(datasets, spreadsheet_id="NEW_SHEET_ID", gc=gc)

    assert resultado == {
        ABA_DADOS: True,
        ABA_SNAPSHOTS_ENRIQUECIDOS: True,
        ABA_CLA_META_RAW: True,
    }
    assert ABA_DADOS in spreadsheet.worksheets
    ws_dados = spreadsheet.worksheets[ABA_DADOS]
    assert ws_dados.rows[0] == DADOS_COLUMNS
    assert len(ws_dados.rows) == 4  # cabeçalho + 3 membros
    assert ws_dados.append_calls[0][1] == "RAW"
    assert spreadsheet.worksheets[ABA_SNAPSHOTS_ENRIQUECIDOS].rows[0] == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    assert spreadsheet.worksheets[ABA_CLA_META_RAW].rows[0] == CLA_META_RAW_COLUMNS

    # Reexecução no mesmo dia é idempotente em todas as 3 abas (incluindo DADOS)
    repetido = carregar_datasets_no_sheets(datasets, spreadsheet_id="NEW_SHEET_ID", gc=gc)
    assert repetido == {
        ABA_DADOS: False,
        ABA_SNAPSHOTS_ENRIQUECIDOS: False,
        ABA_CLA_META_RAW: False,
    }
    assert len(ws_dados.rows) == 4


def test_ler_abas_brutas_em_planilha_nova_retorna_dataframes_vazios_e_valida_cabecalho():
    from src.analytics import modelar_dados_analiticos
    from src.sheets_loader import ler_abas_brutas

    planilha_nova = FakeSpreadsheet({"Página1": FakeWorksheet("Página1")})
    df_dados, df_snaps, df_meta = ler_abas_brutas(planilha_nova)

    assert df_dados.empty and df_dados.columns.tolist() == DADOS_COLUMNS
    assert df_snaps.empty and df_snaps.columns.tolist() == SNAPSHOTS_ENRIQUECIDOS_COLUMNS
    assert df_meta.empty and df_meta.columns.tolist() == CLA_META_RAW_COLUMNS

    analytical = modelar_dados_analiticos(df_dados, df_snaps, df_meta)
    assert analytical.dim_membros.empty
    assert analytical.fato_semanal.empty
    assert analytical.fato_eventos.empty
    assert analytical.resumo_cla.empty

    # Se DADOS existir com cabeçalho divergente, validação estrita continua bloqueando
    planilha_invalida = FakeSpreadsheet({ABA_DADOS: FakeWorksheet(ABA_DADOS, rows=[["ERRADO"]])})
    with pytest.raises(HeaderValidationError, match="DADOS"):
        ler_abas_brutas(planilha_invalida)
