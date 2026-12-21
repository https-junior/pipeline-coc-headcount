"""Orquestração do pipeline diário com revogação garantida da chave temporária."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Callable

from src.coc_auth import obter_token_dinamico, revogar_chave_dinamica
from src.coc_client import CoCClient
from src.config import PipelineConfig, load_config
from src.sheets_loader import carregar_datasets_no_sheets
from src.transformer import transformar_tudo

logger = logging.getLogger(__name__)


def run_pipeline(
    config: PipelineConfig | None = None,
    *,
    now_dt: datetime | None = None,
    auth_fn: Callable = obter_token_dinamico,
    revoke_fn: Callable = revogar_chave_dinamica,
    coc_client_cls: type[CoCClient] = CoCClient,
    sheets_loader_fn: Callable = carregar_datasets_no_sheets,
) -> dict[str, bool]:
    """Executa autenticação, coleta enriquecida, transformação, carga e revogação."""
    cfg = config or load_config()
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
        )

        logger.info("Enviando carga para o Google Sheets...")
        resultado = sheets_loader_fn(
            datasets,
            spreadsheet_id=cfg.spreadsheet_id,
            gcp_credentials_json=cfg.gcp_credentials_json,
            gcp_credentials_path=cfg.gcp_credentials_path,
        )
        logger.info("Pipeline finalizado: %s", resultado)
        return resultado
    finally:
        try:
            revoke_fn(chave_temp.session, chave_temp.key_id, timeout=cfg.http_timeout)
        finally:
            chave_temp.session.close()
