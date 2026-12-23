"""Exportação do JSON consolidado e enxuto para o dashboard web (GitHub Pages)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, tzinfo
import json
from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics import AnalyticalDatasets
from src.config import DEFAULT_DASHBOARD_JSON_PATH, HealthScoreConfig, resolver_timezone


def _clean_value(value: Any, *, kind: str) -> Any:
    is_missing = value is None
    if not is_missing:
        try:
            is_missing = bool(pd.isna(value))
        except (TypeError, ValueError):
            is_missing = False

    if kind == "int":
        return 0 if is_missing else int(value)
    if kind == "nullable_int":
        return None if is_missing else int(value)
    if kind == "float":
        return 0.0 if is_missing else float(value)
    if kind == "nullable_float":
        return None if is_missing else float(value)
    return "" if is_missing else str(value)


def _df_to_snake_records(
    df: pd.DataFrame,
    spec: list[tuple[str, str, str]],
) -> list[dict[str, Any]]:
    """Converte um DataFrame para lista de dicts snake_case com tipos JSON nativos."""
    if df is None or df.empty:
        return []
    records: list[dict[str, Any]] = []
    for row in df.to_dict(orient="records"):
        records.append(
            {out_key: _clean_value(row.get(src_col), kind=kind) for src_col, out_key, kind in spec}
        )
    return records


_MEMBERS_SPEC: list[tuple[str, str, str]] = [
    ("TAG", "tag", "str"),
    ("NOME_ATUAL", "name", "str"),
    ("CARGO_ATUAL", "role", "str"),
    ("NIVEL_ATUAL", "level", "int"),
    ("TROFEUS_ATUAIS", "trophies", "int"),
    ("CV_ATUAL", "town_hall_level", "nullable_int"),
    ("LIGA_TROFEUS_ATUAL", "trophy_league", "str"),
    ("ESCUDO_GUERRA", "war_preference", "str"),
    ("STATUS", "status", "str"),
    ("DATA_ENTRADA", "entry_date", "str"),
    ("DATA_ULTIMA_PRESENCA", "last_seen_date", "str"),
    ("DIAS_NO_CLA_TOTAL", "days_in_clan_total", "int"),
    ("DIAS_CONSECUTIVOS_ATUAIS", "consecutive_days_current", "int"),
    ("QTD_RETORNOS", "returns_count", "int"),
    ("SEMANAS_SEGUIDAS_SEM_CONTRIBUIR", "inactive_weeks_streak", "int"),
    ("HEALTH_SCORE_ATUAL", "health_score_current", "float"),
    ("TEMPORADA_DOACAO_ATUAL", "current_donation_season", "str"),
    ("DOACOES_TEMPORADA_ATUAL", "current_season_donations", "int"),
    ("RECEBIDAS_TEMPORADA_ATUAL", "current_season_received", "int"),
    ("TAXA_DOACAO_TEMPORADA_ATUAL", "current_season_donation_ratio", "float"),
]

_WEEKLY_SPEC: list[tuple[str, str, str]] = [
    ("SEMANA_ISO", "week_iso", "str"),
    ("INICIO_SEMANA", "week_start", "str"),
    ("FIM_SEMANA", "week_end", "str"),
    ("TAG", "tag", "str"),
    ("NOME", "name", "str"),
    ("CARGO", "role", "str"),
    ("DIAS_PRESENTES_SEMANA", "days_present", "int"),
    ("DOACOES_SEMANA", "donations", "int"),
    ("DOACOES_RECEBIDAS_SEMANA", "donations_received", "int"),
    ("GUERRAS_ESCALADO", "wars_rostered", "int"),
    ("ATAQUES_GUERRA", "war_attacks", "int"),
    ("GUERRA_ATAQUES_POSSIVEIS", "war_attacks_possible", "int"),
    ("ESTRELAS_GUERRA", "war_stars", "int"),
    ("DESTRUICAO_GUERRA", "war_destruction", "int"),
    ("APROVEITAMENTO_GUERRA_PCT", "war_attack_rate_pct", "nullable_float"),
    ("ATAQUES_LIGA", "cwl_attacks", "int"),
    ("LIGA_ATAQUES_POSSIVEIS", "cwl_attacks_possible", "int"),
    ("ESTRELAS_LIGA", "cwl_stars", "int"),
    ("DESTRUICAO_LIGA", "cwl_destruction", "int"),
    ("APROVEITAMENTO_LIGA_PCT", "cwl_attack_rate_pct", "nullable_float"),
    ("ATAQUES_CAPITAL", "capital_attacks", "int"),
    ("CAPITAL_ATAQUES_POSSIVEIS", "capital_attacks_possible", "int"),
    ("OURO_CAPITAL", "capital_gold", "int"),
    ("APROVEITAMENTO_CAPITAL_PCT", "capital_attack_rate_pct", "nullable_float"),
    ("ATIVO_GUERRA", "active_war", "int"),
    ("ATIVO_LIGA", "active_cwl", "int"),
    ("ATIVO_CAPITAL", "active_capital", "int"),
    ("ATIVO_DOACAO", "active_donation", "int"),
    ("ATIVO_GERAL", "active_overall", "int"),
    ("META_DOACOES_SEMANA", "donation_goal_week", "int"),
    ("LIMIAR_ATIVO_DOACAO_SEMANA", "donation_active_threshold_week", "int"),
    ("HEALTH_SCORE_SEMANAL", "health_score", "float"),
]

_EVENTS_SPEC: list[tuple[str, str, str]] = [
    ("TIPO_EVENTO", "event_type", "str"),
    ("EVENTO_ID", "event_id", "str"),
    ("DATA_INICIO", "start_date", "str"),
    ("DATA_FIM", "end_date", "str"),
    ("SEMANA_ISO", "week_iso", "str"),
    ("TAG", "tag", "str"),
    ("NOME", "name", "str"),
    ("ESCALADO", "rostered", "int"),
    ("ATAQUES", "attacks", "int"),
    ("LIMITE_ATAQUES", "attack_limit", "int"),
    ("APROVEITAMENTO_PCT", "attack_rate_pct", "nullable_float"),
    ("ESTRELAS", "stars", "int"),
    ("DESTRUICAO", "destruction", "int"),
    ("OURO_CAPITAL", "capital_gold", "int"),
    ("DOACOES", "donations", "int"),
    ("DOACOES_RECEBIDAS", "donations_received", "int"),
    ("PONTOS_JOGOS_CLA", "clan_games_points", "int"),
    ("ORIGEM_ID", "source_id", "str"),
]

_HISTORY_SPEC: list[tuple[str, str, str]] = [
    ("DATA_TRATADA", "date", "str"),
    ("SEMANA_ISO", "week_iso", "str"),
    ("INICIO_SEMANA", "week_start", "str"),
    ("HEADCOUNT", "headcount", "int"),
    ("ENTRADAS", "joins", "int"),
    ("SAIDAS", "leaves", "int"),
    ("TURNOVER_PCT", "turnover_pct", "float"),
    ("MEMBROS_ATIVOS_SEMANA", "active_members_week", "int"),
    ("PCT_ATIVOS_SEMANA", "active_members_week_pct", "float"),
    ("HEALTH_SCORE_MEDIO_SEMANA", "avg_health_score_week", "float"),
    ("TEMPORADA_DOACAO", "donation_season", "str"),
    ("DOACOES_DIA_DELTA", "donations_day_delta", "int"),
    ("DOACOES_TEMPORADA_ACUM", "donations_season_accum", "int"),
    ("GUERRA_ATIVA", "war_active", "int"),
    ("LIGA_ATIVA", "cwl_active", "int"),
    ("CLAN_LEVEL", "clan_level", "nullable_int"),
    ("CLAN_POINTS", "clan_points", "nullable_int"),
    ("CLAN_CAPITAL_POINTS", "clan_capital_points", "nullable_int"),
    ("WAR_WIN_STREAK", "war_win_streak", "nullable_int"),
    ("WAR_LEAGUE", "war_league", "str"),
    ("TROFEUS_MEDIOS", "avg_trophies", "float"),
]


def construir_dashboard_payload(
    analytical: AnalyticalDatasets,
    *,
    clan_tag: str,
    health_config: HealthScoreConfig | None = None,
    generated_at: datetime | None = None,
    clan_badge_path: str = "",
    tz: tzinfo | str | None = None,
) -> dict[str, Any]:
    """Monta o dicionário serializável do dashboard sem qualquer dado sensível."""
    cfg = health_config or HealthScoreConfig()
    tz_obj = resolver_timezone(tz)
    if generated_at is not None:
        agora = (
            generated_at.replace(tzinfo=tz_obj)
            if generated_at.tzinfo is None
            else generated_at.astimezone(tz_obj)
        )
    else:
        agora = datetime.now(tz_obj)

    members = _df_to_snake_records(analytical.dim_membros, _MEMBERS_SPEC)
    weekly_matrix = _df_to_snake_records(analytical.fato_semanal, _WEEKLY_SPEC)
    events = _df_to_snake_records(analytical.fato_eventos, _EVENTS_SPEC)
    history_series = _df_to_snake_records(analytical.resumo_cla, _HISTORY_SPEC)

    active_members = [m for m in members if m["status"] == "ATIVO"]
    avg_health_active = (
        round(
            sum(m["health_score_current"] for m in active_members) / len(active_members),
            1,
        )
        if active_members
        else 0.0
    )

    # Identifica a última semana consolidada para % de ativos representativo
    week_days: dict[str, int] = {}
    for row in history_series:
        wk = row["week_iso"]
        week_days[wk] = week_days.get(wk, 0) + 1
    ordered_weeks = list(dict.fromkeys(row["week_iso"] for row in history_series))
    latest_consolidated_week = ""
    if ordered_weeks:
        last_wk = ordered_weeks[-1]
        if (
            week_days.get(last_wk, 0) < cfg.min_dias_semana_consolidada
            and len(ordered_weeks) > 1
        ):
            latest_consolidated_week = ordered_weeks[-2]
        else:
            latest_consolidated_week = last_wk

    consolidated_week_rows = [
        r for r in weekly_matrix if r["week_iso"] == latest_consolidated_week
    ]
    pct_active_consolidated = (
        round(
            (
                sum(1 for r in consolidated_week_rows if r["active_overall"] == 1)
                / len(consolidated_week_rows)
            )
            * 100.0,
            1,
        )
        if consolidated_week_rows
        else 0.0
    )

    meta = analytical.clan_meta_latest or {}
    cur_season = analytical.donation_seasons[-1] if analytical.donation_seasons else {}

    clan_summary: dict[str, Any] = {
        "clan_tag": meta.get("clan_tag") or clan_tag,
        "clan_name": meta.get("clan_nome") or "",
        "clan_badge_path": clan_badge_path,
        "clan_level": meta.get("clan_level"),
        "clan_points": meta.get("clan_points"),
        "clan_capital_points": meta.get("clan_capital_points"),
        "war_win_streak": meta.get("war_win_streak"),
        "war_league": meta.get("war_league") or "",
        "date_start": history_series[0]["date"] if history_series else "",
        "date_end": history_series[-1]["date"] if history_series else "",
        "collected_days": len(history_series),
        "active_members_count": len(active_members),
        "inactive_members_count": len(members) - len(active_members),
        "total_members_historical": len(members),
        "avg_health_score_active": avg_health_active,
        "latest_consolidated_week": latest_consolidated_week,
        "pct_active_latest_consolidated_week": pct_active_consolidated,
        "current_donation_season": cur_season.get("season", ""),
        "current_donation_season_total": cur_season.get("total_donations", 0),
        "current_donation_season_received": cur_season.get("total_received", 0),
        "dedup_totals": dict(analytical.dedup_totals),
        "health_score_config": asdict(cfg),
    }

    return {
        "schema_version": "2.0",
        "generated_at": agora.isoformat(timespec="seconds"),
        "clan_summary": clan_summary,
        "members": members,
        "weekly_matrix": weekly_matrix,
        "events": events,
        "donation_seasons": list(analytical.donation_seasons),
        "history_series": history_series,
    }


def exportar_dashboard_json(
    analytical: AnalyticalDatasets,
    *,
    clan_tag: str,
    health_config: HealthScoreConfig | None = None,
    output_path: str | Path = DEFAULT_DASHBOARD_JSON_PATH,
    generated_at: datetime | None = None,
    badge_path: str | Path | None = None,
    tz: tzinfo | str | None = None,
) -> Path:
    """Serializa e grava o dashboard JSON de forma compacta e estrita (allow_nan=False)."""
    destino = Path(output_path)
    badge_file = Path(badge_path) if badge_path is not None else destino.parent / "clan-badge.png"
    clan_badge_rel = (
        "./data/clan-badge.png"
        if badge_file.is_file() and badge_file.stat().st_size > 0
        else ""
    )
    payload = construir_dashboard_payload(
        analytical,
        clan_tag=clan_tag,
        health_config=health_config,
        generated_at=generated_at,
        clan_badge_path=clan_badge_rel,
        tz=tz,
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    conteudo = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    destino.write_text(conteudo + "\n", encoding="utf-8")
    return destino
