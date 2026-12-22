"""Orquestração do pipeline diário (coleta, persistência PostgreSQL, modelagem e export JSON)."""

from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
import re
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import unquote, urlsplit

from src.analytics import modelar_dados_analiticos
from src.coc_auth import obter_token_dinamico, revogar_chave_dinamica
from src.coc_client import CoCClient, baixar_brasao_cla
from src.config import (
    ABA_CLA_META_RAW,
    ABA_DADOS,
    ABA_SNAPSHOTS_ENRIQUECIDOS,
    PipelineConfig,
    load_config,
)
from src.dashboard_export import exportar_dashboard_json
from src.postgres_loader import (
    aplicar_migrations,
    carregar_datasets_no_postgres,
    criar_conexao,
    finalizar_etl_run,
    iniciar_etl_run,
    ler_tabelas_brutas,
    materializar_modelo_analitico_postgres,
)
from src.transformer import transformar_tudo

logger = logging.getLogger(__name__)

_PG_URI_CRED_RE = re.compile(r"(postgres(?:ql)?://)([^@\s/]+)@", re.IGNORECASE)


def _coletar_segredos_config(cfg: PipelineConfig) -> tuple[str, ...]:
    """Reúne valores sensíveis conhecidos para redação em logs, exceções e bronze.etl_runs."""
    candidatos: list[str] = [cfg.database_url, cfg.supercell_password]
    try:
        parsed = urlsplit(cfg.database_url)
        if parsed.password:
            candidatos.append(parsed.password)
            decoded = unquote(parsed.password)
            if decoded:
                candidatos.append(decoded)
    except ValueError:
        pass
    unicos = {c for c in candidatos if c and c.strip()}
    return tuple(sorted(unicos, key=len, reverse=True))


def sanitizar_mensagem_erro(
    mensagem: str,
    segredos: Sequence[str | None] = (),
    *,
    max_len: int = 1000,
) -> str:
    """Remove segredos conhecidos e credenciais em URIs PostgreSQL de mensagens de erro."""
    texto = str(mensagem or "")
    for segredo in sorted((s for s in segredos if s), key=len, reverse=True):
        for variante in (segredo, segredo.strip()):
            if variante:
                texto = texto.replace(variante, "[REDACTED]")
    texto = _PG_URI_CRED_RE.sub(r"\1[REDACTED]@", texto)
    if len(texto) > max_len:
        return texto[: max_len - 3] + "..."
    return texto


def _construir_excecao_sanitizada(
    exc: Exception,
    segredos: Sequence[str | None],
) -> Exception | None:
    """Retorna nova exceção sanitizada caso a mensagem original contenha segredo."""
    original = str(exc)
    verificado = sanitizar_mensagem_erro(original, segredos, max_len=len(original) + 100)
    if verificado == original:
        return None
    safe_msg = sanitizar_mensagem_erro(original, segredos)
    if isinstance(exc, ValueError):
        return ValueError(safe_msg)
    if isinstance(exc, RuntimeError):
        return RuntimeError(safe_msg)
    return RuntimeError(f"{exc.__class__.__name__}: {safe_msg}")


def _abrir_conexao_segura(
    conn_factory: Callable[..., Any],
    database_url: str,
    segredos: Sequence[str | None],
) -> Any:
    """Abre conexão com o PostgreSQL garantindo que falhas nunca vazem DATABASE_URL."""
    try:
        return conn_factory(database_url)
    except Exception as exc:
        exc_segura = _construir_excecao_sanitizada(exc, segredos)
        if exc_segura is not None:
            raise exc_segura from None
        raise


def _marcar_etl_falha(
    conn: Any,
    run_id: int,
    *,
    rows_bronze: int,
    rows_gold: int,
    error_message: str,
    data_tratada: str | None,
    segredos: Sequence[str | None],
) -> None:
    """Registra falha em bronze.etl_runs sem mascarar a exceção original."""
    try:
        finalizar_etl_run(
            conn,
            run_id,
            status="FAILED",
            rows_bronze=rows_bronze,
            rows_gold=rows_gold,
            error_message=error_message,
            data_tratada=data_tratada,
        )
    except Exception as update_exc:
        detalhe = sanitizar_mensagem_erro(str(update_exc), segredos)
        logger.warning(
            "Não foi possível atualizar bronze.etl_runs (run_id=%s) para FAILED: %s",
            run_id,
            detalhe,
        )


