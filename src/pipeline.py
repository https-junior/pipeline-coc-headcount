"""Orquestração do pipeline diário (coleta, modelagem analítica e export JSON)."""

from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
from typing import Any, Callable

import gspread

from src.analytics import modelar_dados_analiticos
from src.coc_auth import obter_token_dinamico, revogar_chave_dinamica
from src.coc_client import CoCClient, baixar_brasao_cla
from src.config import PipelineConfig, load_config
from src.dashboard_export import exportar_dashboard_json
from src.sheets_loader import (
    carregar_datasets_no_sheets,
    criar_cliente_gspread,
    ler_abas_brutas,
    materializar_modelo_analitico,
)
from src.transformer import transformar_tudo

logger = logging.getLogger(__name__)


def run_modeling(
    config: PipelineConfig | None = None,
    *,
    now_dt: datetime | None = None,
    gc: gspread.Client | None = None,
    write_sheets: bool = True,
    write_json: bool = True,
    dashboard_path: str | None = None,
    badge_path: str | None = None,
) -> dict[str, Any]:
    """Lê abas brutas do Sheets, executa modelagem/deduplicação e exporta abas + JSON."""
    cfg = config or load_config()
    client = gc or criar_cliente_gspread(
        gcp_credentials_json=cfg.gcp_credentials_json,
        gcp_credentials_path=cfg.gcp_credentials_path,
    )
    planilha = client.open_by_key(cfg.spreadsheet_id)

    logger.info("Lendo abas brutas (DADOS, SNAPSHOTS_ENRIQUECIDOS, CLA_META_RAW)...")
    df_dados, df_snapshots, df_cla_meta = ler_abas_brutas(planilha)

    logger.info("Executando modelagem analítica e cálculo do Clan Health Score...")
    analytical = modelar_dados_analiticos(
        df_dados,
        df_snapshots,
        df_cla_meta,
        health_config=cfg.health_score,
        tz=cfg.tz,
    )

    resultado: dict[str, Any] = {
        "sheets": None,
        "dashboard_json": None,
        "dedup_totals": dict(analytical.dedup_totals),
        "rows": {
            "DIM_MEMBROS": len(analytical.dim_membros),
            "FATO_SEMANAL": len(analytical.fato_semanal),
            "FATO_EVENTOS": len(analytical.fato_eventos),
            "RESUMO_CLA": len(analytical.resumo_cla),
        },
    }

    if write_sheets:
        logger.info("Materializando abas analíticas no Google Sheets...")
        resultado["sheets"] = materializar_modelo_analitico(
            planilha,
            analytical,
            limpar_filtro_dados=True,
        )

    if write_json:
        destino = dashboard_path or cfg.dashboard_json_path
        badge_destino = (
            badge_path
            if badge_path is not None
            else (cfg.clan_badge_path if dashboard_path is None else None)
        )
        logger.info("Exportando dashboard JSON para %s...", destino)
        caminho = exportar_dashboard_json(
            analytical,
            clan_tag=cfg.clan_tag,
            health_config=cfg.health_score,
            output_path=destino,
            generated_at=now_dt,
            badge_path=badge_destino,
            tz=cfg.tz,
        )
        resultado["dashboard_json"] = str(caminho)

    logger.info("Modelagem concluída: %s", resultado["rows"])
    return resultado


def run_pipeline(
    config: PipelineConfig | None = None,
    *,
    now_dt: datetime | None = None,
    auth_fn: Callable = obter_token_dinamico,
    revoke_fn: Callable = revogar_chave_dinamica,
    coc_client_cls: type[CoCClient] = CoCClient,
    badge_download_fn: Callable = baixar_brasao_cla,
    sheets_loader_fn: Callable = carregar_datasets_no_sheets,
    modeling_fn: Callable = run_modeling,
    only_model: bool = False,
    skip_model: bool = False,
    write_sheets: bool = True,
    write_json: bool = True,
    dashboard_path: str | None = None,
    badge_path: str | None = None,
) -> dict[str, Any]:
    """Executa coleta diária + modelagem analítica + export JSON (ou somente modelagem)."""
    cfg = config or load_config()

    if only_model:
        logger.info("Modo --only-model ativo: pulando autenticação e coleta na API CoC.")
        model_kwargs: dict[str, Any] = {
            "now_dt": now_dt,
            "write_sheets": write_sheets,
            "write_json": write_json,
            "dashboard_path": dashboard_path,
        }
        if badge_path is not None:
            model_kwargs["badge_path"] = badge_path
        return {
            "coleta": None,
            "modelagem": modeling_fn(cfg, **model_kwargs),
        }

    chave_temp = auth_fn(
        cfg.supercell_email,
        cfg.supercell_password,
        timeout=cfg.http_timeout,
    )

    try:
        with coc_client_cls(
            chave_temp.token,
            cfg.clan_tag,
            timeout=cfg.http_timeout,
            max_retries=cfg.http_max_retries,
            backoff_factor=cfg.http_backoff_factor,
        ) as coc:
            logger.info("Coletando dados do clã e eventos...")
            dados_cla = coc.get_clan()
            dados_guerra = coc.get_current_war()
            dados_liga_grupo = coc.get_league_group()
            guerras_cwl = coc.get_cwl_wars(dados_liga_grupo)
            dados_capital = coc.get_capital_raid_seasons(limit=1)

            tags_membros = [
                str(m["tag"])
                for m in dados_cla.get("memberList") or []
                if isinstance(m, dict) and m.get("tag")
            ]
            logger.info("Coletando perfis individuais de %d membro(s)...", len(tags_membros))
            perfis_jogadores = coc.get_players(tags_membros)

        badge_destino = badge_path or (
            str(Path(dashboard_path).parent / "clan-badge.png")
            if dashboard_path
            else cfg.clan_badge_path
        )
        try:
            badge_download_fn(
                dados_cla,
                output_path=badge_destino,
                timeout=cfg.http_timeout,
            )
        except Exception as exc:  # pragma: no cover - proteção extra contra falhas inesperadas
            logger.warning(
                "Erro inesperado ao baixar brasão do clã (%s); seguindo pipeline normalmente.",
                exc.__class__.__name__,
            )

        logger.info("Transformando dados para DADOS, SNAPSHOTS_ENRIQUECIDOS e CLA_META_RAW...")
        datasets = transformar_tudo(
            dados_cla=dados_cla,
            dados_guerra=dados_guerra,
            dados_liga_grupo=dados_liga_grupo,
            guerras_cwl=guerras_cwl,
            dados_capital=dados_capital,
            perfis_jogadores=perfis_jogadores,
            clan_tag=cfg.clan_tag,
            data_coleta_dt=now_dt,
            tz=cfg.tz,
        )

        logger.info("Enviando carga bruta para o Google Sheets...")
        resultado_coleta = sheets_loader_fn(
            datasets,
            spreadsheet_id=cfg.spreadsheet_id,
            gcp_credentials_json=cfg.gcp_credentials_json,
            gcp_credentials_path=cfg.gcp_credentials_path,
        )

        resultado_modelagem = None
        if not skip_model:
            model_kwargs = {
                "now_dt": now_dt,
                "write_sheets": write_sheets,
                "write_json": write_json,
                "dashboard_path": dashboard_path,
            }
            if badge_path is not None:
                model_kwargs["badge_path"] = badge_path
            resultado_modelagem = modeling_fn(cfg, **model_kwargs)

        resultado = {"coleta": resultado_coleta, "modelagem": resultado_modelagem}
        logger.info("Pipeline finalizado: %s", resultado)
        return resultado
    finally:
        try:
            revoke_fn(chave_temp.session, chave_temp.key_id, timeout=cfg.http_timeout)
        finally:
            chave_temp.session.close()