def run_modeling(
    config: PipelineConfig | None = None,
    *,
    now_dt: datetime | None = None,
    conn: Any | None = None,
    conn_factory: Callable[..., Any] = criar_conexao,
    migrations_fn: Callable[..., Any] = aplicar_migrations,
    write_db: bool = True,
    write_json: bool = True,
    dashboard_path: str | None = None,
    badge_path: str | None = None,
    record_etl_run: bool = True,
    apply_migrations: bool = True,
) -> dict[str, Any]:
    """Lê bronze do PostgreSQL, executa modelagem/deduplicação e exporta gold + JSON."""
    cfg = config or load_config()
    segredos = _coletar_segredos_config(cfg)
    owns_conn = conn is None
    db_conn = (
        conn
        if conn is not None
        else _abrir_conexao_segura(conn_factory, cfg.database_url, segredos)
    )

    etl_run_id: int | None = None
    rows_gold = 0
    data_tratada_ref: str | None = None

    try:
        if apply_migrations:
            migrations_fn(db_conn)

        if record_etl_run and write_db:
            etl_run_id = iniciar_etl_run(db_conn, clan_tag=cfg.clan_tag, mode="only_model")

        logger.info("Lendo tabelas brutas (bronze) no PostgreSQL...")
        df_dados, df_snapshots, df_cla_meta = ler_tabelas_brutas(db_conn, clan_tag=cfg.clan_tag)

        logger.info("Executando modelagem analítica e cálculo do Clan Health Score...")
        analytical = modelar_dados_analiticos(
            df_dados,
            df_snapshots,
            df_cla_meta,
            health_config=cfg.health_score,
            tz=cfg.tz,
        )

        if not analytical.resumo_cla.empty:
            data_tratada_ref = str(analytical.resumo_cla["DATA_TRATADA"].max()) or None

        resultado: dict[str, Any] = {
            "db": None,
            "dashboard_json": None,
            "etl_run_id": etl_run_id,
            "dedup_totals": dict(analytical.dedup_totals),
            "rows": {
                "DIM_MEMBROS": len(analytical.dim_membros),
                "FATO_SEMANAL": len(analytical.fato_semanal),
                "FATO_EVENTOS": len(analytical.fato_eventos),
                "RESUMO_CLA": len(analytical.resumo_cla),
            },
        }

        if write_db:
            logger.info("Materializando camada analítica (gold) no PostgreSQL...")
            resultado["db"] = materializar_modelo_analitico_postgres(
                db_conn,
                analytical,
                clan_tag=cfg.clan_tag,
            )
            rows_gold = sum(resultado["db"].values())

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

        if etl_run_id is not None:
            finalizar_etl_run(
                db_conn,
                etl_run_id,
                status="SUCCESS",
                rows_bronze=0,
                rows_gold=rows_gold,
                data_tratada=data_tratada_ref,
            )

        logger.info("Modelagem concluída: %s", resultado["rows"])
        return resultado
    except Exception as exc:
        error_msg = sanitizar_mensagem_erro(f"{exc.__class__.__name__}: {exc}", segredos)
        if etl_run_id is not None:
            _marcar_etl_falha(
                db_conn,
                etl_run_id,
                rows_bronze=0,
                rows_gold=rows_gold,
                error_message=error_msg,
                data_tratada=data_tratada_ref,
                segredos=segredos,
            )
        exc_segura = _construir_excecao_sanitizada(exc, segredos)
        if exc_segura is not None:
            raise exc_segura from None
        raise
    finally:
        if owns_conn and db_conn is not None:
            db_conn.close()


def run_pipeline(
    config: PipelineConfig | None = None,
    *,
    now_dt: datetime | None = None,
    conn: Any | None = None,
    conn_factory: Callable[..., Any] = criar_conexao,
    migrations_fn: Callable[..., Any] = aplicar_migrations,
    auth_fn: Callable = obter_token_dinamico,
    revoke_fn: Callable = revogar_chave_dinamica,
    coc_client_cls: type[CoCClient] = CoCClient,
    badge_download_fn: Callable = baixar_brasao_cla,
    db_loader_fn: Callable = carregar_datasets_no_postgres,
    modeling_fn: Callable = run_modeling,
    only_model: bool = False,
    skip_model: bool = False,
    write_db: bool = True,
    write_json: bool = True,
    dashboard_path: str | None = None,
    badge_path: str | None = None,
) -> dict[str, Any]:
    """Executa coleta diária + persistência PostgreSQL + modelagem + export JSON (ou somente modelagem)."""
    cfg = config or load_config()
    segredos = _coletar_segredos_config(cfg)

    if only_model:
        logger.info("Modo --only-model ativo: pulando autenticação e coleta na API CoC.")
        model_kwargs: dict[str, Any] = {
            "now_dt": now_dt,
            "write_db": write_db,
            "write_json": write_json,
            "dashboard_path": dashboard_path,
        }
        if conn is not None:
            model_kwargs["conn"] = conn
        if conn_factory is not criar_conexao:
            model_kwargs["conn_factory"] = conn_factory
        if migrations_fn is not aplicar_migrations:
            model_kwargs["migrations_fn"] = migrations_fn
        if badge_path is not None:
            model_kwargs["badge_path"] = badge_path
        resultado_modelagem = modeling_fn(cfg, **model_kwargs)
        return {
            "coleta": None,
            "modelagem": resultado_modelagem,
            "etl_run_id": (
                resultado_modelagem.get("etl_run_id")
                if isinstance(resultado_modelagem, Mapping)
                else None
            ),
        }

    mode = "skip_model" if skip_model else "full"
    owns_conn = conn is None
    db_conn = (
        conn
        if conn is not None
        else _abrir_conexao_segura(conn_factory, cfg.database_url, segredos)
    )

    etl_run_id: int | None = None
    rows_bronze = 0
    rows_gold = 0
    data_tratada_ref: str | None = None

    try:
        migrations_fn(db_conn)
        etl_run_id = iniciar_etl_run(db_conn, clan_tag=cfg.clan_tag, mode=mode)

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

            logger.info("Transformando dados para bronze (daily, snapshot, clan_meta)...")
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
            data_tratada_ref = datasets.data_tratada or None

            logger.info("Enviando carga bruta para a camada bronze do PostgreSQL...")
            resultado_coleta = db_loader_fn(datasets, clan_tag=cfg.clan_tag, conn=db_conn)
            if isinstance(resultado_coleta, Mapping):
                if resultado_coleta.get(ABA_DADOS):
                    rows_bronze += len(datasets.dados)
                if resultado_coleta.get(ABA_SNAPSHOTS_ENRIQUECIDOS):
                    rows_bronze += len(datasets.snapshots_enriquecidos)
                if resultado_coleta.get(ABA_CLA_META_RAW):
                    rows_bronze += len(datasets.cla_meta)

            resultado_modelagem = None
            if not skip_model:
                model_kwargs = {
                    "now_dt": now_dt,
                    "conn": db_conn,
                    "write_db": write_db,
                    "write_json": write_json,
                    "dashboard_path": dashboard_path,
                    "record_etl_run": False,
                    "apply_migrations": False,
                }
                if badge_path is not None:
                    model_kwargs["badge_path"] = badge_path
                resultado_modelagem = modeling_fn(cfg, **model_kwargs)
                if isinstance(resultado_modelagem, Mapping):
                    db_counts = resultado_modelagem.get("db")
                    rows_counts = resultado_modelagem.get("rows")
                    if isinstance(db_counts, Mapping):
                        rows_gold = sum(int(v) for v in db_counts.values())
                    elif write_db and isinstance(rows_counts, Mapping):
                        rows_gold = sum(int(v) for v in rows_counts.values())
        finally:
            try:
                revoke_fn(chave_temp.session, chave_temp.key_id, timeout=cfg.http_timeout)
            finally:
                chave_temp.session.close()

        finalizar_etl_run(
            db_conn,
            etl_run_id,
            status="SUCCESS",
            rows_bronze=rows_bronze,
            rows_gold=rows_gold,
            data_tratada=data_tratada_ref,
        )

        resultado = {
            "coleta": resultado_coleta,
            "modelagem": resultado_modelagem,
            "etl_run_id": etl_run_id,
        }
        logger.info("Pipeline finalizado: %s", resultado)
        return resultado
    except Exception as exc:
        error_msg = sanitizar_mensagem_erro(f"{exc.__class__.__name__}: {exc}", segredos)
        if etl_run_id is not None:
            _marcar_etl_falha(
                db_conn,
                etl_run_id,
                rows_bronze=rows_bronze,
                rows_gold=rows_gold,
                error_message=error_msg,
                data_tratada=data_tratada_ref,
                segredos=segredos,
            )
        exc_segura = _construir_excecao_sanitizada(exc, segredos)
        if exc_segura is not None:
            raise exc_segura from None
        raise
    finally:
        if owns_conn and db_conn is not None:
            db_conn.close()
