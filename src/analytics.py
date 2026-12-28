"""Motor de modelagem analítica, backfill histórico, deduplicação e Clan Health Score."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
import re
from typing import Any

import pandas as pd

from src.config import (
    DIM_MEMBROS_COLUMNS,
    FATO_EVENTOS_COLUMNS,
    FATO_SEMANAL_COLUMNS,
    HealthScoreConfig,
    RESUMO_CLA_COLUMNS,
    normalizar_tag,
    resolver_timezone,
)
from src.transformer import calcular_taxa_doacao

_ISO_DATE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
_BR_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})")
_COC_TS_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(?:\.\d+)?Z$")

_HEALTH_SCORE_RECENCY_WEIGHTS = (0.40, 0.30, 0.20, 0.10)
_CWL_LIMITE_ATAQUES_BACKFILL = 7


@dataclass
class AnalyticalDatasets:
    """Conjunto de tabelas analíticas prontas para o Google Sheets e export JSON."""

    dim_membros: pd.DataFrame
    fato_semanal: pd.DataFrame
    fato_eventos: pd.DataFrame
    resumo_cla: pd.DataFrame
    donation_seasons: list[dict[str, Any]]
    clan_meta_latest: dict[str, Any]
    dedup_totals: dict[str, int]


def _extrair_data_iso(valor: Any) -> str | None:
    """Extrai data YYYY-MM-DD de strings ISO ou DD/MM/YYYY."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    match_iso = _ISO_DATE_RE.match(texto)
    if match_iso:
        return match_iso.group(1)
    match_br = _BR_DATE_RE.match(texto)
    if match_br:
        dia, mes, ano = match_br.groups()
        return f"{ano}-{mes}-{dia}"
    return None


def _parse_coc_datetime_to_date(
    valor: Any,
    *,
    tz: tzinfo | str | None = None,
) -> str | None:
    """Converte timestamp da API Clash of Clans (ex: 20261218T070000.000Z) para data YYYY-MM-DD no fuso configurado."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    match = _COC_TS_RE.match(texto)
    if match:
        ano, mes, dia, hora, minuto, segundo = (int(g) for g in match.groups())
        dt_utc = datetime(ano, mes, dia, hora, minuto, segundo, tzinfo=timezone.utc)
        return dt_utc.astimezone(resolver_timezone(tz)).strftime("%Y-%m-%d")
    return _extrair_data_iso(texto)


def _limpar_numero_str(texto: str) -> str:
    limpo = texto.strip().replace("\u00a0", "").replace(" ", "")
    if not limpo:
        return ""
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")
        else:
            limpo = limpo.replace(",", "")
    elif "," in limpo:
        limpo = limpo.replace(",", ".")
    return limpo


def parse_int(valor: Any, default: int = 0) -> int:
    """Converte valor arbitrário para int de forma defensiva (suporta locale pt_BR)."""
    if valor is None or isinstance(valor, bool):
        return default
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        if pd.isna(valor):
            return default
        return int(round(valor))
    try:
        if pd.isna(valor):
            return default
    except (TypeError, ValueError):
        pass
    limpo = _limpar_numero_str(str(valor))
    if not limpo:
        return default
    try:
        return int(round(float(limpo)))
    except (TypeError, ValueError):
        return default


def parse_nullable_int(valor: Any) -> int | None:
    """Converte valor para int ou None quando vazio/ausente."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        return None if pd.isna(valor) else int(round(valor))
    try:
        if pd.isna(valor):
            return None
    except (TypeError, ValueError):
        pass
    limpo = _limpar_numero_str(str(valor))
    if not limpo:
        return None
    try:
        return int(round(float(limpo)))
    except (TypeError, ValueError):
        return None


def parse_float(valor: Any, default: float = 0.0) -> float:
    """Converte valor para float de forma defensiva (suporta decimal com vírgula)."""
    if valor is None or isinstance(valor, bool):
        return default
    if isinstance(valor, (int, float)):
        return default if pd.isna(valor) else float(valor)
    try:
        if pd.isna(valor):
            return default
    except (TypeError, ValueError):
        pass
    limpo = _limpar_numero_str(str(valor))
    if not limpo:
        return default
    try:
        return float(limpo)
    except (TypeError, ValueError):
        return default


def _parse_str(valor: Any) -> str:
    if valor is None:
        return ""
    try:
        if pd.isna(valor):
            return ""
    except (TypeError, ValueError):
        pass
    return str(valor).strip()


def _safe_tag(valor: Any) -> str | None:
    texto = _parse_str(valor)
    if not texto:
        return None
    try:
        return normalizar_tag(texto)
    except ValueError:
        return None


def _iso_week_info(data_iso: str) -> tuple[str, str, str]:
    """Retorna (SEMANA_ISO, INICIO_SEMANA, FIM_SEMANA) para uma data YYYY-MM-DD."""
    dt = date.fromisoformat(data_iso)
    iso = dt.isocalendar()
    inicio = dt - timedelta(days=dt.weekday())
    fim = inicio + timedelta(days=6)
    return f"{iso.year}-W{iso.week:02d}", inicio.isoformat(), fim.isoformat()


def _clamp_score(valor: float) -> float:
    return max(0.0, min(100.0, valor))


def _calcular_pct(realizado: int, possivel: int) -> float | None:
    if possivel <= 0:
        return None
    return round(min(100.0, (realizado / possivel) * 100.0), 1)


def _carregar_snapshots_por_data(
    df_snapshots: pd.DataFrame | None,
) -> dict[str, dict[str, dict[str, Any]]]:
    snaps: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    if df_snapshots is None or df_snapshots.empty:
        return snaps

    for row in df_snapshots.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_TRATADA")) or _extrair_data_iso(
            row.get("DATA_COLETA")
        )
        tag = _safe_tag(row.get("TAG"))
        if not data_tratada or not tag:
            continue
        data_coleta = _parse_str(row.get("DATA_COLETA"))
        existente = snaps[data_tratada].get(tag)
        if existente is not None and data_coleta < existente["data_coleta"]:
            continue

        snaps[data_tratada][tag] = {
            "data_coleta": data_coleta,
            "data_tratada": data_tratada,
            "tag": tag,
            "cv": parse_nullable_int(row.get("CV")),
            "liga_trofeus": _parse_str(row.get("LIGA_TROFEUS")),
            "rank_cla": parse_nullable_int(row.get("RANK_CLA")),
            "guerra_estado": _parse_str(row.get("GUERRA_ESTADO")),
            "guerra_end_time": _parse_str(row.get("GUERRA_END_TIME")),
            "escalado_guerra": parse_int(row.get("ESCALADO_GUERRA")),
            "guerra_limite_ataques": parse_int(row.get("GUERRA_LIMITE_ATAQUES")),
            "liga_temporada": _parse_str(row.get("LIGA_TEMPORADA")),
            "liga_dias_escalado": parse_int(row.get("LIGA_DIAS_ESCALADO")),
            "capital_start_time": _parse_str(row.get("CAPITAL_START_TIME")),
            "capital_estado": _parse_str(row.get("CAPITAL_ESTADO")),
            "capital_limite_ataques": parse_int(row.get("CAPITAL_LIMITE_ATAQUES")),
            "escudo_guerra": _parse_str(row.get("ESCUDO_GUERRA")),
            "estrelas_guerra_total": parse_nullable_int(row.get("ESTRELAS_GUERRA_TOTAL")),
            "contribuicao_capital_total": parse_nullable_int(row.get("CONTRIBUICAO_CAPITAL_TOTAL")),
            "pontos_jogos_cla": parse_nullable_int(row.get("PONTOS_JOGOS_CLA")),
        }
    return snaps


def _carregar_cla_meta_por_data(
    df_cla_meta: pd.DataFrame | None,
) -> dict[str, dict[str, Any]]:
    metas: dict[str, dict[str, Any]] = {}
    if df_cla_meta is None or df_cla_meta.empty:
        return metas

    for row in df_cla_meta.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_TRATADA")) or _extrair_data_iso(
            row.get("DATA_COLETA")
        )
        if not data_tratada:
            continue
        data_coleta = _parse_str(row.get("DATA_COLETA"))
        existente = metas.get(data_tratada)
        if existente is not None and data_coleta < existente["data_coleta"]:
            continue

        metas[data_tratada] = {
            "data_coleta": data_coleta,
            "data_tratada": data_tratada,
            "clan_tag": _parse_str(row.get("CLAN_TAG")),
            "clan_nome": _parse_str(row.get("CLAN_NOME")),
            "clan_level": parse_nullable_int(row.get("CLAN_LEVEL")),
            "clan_points": parse_nullable_int(row.get("CLAN_POINTS")),
            "clan_capital_points": parse_nullable_int(row.get("CLAN_CAPITAL_POINTS")),
            "war_win_streak": parse_nullable_int(row.get("WAR_WIN_STREAK")),
            "war_league": _parse_str(row.get("WAR_LEAGUE")),
            "qtd_membros": parse_nullable_int(row.get("QTD_MEMBROS")),
        }
    return metas


def _carregar_dados_unidos(
    df_dados: pd.DataFrame,
    snaps_by_date: dict[str, dict[str, dict[str, Any]]],
) -> tuple[list[str], dict[str, dict[str, dict[str, Any]]], dict[str, dict[str, Any]]]:
    """Normaliza DADOS, deduplica por (DATA_TRATADA, TAG) e aplica LEFT JOIN com snapshots."""
    records_by_date: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    latest_member_info: dict[str, dict[str, Any]] = {}

    if df_dados is None or df_dados.empty:
        return [], records_by_date, latest_member_info

    for row in df_dados.to_dict(orient="records"):
        data_tratada = _extrair_data_iso(row.get("DATA_COLETA"))
        tag = _safe_tag(row.get("TAG"))
        if not data_tratada or not tag:
            continue

        data_coleta = _parse_str(row.get("DATA_COLETA"))
        existente = records_by_date[data_tratada].get(tag)
        if existente is not None and data_coleta < existente["data_coleta"]:
            continue

        snap = snaps_by_date.get(data_tratada, {}).get(tag)
        rec = {
            "data_coleta": data_coleta,
            "data_tratada": data_tratada,
            "tag": tag,
            "nome": _parse_str(row.get("NOME")),
            "cargo": _parse_str(row.get("CARGO")),
            "nivel": parse_int(row.get("NÍVEL")),
            "trofeus": parse_int(row.get("TROFÉUS")),
            "don": parse_int(row.get("DOAÇÕES")),
            "rec": parse_int(row.get("DOAÇÕES_RECEBIDAS")),
            "taxa_doacao": parse_float(row.get("TAXA_DOAÇÃO")),
            "wa": parse_int(row.get("ATAQUES_GUERRA")),
            "ws": parse_int(row.get("ESTRELAS_GUERRA")),
            "wd": parse_int(row.get("DESTRUIÇÃO_GUERRA")),
            "la": parse_int(row.get("ATAQUES_LIGA")),
            "ls": parse_int(row.get("ESTRELAS_LIGA")),
            "ld": parse_int(row.get("DESTRUIÇÃO_LIGA")),
            "ca": parse_int(row.get("ATAQUES_CAPITAL")),
            "cg": parse_int(row.get("OURO_CAPITAL")),
            "has_snap": snap is not None,
            "cv": snap["cv"] if snap else None,
            "liga_trofeus": snap["liga_trofeus"] if snap else "",
            "escudo_guerra": snap["escudo_guerra"] if snap else "",
            "guerra_estado": snap["guerra_estado"] if snap else "",
            "guerra_end_time": snap["guerra_end_time"] if snap else "",
            "escalado_guerra": snap["escalado_guerra"] if snap else 0,
            "guerra_limite_ataques": snap["guerra_limite_ataques"] if snap else 0,
            "liga_temporada": snap["liga_temporada"] if snap else "",
            "liga_dias_escalado": snap["liga_dias_escalado"] if snap else 0,
            "capital_start_time": snap["capital_start_time"] if snap else "",
            "capital_estado": snap["capital_estado"] if snap else "",
            "capital_limite_ataques": snap["capital_limite_ataques"] if snap else 0,
            "pontos_jogos_cla": snap["pontos_jogos_cla"] if snap else None,
        }
        records_by_date[data_tratada][tag] = rec

    dates = sorted(records_by_date.keys())
    for d in dates:
        for tag, rec in records_by_date[d].items():
            latest_member_info[tag] = rec

    return dates, records_by_date, latest_member_info


def _primeiro_campo_snapshot_dia(
    day_snaps: dict[str, dict[str, Any]],
    campo: str,
) -> str:
    for snap in day_snaps.values():
        valor = str(snap.get(campo) or "").strip()
        if valor:
            return valor
    return ""


def _reconstruir_guerras(
    dates: list[str],
    records_by_date: dict[str, dict[str, dict[str, Any]]],
    snaps_by_date: dict[str, dict[str, dict[str, Any]]],
    *,
    tz: tzinfo | str | None = None,
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, int]], dict[str, bool]]:
    """Reconstrói guerras regulares deduplicadas, ignorando dias em 'preparation'/'notInWar'."""
    events: dict[str, dict[str, Any]] = {}
    current_eid: str | None = None
    day_war_active: dict[str, bool] = {}

    def _atualizar_evento(
        ev: dict[str, Any],
        d: str,
        day_records: dict[str, dict[str, Any]],
        *,
        is_official_day: bool,
    ) -> None:
        any_increase = False
        new_active_stats: dict[str, tuple[int, int, int]] = {}
        for tag, rec in day_records.items():
            wa, ws, wd = rec["wa"], rec["ws"], rec["wd"]
            if is_official_day:
                participa = rec["escalado_guerra"] == 1 or wa > 0
            else:
                participa = wa > 0

            if wa > 0:
                new_active_stats[tag] = (wa, ws, wd)

            if not participa:
                continue

            st = ev["players"].get(tag)
            if st is None:
                st = {
                    "nome": rec["nome"],
                    "escalado": 1,
                    "max_wa": wa,
                    "max_ws": ws,
                    "max_wd": wd,
                    "max_lim": rec["guerra_limite_ataques"],
                }
                ev["players"][tag] = st
                if wa > 0 or is_official_day:
                    any_increase = True
            else:
                st["nome"] = rec["nome"] or st["nome"]
                st["escalado"] = 1
                if wa > st["max_wa"] or ws > st["max_ws"] or wd > st["max_wd"]:
                    any_increase = True
                st["max_wa"] = max(st["max_wa"], wa)
                st["max_ws"] = max(st["max_ws"], ws)
                st["max_wd"] = max(st["max_wd"], wd)
                st["max_lim"] = max(st["max_lim"], rec["guerra_limite_ataques"])

        ev["last_date"] = d
        if any_increase:
            ev["last_change_date"] = d
        if new_active_stats:
            ev["last_active_stats"].update(new_active_stats)

    def _eh_continuacao_monotonica(
        ev: dict[str, Any],
        d: str,
        day_records: dict[str, dict[str, Any]],
        max_gap_days: int = 2,
    ) -> bool:
        gap = (date.fromisoformat(d) - date.fromisoformat(ev["last_date"])).days
        if gap > max_gap_days:
            return False
        for tag, (prev_wa, prev_ws, prev_wd) in ev["last_active_stats"].items():
            if tag not in day_records:
                continue
            cur = day_records[tag]
            if cur["wa"] < prev_wa or cur["ws"] < prev_ws or cur["wd"] < prev_wd:
                return False
        return True

    for d in dates:
        day_records = records_by_date[d]
        day_snaps = snaps_by_date.get(d, {})
        guerra_estado = _primeiro_campo_snapshot_dia(day_snaps, "guerra_estado")
        guerra_end_time = _primeiro_campo_snapshot_dia(day_snaps, "guerra_end_time")

        if guerra_estado in ("preparation", "notInWar"):
            day_war_active[d] = guerra_estado == "preparation"
            current_eid = None
            continue

        if guerra_estado in ("inWar", "warEnded") and guerra_end_time:
            day_war_active[d] = guerra_estado == "inWar" or any(r["wa"] > 0 for r in day_records.values())
            official_eid = f"GUERRA_{guerra_end_time}"

            if (
                current_eid is not None
                and current_eid != official_eid
                and events[current_eid]["origem"] == "BACKFILL"
                and _eh_continuacao_monotonica(events[current_eid], d, day_records)
            ):
                antigo = events.pop(current_eid)
                antigo["evento_id"] = official_eid
                antigo["origem"] = "OFICIAL"
                antigo["end_time"] = guerra_end_time
                if official_eid in events:
                    destino = events[official_eid]
                    destino["first_date"] = min(destino["first_date"], antigo["first_date"])
                    for t, st in antigo["players"].items():
                        cur_st = destino["players"].get(t)
                        if cur_st is None:
                            destino["players"][t] = st
                        else:
                            cur_st["max_wa"] = max(cur_st["max_wa"], st["max_wa"])
                            cur_st["max_ws"] = max(cur_st["max_ws"], st["max_ws"])
                            cur_st["max_wd"] = max(cur_st["max_wd"], st["max_wd"])
                            cur_st["max_lim"] = max(cur_st["max_lim"], st["max_lim"])
                    destino["last_active_stats"].update(antigo["last_active_stats"])
                else:
                    events[official_eid] = antigo

            if official_eid not in events:
                events[official_eid] = {
                    "evento_id": official_eid,
                    "origem": "OFICIAL",
                    "first_date": d,
                    "last_date": d,
                    "last_change_date": d,
                    "end_time": guerra_end_time,
                    "players": {},
                    "last_active_stats": {},
                }
            _atualizar_evento(events[official_eid], d, day_records, is_official_day=True)
            current_eid = official_eid
            continue

        # Backfill sem snapshot de guerra para o dia
        has_war_atk = any(rec["wa"] > 0 for rec in day_records.values())
        day_war_active[d] = has_war_atk
        if not has_war_atk:
            current_eid = None
            continue

        if (
            current_eid is not None
            and events[current_eid]["origem"] == "BACKFILL"
            and _eh_continuacao_monotonica(events[current_eid], d, day_records)
        ):
            _atualizar_evento(events[current_eid], d, day_records, is_official_day=False)
        else:
            backfill_eid = f"GUERRA_{d}"
            sufixo = 2
            while backfill_eid in events:
                backfill_eid = f"GUERRA_{d}_{sufixo}"
                sufixo += 1
            events[backfill_eid] = {
                "evento_id": backfill_eid,
                "origem": "BACKFILL",
                "first_date": d,
                "last_date": d,
                "last_change_date": d,
                "end_time": "",
                "players": {},
                "last_active_stats": {},
            }
            _atualizar_evento(events[backfill_eid], d, day_records, is_official_day=False)
            current_eid = backfill_eid

    event_rows: list[dict[str, Any]] = []
    weekly_war: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {
            "guerras_escalado": 0,
            "ataques": 0,
            "possiveis": 0,
            "estrelas": 0,
            "destruicao": 0,
        }
    )

    for ev in sorted(events.values(), key=lambda x: (x["first_date"], x["evento_id"])):
        if not ev["players"]:
            continue
        data_inicio = ev["first_date"]
        data_fim = (
            _parse_coc_datetime_to_date(ev["end_time"], tz=tz) or ev["last_change_date"]
            if ev["end_time"]
            else ev["last_change_date"]
        )
        semana_iso, _, _ = _iso_week_info(data_fim)

        for tag, st in sorted(ev["players"].items()):
            ataques = st["max_wa"]
            estrelas = st["max_ws"]
            destruicao = st["max_wd"]
            limite = st["max_lim"] if st["max_lim"] > 0 else max(2, ataques)
            aproveitamento = _calcular_pct(ataques, limite)

            event_rows.append(
                {
                    "TIPO_EVENTO": "GUERRA",
                    "EVENTO_ID": ev["evento_id"],
                    "DATA_INICIO": data_inicio,
                    "DATA_FIM": data_fim,
                    "SEMANA_ISO": semana_iso,
                    "TAG": tag,
                    "NOME": st["nome"],
                    "ESCALADO": 1,
                    "ATAQUES": ataques,
                    "LIMITE_ATAQUES": limite,
                    "APROVEITAMENTO_PCT": aproveitamento,
                    "ESTRELAS": estrelas,
                    "DESTRUICAO": destruicao,
                    "OURO_CAPITAL": 0,
                    "DOACOES": 0,
                    "DOACOES_RECEBIDAS": 0,
                    "PONTOS_JOGOS_CLA": 0,
                    "ORIGEM_ID": ev["origem"],
                }
            )

            wk_entry = weekly_war[(semana_iso, tag)]
            wk_entry["guerras_escalado"] += 1
            wk_entry["ataques"] += ataques
            wk_entry["possiveis"] += limite
            wk_entry["estrelas"] += estrelas
            wk_entry["destruicao"] += destruicao

    return event_rows, weekly_war, day_war_active


def _reconstruir_cwl(
    dates: list[str],
    records_by_date: dict[str, dict[str, dict[str, Any]]],
    snaps_by_date: dict[str, dict[str, dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, int]], dict[str, bool]]:
    """Reconstrói temporadas de CWL deduplicadas com deltas semanais exatos."""
    events: dict[str, dict[str, Any]] = {}
    current_eid: str | None = None
    day_liga_active: dict[str, bool] = {}

    weekly_cwl: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"ataques": 0, "possiveis": 0, "estrelas": 0, "destruicao": 0}
    )

    def _eh_continuacao_cwl(
        ev: dict[str, Any],
        d: str,
        day_records: dict[str, dict[str, Any]],
        max_gap_days: int = 3,
    ) -> bool:
        gap = (date.fromisoformat(d) - date.fromisoformat(ev["last_date"])).days
        if gap > max_gap_days:
            return False
        for tag, (prev_la, prev_ls) in ev["last_active_stats"].items():
            if tag not in day_records:
                continue
            cur = day_records[tag]
            if cur["la"] < prev_la or cur["ls"] < prev_ls:
                return False
        return True

    def _atualizar_cwl(
        ev: dict[str, Any],
        d: str,
        day_records: dict[str, dict[str, Any]],
    ) -> None:
        semana_iso, _, _ = _iso_week_info(d)
        any_change = False
        new_active: dict[str, tuple[int, int]] = {}

        for tag, rec in day_records.items():
            la, ls, ld = rec["la"], rec["ls"], rec["ld"]
            if la <= 0 and rec["liga_dias_escalado"] <= 0:
                continue

            if la > 0:
                new_active[tag] = (la, ls)

            dias_escalado = rec["liga_dias_escalado"] if rec["has_snap"] else 0
            poss_acum = max(dias_escalado, la) if rec["has_snap"] else la

            st = ev["players"].get(tag)
            if st is None:
                d_atk, d_str, d_des, d_poss = la, ls, ld, poss_acum
                ev["players"][tag] = {
                    "nome": rec["nome"],
                    "max_la": la,
                    "max_ls": ls,
                    "max_ld": ld,
                    "max_poss": poss_acum,
                    "max_escalado": dias_escalado,
                }
            else:
                st["nome"] = rec["nome"] or st["nome"]
                d_atk = max(0, la - st["max_la"])
                d_str = max(0, ls - st["max_ls"])
                d_des = max(0, ld - st["max_ld"])
                d_poss = max(0, poss_acum - st["max_poss"])
                st["max_la"] = max(st["max_la"], la)
                st["max_ls"] = max(st["max_ls"], ls)
                st["max_ld"] = max(st["max_ld"], ld)
                st["max_poss"] = max(st["max_poss"], poss_acum)
                st["max_escalado"] = max(st["max_escalado"], dias_escalado)

            if d_atk > 0 or d_str > 0 or d_des > 0:
                any_change = True

            if d_atk > 0 or d_str > 0 or d_des > 0 or d_poss > 0:
                wk_entry = weekly_cwl[(semana_iso, tag)]
                wk_entry["ataques"] += d_atk
                wk_entry["estrelas"] += d_str
                wk_entry["destruicao"] += d_des
                wk_entry["possiveis"] += d_poss

        ev["last_date"] = d
        if any_change:
            ev["last_change_date"] = d
        if new_active:
            ev["last_active_stats"].update(new_active)

    for d in dates:
        day_records = records_by_date[d]
        day_snaps = snaps_by_date.get(d, {})
        liga_temp = _primeiro_campo_snapshot_dia(day_snaps, "liga_temporada")
        has_atk = any(rec["la"] > 0 for rec in day_records.values())
        has_esc = any(rec["liga_dias_escalado"] > 0 for rec in day_records.values())

        ativo = (bool(liga_temp) and (has_atk or has_esc)) or has_atk
        day_liga_active[d] = ativo
        if not ativo:
            continue

        if liga_temp:
            official_eid = f"LIGA_{liga_temp}"
            if (
                current_eid is not None
                and current_eid != official_eid
                and events[current_eid]["origem"] == "BACKFILL"
                and _eh_continuacao_cwl(events[current_eid], d, day_records)
            ):
                antigo = events.pop(current_eid)
                antigo["evento_id"] = official_eid
                antigo["origem"] = "OFICIAL"
                antigo["season"] = liga_temp
                if official_eid in events:
                    destino = events[official_eid]
                    destino["first_date"] = min(destino["first_date"], antigo["first_date"])
                    for t, st in antigo["players"].items():
                        cur_st = destino["players"].get(t)
                        if cur_st is None:
                            destino["players"][t] = st
                        else:
                            cur_st["max_la"] = max(cur_st["max_la"], st["max_la"])
                            cur_st["max_ls"] = max(cur_st["max_ls"], st["max_ls"])
                            cur_st["max_ld"] = max(cur_st["max_ld"], st["max_ld"])
                            cur_st["max_poss"] = max(cur_st["max_poss"], st["max_poss"])
                            cur_st["max_escalado"] = max(
                                cur_st["max_escalado"], st["max_escalado"]
                            )
                    destino["last_active_stats"].update(antigo["last_active_stats"])
                else:
                    events[official_eid] = antigo

            if official_eid not in events:
                events[official_eid] = {
                    "evento_id": official_eid,
                    "season": liga_temp,
                    "origem": "OFICIAL",
                    "first_date": d,
                    "last_date": d,
                    "last_change_date": d,
                    "players": {},
                    "last_active_stats": {},
                }
            _atualizar_cwl(events[official_eid], d, day_records)
            current_eid = official_eid
            continue

        # Backfill sem snapshot de LIGA_TEMPORADA
        if current_eid is not None and _eh_continuacao_cwl(events[current_eid], d, day_records):
            _atualizar_cwl(events[current_eid], d, day_records)
        else:
            season = d[:7]
            backfill_eid = f"LIGA_{season}"
            sufixo = 2
            while backfill_eid in events:
                backfill_eid = f"LIGA_{season}_{sufixo}"
                sufixo += 1
            events[backfill_eid] = {
                "evento_id": backfill_eid,
                "season": season,
                "origem": "BACKFILL",
                "first_date": d,
                "last_date": d,
                "last_change_date": d,
                "players": {},
                "last_active_stats": {},
            }
            _atualizar_cwl(events[backfill_eid], d, day_records)
            current_eid = backfill_eid

    event_rows: list[dict[str, Any]] = []
    for ev in sorted(events.values(), key=lambda x: (x["first_date"], x["evento_id"])):
        if not ev["players"]:
            continue
        data_inicio = ev["first_date"]
        data_fim = ev["last_change_date"]
        semana_iso, _, _ = _iso_week_info(data_fim)

        for tag, st in sorted(ev["players"].items()):
            ataques = st["max_la"]
            estrelas = st["max_ls"]
            destruicao = st["max_ld"]
            limite = (
                max(st["max_escalado"], ataques)
                if st["max_escalado"] > 0
                else max(_CWL_LIMITE_ATAQUES_BACKFILL, ataques)
            )
            aproveitamento = _calcular_pct(ataques, limite)

            faltante_poss = max(0, limite - st["max_poss"])
            if faltante_poss > 0:
                weekly_cwl[(semana_iso, tag)]["possiveis"] += faltante_poss

            event_rows.append(
                {
                    "TIPO_EVENTO": "LIGA",
                    "EVENTO_ID": ev["evento_id"],
                    "DATA_INICIO": data_inicio,
                    "DATA_FIM": data_fim,
                    "SEMANA_ISO": semana_iso,
                    "TAG": tag,
                    "NOME": st["nome"],
                    "ESCALADO": 1,
                    "ATAQUES": ataques,
                    "LIMITE_ATAQUES": limite,
                    "APROVEITAMENTO_PCT": aproveitamento,
                    "ESTRELAS": estrelas,
                    "DESTRUICAO": destruicao,
                    "OURO_CAPITAL": 0,
                    "DOACOES": 0,
                    "DOACOES_RECEBIDAS": 0,
                    "PONTOS_JOGOS_CLA": 0,
                    "ORIGEM_ID": ev["origem"],
                }
            )

    return event_rows, weekly_cwl, day_liga_active


def _reconstruir_capital(
    dates: list[str],
    records_by_date: dict[str, dict[str, dict[str, Any]]],
    snaps_by_date: dict[str, dict[str, dict[str, Any]]],
    health_config: HealthScoreConfig,
    *,
    tz: tzinfo | str | None = None,
) -> tuple[list[dict[str, Any]], dict[tuple[str, str], dict[str, int]]]:
    """Reconstrói finais de semana de Capital deduplicados (unificando backfill e CAPITAL_START_TIME)."""
    events: dict[str, dict[str, Any]] = {}
    prev_cap_gold: dict[str, int] = {}
    prev_d: str | None = None
    prev_raid_friday: str | None = None

    for d in dates:
        day_records = records_by_date[d]
        day_snaps = snaps_by_date.get(d, {})
        cap_start_time = _primeiro_campo_snapshot_dia(day_snaps, "capital_start_time")
        cap_estado = _primeiro_campo_snapshot_dia(day_snaps, "capital_estado").lower()

        drop_reset = False
        if prev_d is not None:
            common_pos = [t for t, prev_g in prev_cap_gold.items() if t in day_records and prev_g > 0]
            if common_pos:
                dropped = sum(1 for t in common_pos if day_records[t]["cg"] < prev_cap_gold[t])
                drop_reset = (dropped / len(common_pos)) >= 0.5

        dt = date.fromisoformat(d)
        if cap_start_time:
            raid_friday = _parse_coc_datetime_to_date(cap_start_time, tz=tz) or d
            origem = "OFICIAL"
        else:
            origem = "BACKFILL"
            wd = dt.weekday()  # Mon=0 .. Fri=4, Sat=5, Sun=6
            tot_ca = sum(r["ca"] for r in day_records.values())
            tot_cg = sum(r["cg"] for r in day_records.values())
            if wd == 5:
                raid_friday = (dt - timedelta(days=1)).isoformat()
            elif wd == 6:
                raid_friday = (dt - timedelta(days=2)).isoformat()
            elif wd in (0, 1, 2, 3):
                raid_friday = (dt - timedelta(days=wd + 3)).isoformat()
            else:
                if (tot_ca == 0 and tot_cg == 0) or prev_d is None or drop_reset:
                    raid_friday = d
                else:
                    raid_friday = (dt - timedelta(days=7)).isoformat()

            # Segurança: se houver queda >= 50% dentro da mesma raid calculada, abre nova raid
            if prev_raid_friday is not None and raid_friday == prev_raid_friday and drop_reset:
                raid_friday = d

        eid = f"CAPITAL_{raid_friday}"
        raid_dt = date.fromisoformat(raid_friday)
        raid_end_dt = raid_dt + timedelta(days=3)

        ev = events.get(eid)
        if ev is None:
            ev = {
                "evento_id": eid,
                "raid_friday": raid_friday,
                "data_fim": raid_end_dt.isoformat(),
                "origem": origem,
                "players": {},
                "window_members": set(),
            }
            events[eid] = ev
        elif origem == "OFICIAL":
            ev["origem"] = "OFICIAL"

        in_raid_window = raid_dt <= dt <= raid_end_dt and cap_estado != "ended"
        for tag, rec in day_records.items():
            if in_raid_window:
                ev["window_members"].add(tag)
            ca, cg = rec["ca"], rec["cg"]
            if ca <= 0 and cg <= 0:
                continue
            ev["window_members"].add(tag)
            st = ev["players"].get(tag)
            if st is None:
                ev["players"][tag] = {
                    "nome": rec["nome"],
                    "max_ca": ca,
                    "max_cg": cg,
                    "max_lim": rec["capital_limite_ataques"],
                }
            else:
                st["nome"] = rec["nome"] or st["nome"]
                st["max_ca"] = max(st["max_ca"], ca)
                st["max_cg"] = max(st["max_cg"], cg)
                st["max_lim"] = max(st["max_lim"], rec["capital_limite_ataques"])

        prev_cap_gold = {t: r["cg"] for t, r in day_records.items() if r["cg"] > 0}
        prev_d = d
        prev_raid_friday = raid_friday

    event_rows: list[dict[str, Any]] = []
    weekly_cap: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"ataques": 0, "possiveis": 0, "ouro": 0}
    )

    for ev in sorted(events.values(), key=lambda x: x["raid_friday"]):
        if not ev["players"]:
            continue
        semana_iso, _, _ = _iso_week_info(ev["raid_friday"])

        for tag, st in sorted(ev["players"].items()):
            ataques = st["max_ca"]
            ouro = st["max_cg"]
            limite = (
                st["max_lim"]
                if st["max_lim"] > 0
                else max(health_config.meta_ataques_capital, ataques)
            )
            aproveitamento = _calcular_pct(ataques, limite)

            event_rows.append(
                {
                    "TIPO_EVENTO": "CAPITAL",
                    "EVENTO_ID": ev["evento_id"],
                    "DATA_INICIO": ev["raid_friday"],
                    "DATA_FIM": ev["data_fim"],
                    "SEMANA_ISO": semana_iso,
                    "TAG": tag,
                    "NOME": st["nome"],
                    "ESCALADO": 1,
                    "ATAQUES": ataques,
                    "LIMITE_ATAQUES": limite,
                    "APROVEITAMENTO_PCT": aproveitamento,
                    "ESTRELAS": 0,
                    "DESTRUICAO": 0,
                    "OURO_CAPITAL": ouro,
                    "DOACOES": 0,
                    "DOACOES_RECEBIDAS": 0,
                    "PONTOS_JOGOS_CLA": 0,
                    "ORIGEM_ID": ev["origem"],
                }
            )

            wk_entry = weekly_cap[(semana_iso, tag)]
            wk_entry["ataques"] += ataques
            wk_entry["possiveis"] += limite
            wk_entry["ouro"] += ouro

        # Membros presentes na janela da raid que não atacaram também são elegíveis no pilar Capital
        for tag in ev["window_members"]:
            if tag in ev["players"]:
                continue
            wk_entry = weekly_cap[(semana_iso, tag)]
            wk_entry["possiveis"] += health_config.meta_ataques_capital

    return event_rows, weekly_cap


def _reconstruir_doacoes(
    dates: list[str],
    records_by_date: dict[str, dict[str, dict[str, Any]]],
    latest_member_info: dict[str, dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    dict[tuple[str, str], dict[str, int]],
    list[dict[str, Any]],
    dict[str, str],
    dict[str, int],
    dict[str, dict[str, int]],
]:
    """Detecta resets mensais de doações e calcula deltas diários, semanais e por temporada."""
    if not dates:
        return [], {}, [], {}, {}, {}

    segmentos: list[list[str]] = [[dates[0]]]
    for d_prev, d_cur in zip(dates, dates[1:]):
        rec_prev = records_by_date[d_prev]
        rec_cur = records_by_date[d_cur]
        common = set(rec_prev) & set(rec_cur)
        prev_pos = [t for t in common if rec_prev[t]["don"] > 0]
        min_pos = 3 if len(common) > 5 else 1
        is_reset = False
        if len(prev_pos) >= min_pos:
            drops = sum(1 for t in prev_pos if rec_cur[t]["don"] < rec_prev[t]["don"])
            is_reset = (drops / len(prev_pos)) >= 0.5
        if is_reset:
            segmentos.append([d_cur])
        else:
            segmentos[-1].append(d_cur)

    season_ids: list[str] = []
    used_ids: set[str] = set()
    s1_id = (
        (date.fromisoformat(segmentos[1][0]) + timedelta(days=7)).strftime("%Y-%m")
        if len(segmentos) > 1
        else None
    )
    for idx, seg_dates in enumerate(segmentos):
        start_dt = date.fromisoformat(seg_dates[0])
        if idx == 0:
            base_id = start_dt.strftime("%Y-%m")
            if s1_id is not None and base_id == s1_id:
                base_id = (start_dt.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
        else:
            base_id = (start_dt + timedelta(days=7)).strftime("%Y-%m")

        season_id = base_id
        sufixo = 2
        while season_id in used_ids:
            season_id = f"{base_id}_{sufixo}"
            sufixo += 1
        used_ids.add(season_id)
        season_ids.append(season_id)

    weekly_don: dict[tuple[str, str], dict[str, int]] = defaultdict(
        lambda: {"doacoes": 0, "recebidas": 0}
    )
    day_season: dict[str, str] = {}
    daily_don_delta: dict[str, int] = {}
    event_rows: list[dict[str, Any]] = []
    donation_seasons: list[dict[str, Any]] = []
    current_season_by_tag: dict[str, dict[str, int]] = {}

    for idx, (season_id, seg_dates) in enumerate(zip(season_ids, segmentos)):
        start_d = seg_dates[0]
        end_d = seg_dates[-1]
        is_current = idx == len(season_ids) - 1
        season_totals: dict[str, dict[str, int]] = defaultdict(
            lambda: {"doacoes": 0, "recebidas": 0}
        )

        prev_day_map: dict[str, dict[str, Any]] | None = None
        for d in seg_dates:
            day_season[d] = season_id
            semana_iso, _, _ = _iso_week_info(d)
            day_records = records_by_date[d]
            total_dia = 0

            for tag, rec in day_records.items():
                if prev_day_map is None or tag not in prev_day_map:
                    delta_don = rec["don"]
                    delta_rec = rec["rec"]
                else:
                    prev_rec = prev_day_map[tag]
                    delta_don = (
                        rec["don"] if rec["don"] < prev_rec["don"] else rec["don"] - prev_rec["don"]
                    )
                    delta_rec = (
                        rec["rec"] if rec["rec"] < prev_rec["rec"] else rec["rec"] - prev_rec["rec"]
                    )

                total_dia += delta_don
                weekly_don[(semana_iso, tag)]["doacoes"] += delta_don
                weekly_don[(semana_iso, tag)]["recebidas"] += delta_rec
                season_totals[tag]["doacoes"] += delta_don
                season_totals[tag]["recebidas"] += delta_rec

            daily_don_delta[d] = total_dia
            prev_day_map = day_records

        semana_fim, _, _ = _iso_week_info(end_d)
        active_donors = 0
        total_donations = 0
        total_received = 0
        top_donors_list: list[dict[str, Any]] = []

        for tag, tot in sorted(season_totals.items()):
            don = tot["doacoes"]
            rec_val = tot["recebidas"]
            total_donations += don
            total_received += rec_val
            if don > 0:
                active_donors += 1
            if don > 0 or rec_val > 0:
                nome = latest_member_info[tag]["nome"]
                event_rows.append(
                    {
                        "TIPO_EVENTO": "DOACAO_TEMPORADA",
                        "EVENTO_ID": f"DOACAO_{season_id}",
                        "DATA_INICIO": start_d,
                        "DATA_FIM": end_d,
                        "SEMANA_ISO": semana_fim,
                        "TAG": tag,
                        "NOME": nome,
                        "ESCALADO": 0,
                        "ATAQUES": 0,
                        "LIMITE_ATAQUES": 0,
                        "APROVEITAMENTO_PCT": None,
                        "ESTRELAS": 0,
                        "DESTRUICAO": 0,
                        "OURO_CAPITAL": 0,
                        "DOACOES": don,
                        "DOACOES_RECEBIDAS": rec_val,
                        "PONTOS_JOGOS_CLA": 0,
                        "ORIGEM_ID": "BACKFILL",
                    }
                )
                top_donors_list.append(
                    {
                        "tag": tag,
                        "name": nome,
                        "donations": don,
                        "received": rec_val,
                        "ratio": calcular_taxa_doacao(don, rec_val),
                    }
                )
            if is_current:
                current_season_by_tag[tag] = {"doacoes": don, "recebidas": rec_val}

        top_donors_list.sort(key=lambda x: (-x["donations"], x["tag"]))
        donation_seasons.append(
            {
                "season": season_id,
                "start_date": start_d,
                "end_date": end_d,
                "is_current": is_current,
                "total_donations": total_donations,
                "total_received": total_received,
                "active_donors": active_donors,
                "top_donors": top_donors_list[:10],
            }
        )

    return event_rows, weekly_don, donation_seasons, day_season, daily_don_delta, current_season_by_tag


def _reconstruir_jogos_cla(
    dates: list[str],
    snaps_by_date: dict[str, dict[str, dict[str, Any]]],
    latest_member_info: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Calcula deltas positivos de PONTOS_JOGOS_CLA ignorando o saldo histórico inicial."""
    prev_pts: dict[str, int] = {}
    agregado: dict[tuple[str, str], dict[str, Any]] = {}

    for d in dates:
        day_snaps = snaps_by_date.get(d, {})
        ym = d[:7]
        for tag, snap in day_snaps.items():
            pts = snap.get("pontos_jogos_cla")
            if pts is None:
                continue
            if tag not in prev_pts:
                prev_pts[tag] = pts
                continue
            delta = max(0, pts - prev_pts[tag])
            prev_pts[tag] = max(prev_pts[tag], pts)
            if delta <= 0:
                continue
            key = (ym, tag)
            entry = agregado.get(key)
            if entry is None:
                agregado[key] = {
                    "ym": ym,
                    "tag": tag,
                    "data_inicio": d,
                    "data_fim": d,
                    "pontos": delta,
                }
            else:
                entry["data_fim"] = d
                entry["pontos"] += delta

    event_rows: list[dict[str, Any]] = []
    for key in sorted(agregado.keys()):
        entry = agregado[key]
        tag = entry["tag"]
        semana_iso, _, _ = _iso_week_info(entry["data_fim"])
        event_rows.append(
            {
                "TIPO_EVENTO": "JOGOS_CLA",
                "EVENTO_ID": f"JOGOS_{entry['ym']}",
                "DATA_INICIO": entry["data_inicio"],
                "DATA_FIM": entry["data_fim"],
                "SEMANA_ISO": semana_iso,
                "TAG": tag,
                "NOME": latest_member_info[tag]["nome"] if tag in latest_member_info else "",
                "ESCALADO": 0,
                "ATAQUES": 0,
                "LIMITE_ATAQUES": 0,
                "APROVEITAMENTO_PCT": None,
                "ESTRELAS": 0,
                "DESTRUICAO": 0,
                "OURO_CAPITAL": 0,
                "DOACOES": 0,
                "DOACOES_RECEBIDAS": 0,
                "PONTOS_JOGOS_CLA": entry["pontos"],
                "ORIGEM_ID": "OFICIAL",
            }
        )
    return event_rows


def _calcular_meta_doacoes_semana(
    total_recebidas: int, doadores_ativos: int, cfg: HealthScoreConfig
) -> int:
    """Meta dinâmica de doações: fator * média recebida por doador, com clamp [min, max]."""
    if doadores_ativos <= 0 or total_recebidas <= 0:
        return int(cfg.meta_doacoes_min)
    meta_bruta = cfg.meta_doacoes_fator * (total_recebidas / doadores_ativos)
    return int(round(max(cfg.meta_doacoes_min, min(cfg.meta_doacoes_max, meta_bruta))))


def _calcular_limiar_ativo_doacao_semana(meta_semana: int, cfg: HealthScoreConfig) -> int:
    """Limiar de doação ativa da semana: percentual da meta semanal."""
    return int(round(meta_semana * cfg.limiar_ativo_doacao_pct))


def _calcular_health_score_semanal(
    *,
    doacoes: int,
    war_atk: int,
    war_poss: int,
    war_str: int,
    liga_atk: int,
    liga_poss: int,
    liga_str: int,
    cap_atk: int,
    cap_poss: int,
    cap_ouro: int,
    score_consistencia: float,
    meta_doacoes_semana: int,
    cfg: HealthScoreConfig,
) -> float:
    """Calcula Health Score (0-100) com redistribuição proporcional para pilares não aplicáveis."""
    pilares: list[tuple[float, float]] = []

    if cfg.peso_doacoes > 0:
        score_don = (
            min(100.0, (doacoes / meta_doacoes_semana) * 100.0)
            if meta_doacoes_semana > 0
            else (100.0 if doacoes > 0 else 0.0)
        )
        pilares.append((cfg.peso_doacoes, _clamp_score(score_don)))

    if war_poss > 0 and cfg.peso_guerra > 0:
        atk_pct = min(100.0, (war_atk / war_poss) * 100.0)
        str_pct = min(100.0, (war_str / (war_poss * 3.0)) * 100.0)
        pilares.append((cfg.peso_guerra, _clamp_score(0.70 * atk_pct + 0.30 * str_pct)))

    if liga_poss > 0 and cfg.peso_liga > 0:
        atk_pct = min(100.0, (liga_atk / liga_poss) * 100.0)
        str_pct = min(100.0, (liga_str / (liga_poss * 3.0)) * 100.0)
        pilares.append((cfg.peso_liga, _clamp_score(0.70 * atk_pct + 0.30 * str_pct)))

    if cap_poss > 0 and cfg.peso_capital > 0:
        atk_pct = min(100.0, (cap_atk / cap_poss) * 100.0)
        ouro_pct = (
            min(100.0, (cap_ouro / cfg.meta_ouro_capital) * 100.0)
            if cfg.meta_ouro_capital > 0
            else (100.0 if cap_ouro > 0 else 0.0)
        )
        pilares.append((cfg.peso_capital, _clamp_score(0.80 * atk_pct + 0.20 * ouro_pct)))

    if cfg.peso_consistencia > 0:
        pilares.append((cfg.peso_consistencia, _clamp_score(score_consistencia)))

    soma_pesos = sum(peso for peso, _ in pilares)
    if soma_pesos <= 0:
        return 0.0
    score = sum(peso * valor for peso, valor in pilares) / soma_pesos
    return round(_clamp_score(score), 1)


def _build_typed_df(
    rows: list[dict[str, Any]],
    columns: list[str],
    *,
    int_cols: tuple[str, ...] = (),
    nullable_int_cols: tuple[str, ...] = (),
    float_cols: tuple[str, ...] = (),
    nullable_float_cols: tuple[str, ...] = (),
    str_cols: tuple[str, ...] = (),
) -> pd.DataFrame:
    if not rows:
        df = pd.DataFrame({col: pd.Series(dtype="object") for col in columns})
    else:
        df = pd.DataFrame(rows, columns=columns)

    for col in int_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype("int64")
    for col in nullable_int_cols:
        vals = [None if (v is None or pd.isna(v)) else int(v) for v in df[col].tolist()]
        df[col] = pd.array(vals, dtype="Int64")
    for col in float_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype("float64")
    for col in nullable_float_cols:
        vals = [None if (v is None or pd.isna(v)) else float(v) for v in df[col].tolist()]
        df[col] = pd.array(vals, dtype="Float64")
    for col in str_cols:
        df[col] = df[col].fillna("").astype(str)

    return df[columns]


def modelar_dados_analiticos(
    df_dados: pd.DataFrame,
    df_snapshots: pd.DataFrame | None = None,
    df_cla_meta: pd.DataFrame | None = None,
    *,
    health_config: HealthScoreConfig | None = None,
    tz: tzinfo | str | None = None,
) -> AnalyticalDatasets:
    """Executa deduplicação, backfill retroativo, Health Score e monta as 4 abas analíticas."""
    cfg = health_config or HealthScoreConfig()
    tz_obj = resolver_timezone(tz)
    snaps_by_date = _carregar_snapshots_por_data(df_snapshots)
    meta_by_date = _carregar_cla_meta_por_data(df_cla_meta)
    dates, records_by_date, latest_member_info = _carregar_dados_unidos(df_dados, snaps_by_date)

    if not dates:
        empty_dim = _build_typed_df(
            [],
            DIM_MEMBROS_COLUMNS,
            int_cols=(
                "NIVEL_ATUAL",
                "TROFEUS_ATUAIS",
                "DIAS_NO_CLA_TOTAL",
                "DIAS_CONSECUTIVOS_ATUAIS",
                "QTD_RETORNOS",
                "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR",
                "DOACOES_TEMPORADA_ATUAL",
                "RECEBIDAS_TEMPORADA_ATUAL",
            ),
            nullable_int_cols=("CV_ATUAL",),
            float_cols=("HEALTH_SCORE_ATUAL", "TAXA_DOACAO_TEMPORADA_ATUAL"),
            str_cols=(
                "TAG",
                "NOME_ATUAL",
                "CARGO_ATUAL",
                "LIGA_TROFEUS_ATUAL",
                "ESCUDO_GUERRA",
                "STATUS",
                "DATA_ENTRADA",
                "DATA_ULTIMA_PRESENCA",
                "TEMPORADA_DOACAO_ATUAL",
            ),
        )
        empty_sem = _build_typed_df(
            [],
            FATO_SEMANAL_COLUMNS,
            int_cols=(
                "DIAS_PRESENTES_SEMANA",
                "DOACOES_SEMANA",
                "DOACOES_RECEBIDAS_SEMANA",
                "GUERRAS_ESCALADO",
                "ATAQUES_GUERRA",
                "GUERRA_ATAQUES_POSSIVEIS",
                "ESTRELAS_GUERRA",
                "DESTRUICAO_GUERRA",
                "ATAQUES_LIGA",
                "LIGA_ATAQUES_POSSIVEIS",
                "ESTRELAS_LIGA",
                "DESTRUICAO_LIGA",
                "ATAQUES_CAPITAL",
                "CAPITAL_ATAQUES_POSSIVEIS",
                "OURO_CAPITAL",
                "ATIVO_GUERRA",
                "ATIVO_LIGA",
                "ATIVO_CAPITAL",
                "ATIVO_DOACAO",
                "ATIVO_GERAL",
                "META_DOACOES_SEMANA",
                "LIMIAR_ATIVO_DOACAO_SEMANA",
            ),
            nullable_float_cols=(
                "APROVEITAMENTO_GUERRA_PCT",
                "APROVEITAMENTO_LIGA_PCT",
                "APROVEITAMENTO_CAPITAL_PCT",
            ),
            float_cols=("HEALTH_SCORE_SEMANAL",),
            str_cols=("SEMANA_ISO", "INICIO_SEMANA", "FIM_SEMANA", "TAG", "NOME", "CARGO"),
        )
        empty_ev = _build_typed_df(
            [],
            FATO_EVENTOS_COLUMNS,
            int_cols=(
                "ESCALADO",
                "ATAQUES",
                "LIMITE_ATAQUES",
                "ESTRELAS",
                "DESTRUICAO",
                "OURO_CAPITAL",
                "DOACOES",
                "DOACOES_RECEBIDAS",
                "PONTOS_JOGOS_CLA",
            ),
            nullable_float_cols=("APROVEITAMENTO_PCT",),
            str_cols=(
                "TIPO_EVENTO",
                "EVENTO_ID",
                "DATA_INICIO",
                "DATA_FIM",
                "SEMANA_ISO",
                "TAG",
                "NOME",
                "ORIGEM_ID",
            ),
        )
        empty_res = _build_typed_df(
            [],
            RESUMO_CLA_COLUMNS,
            int_cols=(
                "HEADCOUNT",
                "ENTRADAS",
                "SAIDAS",
                "MEMBROS_ATIVOS_SEMANA",
                "DOACOES_DIA_DELTA",
                "DOACOES_TEMPORADA_ACUM",
                "GUERRA_ATIVA",
                "LIGA_ATIVA",
            ),
            nullable_int_cols=(
                "CLAN_LEVEL",
                "CLAN_POINTS",
                "CLAN_CAPITAL_POINTS",
                "WAR_WIN_STREAK",
            ),
            float_cols=(
                "TURNOVER_PCT",
                "PCT_ATIVOS_SEMANA",
                "HEALTH_SCORE_MEDIO_SEMANA",
                "TROFEUS_MEDIOS",
            ),
            str_cols=("DATA_TRATADA", "SEMANA_ISO", "INICIO_SEMANA", "TEMPORADA_DOACAO", "WAR_LEAGUE"),
        )
        return AnalyticalDatasets(
            dim_membros=empty_dim,
            fato_semanal=empty_sem,
            fato_eventos=empty_ev,
            resumo_cla=empty_res,
            donation_seasons=[],
            clan_meta_latest={},
            dedup_totals={},
        )

    # 1. Reconstrução e deduplicação de eventos
    war_events, weekly_war, day_war_active = _reconstruir_guerras(
        dates, records_by_date, snaps_by_date, tz=tz_obj
    )
    cwl_events, weekly_cwl, day_liga_active = _reconstruir_cwl(
        dates, records_by_date, snaps_by_date
    )
    cap_events, weekly_cap = _reconstruir_capital(
        dates, records_by_date, snaps_by_date, cfg, tz=tz_obj
    )
    (
        don_events,
        weekly_don,
        donation_seasons,
        day_season,
        daily_don_delta,
        current_season_by_tag,
    ) = _reconstruir_doacoes(dates, records_by_date, latest_member_info)
    jogos_events = _reconstruir_jogos_cla(dates, snaps_by_date, latest_member_info)

    all_events = war_events + cwl_events + cap_events + don_events + jogos_events
    all_events.sort(
        key=lambda r: (r["DATA_FIM"], r["TIPO_EVENTO"], r["EVENTO_ID"], r["TAG"])
    )

    # 2. Presença por membro e por semana
    week_days_count: dict[str, int] = defaultdict(int)
    week_bounds: dict[str, tuple[str, str]] = {}
    member_dates: dict[str, list[str]] = defaultdict(list)
    member_week_days: dict[tuple[str, str], int] = defaultdict(int)
    member_week_last_rec: dict[tuple[str, str], dict[str, Any]] = {}
    latest_snap_by_tag: dict[str, dict[str, Any]] = {}

    for d in dates:
        sem_iso, sem_ini, sem_fim = _iso_week_info(d)
        week_days_count[sem_iso] += 1
        week_bounds[sem_iso] = (sem_ini, sem_fim)
        for tag, rec in records_by_date[d].items():
            member_dates[tag].append(d)
            member_week_days[(sem_iso, tag)] += 1
            member_week_last_rec[(sem_iso, tag)] = rec
        for tag, snap in snaps_by_date.get(d, {}).items():
            latest_snap_by_tag[tag] = snap

    # Registrar bounds de semanas que aparecem apenas via eventos (ex: fim de semana fora de coleta)
    chaves_semanais: set[tuple[str, str]] = set(member_week_days.keys())
    for k in (
        list(weekly_war.keys())
        + list(weekly_cwl.keys())
        + list(weekly_cap.keys())
        + list(weekly_don.keys())
    ):
        chaves_semanais.add(k)
        sem_iso = k[0]
        if sem_iso not in week_bounds:
            # Reconstrói início/fim a partir do formato YYYY-Www
            ano_str, wk_str = sem_iso.split("-W")
            inicio = date.fromisocalendar(int(ano_str), int(wk_str), 1)
            fim = inicio + timedelta(days=6)
            week_bounds[sem_iso] = (inicio.isoformat(), fim.isoformat())

    # 2.1 Meta dinâmica de doações e limiar ativo por semana
    total_recebidas_por_semana: dict[str, int] = defaultdict(int)
    doadores_ativos_por_semana: dict[str, int] = defaultdict(int)
    for (sem_iso_k, _tag_k), w in weekly_don.items():
        total_recebidas_por_semana[sem_iso_k] += w["recebidas"]
        if w["doacoes"] > 0:
            doadores_ativos_por_semana[sem_iso_k] += 1
    meta_doacoes_por_semana: dict[str, int] = {}
    limiar_ativo_doacao_por_semana: dict[str, int] = {}
    for sem_iso_k in {k[0] for k in chaves_semanais}:
        meta_k = _calcular_meta_doacoes_semana(
            total_recebidas_por_semana.get(sem_iso_k, 0),
            doadores_ativos_por_semana.get(sem_iso_k, 0),
            cfg,
        )
        meta_doacoes_por_semana[sem_iso_k] = meta_k
        limiar_ativo_doacao_por_semana[sem_iso_k] = _calcular_limiar_ativo_doacao_semana(
            meta_k, cfg
        )

    # 3. Montar FATO_SEMANAL base e calcular consistência + Health Score por membro
    semanal_por_tag: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for sem_iso, tag in chaves_semanais:
        sem_ini, sem_fim = week_bounds[sem_iso]
        ref_rec = member_week_last_rec.get((sem_iso, tag)) or latest_member_info[tag]
        w_war = weekly_war.get((sem_iso, tag))
        w_cwl = weekly_cwl.get((sem_iso, tag))
        w_cap = weekly_cap.get((sem_iso, tag))
        w_don = weekly_don.get((sem_iso, tag))

        don_sem = w_don["doacoes"] if w_don else 0
        rec_sem = w_don["recebidas"] if w_don else 0
        guerras_esc = w_war["guerras_escalado"] if w_war else 0
        war_atk = w_war["ataques"] if w_war else 0
        war_poss = w_war["possiveis"] if w_war else 0
        war_str = w_war["estrelas"] if w_war else 0
        war_des = w_war["destruicao"] if w_war else 0

        liga_atk = w_cwl["ataques"] if w_cwl else 0
        liga_poss = w_cwl["possiveis"] if w_cwl else 0
        liga_str = w_cwl["estrelas"] if w_cwl else 0
        liga_des = w_cwl["destruicao"] if w_cwl else 0

        cap_atk = w_cap["ataques"] if w_cap else 0
        cap_poss = w_cap["possiveis"] if w_cap else 0
        cap_ouro = w_cap["ouro"] if w_cap else 0

        ativo_guerra = 1 if war_atk > 0 else 0
        ativo_liga = 1 if liga_atk > 0 else 0
        ativo_capital = 1 if cap_atk > 0 else 0
        limiar_sem = limiar_ativo_doacao_por_semana[sem_iso]
        if limiar_sem > 0:
            ativo_doacao = 1 if don_sem >= limiar_sem else 0
        else:
            ativo_doacao = 1 if don_sem > 0 else 0
        ativo_geral = 1 if (ativo_guerra or ativo_liga or ativo_capital or ativo_doacao) else 0

        semanal_por_tag[tag].append(
            {
                "SEMANA_ISO": sem_iso,
                "INICIO_SEMANA": sem_ini,
                "FIM_SEMANA": sem_fim,
                "TAG": tag,
                "NOME": ref_rec["nome"],
                "CARGO": ref_rec["cargo"],
                "DIAS_PRESENTES_SEMANA": member_week_days.get((sem_iso, tag), 0),
                "DOACOES_SEMANA": don_sem,
                "DOACOES_RECEBIDAS_SEMANA": rec_sem,
                "GUERRAS_ESCALADO": guerras_esc,
                "ATAQUES_GUERRA": war_atk,
                "GUERRA_ATAQUES_POSSIVEIS": war_poss,
                "ESTRELAS_GUERRA": war_str,
                "DESTRUICAO_GUERRA": war_des,
                "APROVEITAMENTO_GUERRA_PCT": _calcular_pct(war_atk, war_poss),
                "ATAQUES_LIGA": liga_atk,
                "LIGA_ATAQUES_POSSIVEIS": liga_poss,
                "ESTRELAS_LIGA": liga_str,
                "DESTRUICAO_LIGA": liga_des,
                "APROVEITAMENTO_LIGA_PCT": _calcular_pct(liga_atk, liga_poss),
                "ATAQUES_CAPITAL": cap_atk,
                "CAPITAL_ATAQUES_POSSIVEIS": cap_poss,
                "OURO_CAPITAL": cap_ouro,
                "APROVEITAMENTO_CAPITAL_PCT": _calcular_pct(cap_atk, cap_poss),
                "ATIVO_GUERRA": ativo_guerra,
                "ATIVO_LIGA": ativo_liga,
                "ATIVO_CAPITAL": ativo_capital,
                "ATIVO_DOACAO": ativo_doacao,
                "ATIVO_GERAL": ativo_geral,
                "META_DOACOES_SEMANA": meta_doacoes_por_semana[sem_iso],
                "LIMIAR_ATIVO_DOACAO_SEMANA": limiar_sem,
                "HEALTH_SCORE_SEMANAL": 0.0,
            }
        )

    janela = max(1, cfg.janelas_consistencia_semanas)
    fato_semanal_rows: list[dict[str, Any]] = []
    for tag, rows_tag in semanal_por_tag.items():
        rows_tag.sort(key=lambda r: r["INICIO_SEMANA"])
        for idx, row in enumerate(rows_tag):
            win = rows_tag[max(0, idx - janela + 1) : idx + 1]
            score_cons = (sum(w["ATIVO_GERAL"] for w in win) / len(win)) * 100.0
            row["HEALTH_SCORE_SEMANAL"] = _calcular_health_score_semanal(
                doacoes=row["DOACOES_SEMANA"],
                war_atk=row["ATAQUES_GUERRA"],
                war_poss=row["GUERRA_ATAQUES_POSSIVEIS"],
                war_str=row["ESTRELAS_GUERRA"],
                liga_atk=row["ATAQUES_LIGA"],
                liga_poss=row["LIGA_ATAQUES_POSSIVEIS"],
                liga_str=row["ESTRELAS_LIGA"],
                cap_atk=row["ATAQUES_CAPITAL"],
                cap_poss=row["CAPITAL_ATAQUES_POSSIVEIS"],
                cap_ouro=row["OURO_CAPITAL"],
                score_consistencia=score_cons,
                meta_doacoes_semana=row["META_DOACOES_SEMANA"],
                cfg=cfg,
            )
            fato_semanal_rows.append(row)

    fato_semanal_rows.sort(key=lambda r: (r["INICIO_SEMANA"], r["TAG"]))

    # 4. Montar DIM_MEMBROS (1 linha por TAG)
    max_date = dates[-1]
    date_to_idx = {d: i for i, d in enumerate(dates)}
    latest_week = max(week_days_count.keys(), key=lambda w: week_bounds[w][0])
    is_latest_week_incomplete = week_days_count[latest_week] < cfg.min_dias_semana_consolidada
    current_donation_season = donation_seasons[-1]["season"] if donation_seasons else ""

    dim_rows: list[dict[str, Any]] = []
    for tag, last_rec in latest_member_info.items():
        snap = latest_snap_by_tag.get(tag)
        m_dates = member_dates[tag]
        idxs = [date_to_idx[d] for d in m_dates]
        status = "ATIVO" if max_date in m_dates else "INATIVO"
        qtd_retornos = sum(1 for a, b in zip(idxs, idxs[1:]) if b - a > 1)

        if status == "ATIVO":
            dias_consec = 1
            for a, b in zip(reversed(idxs[:-1]), reversed(idxs[1:])):
                if b - a == 1:
                    dias_consec += 1
                else:
                    break
        else:
            dias_consec = 0

        rows_tag = semanal_por_tag.get(tag, [])
        # Semanas seguidas sem contribuir (proteção contra semana em curso incompleta)
        semanas_sem_contribuir = 0
        if rows_tag:
            newest = rows_tag[-1]
            if is_latest_week_incomplete and newest["SEMANA_ISO"] == latest_week:
                if newest["ATIVO_GERAL"] == 1:
                    semanas_sem_contribuir = 0
                elif len(rows_tag) > 1:
                    for r in reversed(rows_tag[:-1]):
                        if r["ATIVO_GERAL"] == 0:
                            semanas_sem_contribuir += 1
                        else:
                            break
                else:
                    semanas_sem_contribuir = 0
            else:
                for r in reversed(rows_tag):
                    if r["ATIVO_GERAL"] == 0:
                        semanas_sem_contribuir += 1
                    else:
                        break

        # Health Score atual (média ponderada das últimas até 4 semanas consolidadas)
        consolidated = (
            [r for r in rows_tag if r["SEMANA_ISO"] != latest_week]
            if is_latest_week_incomplete
            else rows_tag
        )
        base_score_rows = consolidated[-4:] if consolidated else rows_tag[-4:]
        if base_score_rows:
            recent_first = list(reversed(base_score_rows))
            pesos = _HEALTH_SCORE_RECENCY_WEIGHTS[: len(recent_first)]
            soma_p = sum(pesos)
            health_atual = round(
                _clamp_score(
                    sum(w * r["HEALTH_SCORE_SEMANAL"] for w, r in zip(pesos, recent_first)) / soma_p
                ),
                1,
            )
        else:
            health_atual = 0.0

        cur_don = current_season_by_tag.get(tag, {"doacoes": 0, "recebidas": 0})
        don_atual = cur_don["doacoes"]
        rec_atual = cur_don["recebidas"]

        dim_rows.append(
            {
                "TAG": tag,
                "NOME_ATUAL": last_rec["nome"],
                "CARGO_ATUAL": last_rec["cargo"],
                "NIVEL_ATUAL": last_rec["nivel"],
                "TROFEUS_ATUAIS": last_rec["trofeus"],
                "CV_ATUAL": snap["cv"] if snap else None,
                "LIGA_TROFEUS_ATUAL": snap["liga_trofeus"] if snap else "",
                "ESCUDO_GUERRA": snap["escudo_guerra"] if snap else "",
                "STATUS": status,
                "DATA_ENTRADA": m_dates[0],
                "DATA_ULTIMA_PRESENCA": m_dates[-1],
                "DIAS_NO_CLA_TOTAL": len(idxs),
                "DIAS_CONSECUTIVOS_ATUAIS": dias_consec,
                "QTD_RETORNOS": qtd_retornos,
                "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR": semanas_sem_contribuir,
                "HEALTH_SCORE_ATUAL": health_atual,
                "TEMPORADA_DOACAO_ATUAL": current_donation_season,
                "DOACOES_TEMPORADA_ATUAL": don_atual,
                "RECEBIDAS_TEMPORADA_ATUAL": rec_atual,
                "TAXA_DOACAO_TEMPORADA_ATUAL": calcular_taxa_doacao(don_atual, rec_atual),
            }
        )

    dim_rows.sort(
        key=lambda r: (0 if r["STATUS"] == "ATIVO" else 1, -r["HEALTH_SCORE_ATUAL"], r["TAG"])
    )

    # 5. Montar RESUMO_CLA (série temporal diária)
    semanal_por_semana: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in fato_semanal_rows:
        semanal_por_semana[row["SEMANA_ISO"]].append(row)

    resumo_rows: list[dict[str, Any]] = []
    prev_tags: set[str] | None = None
    prev_hc = 0
    acum_season: dict[str, int] = defaultdict(int)

    for d in dates:
        sem_iso, sem_ini, _ = _iso_week_info(d)
        day_records = records_by_date[d]
        cur_tags = set(day_records.keys())
        hc = len(cur_tags)

        if prev_tags is None:
            entradas = 0
            saidas = 0
            turnover_pct = 0.0
        else:
            entradas = len(cur_tags - prev_tags)
            saidas = len(prev_tags - cur_tags)
            avg_hc = (prev_hc + hc) / 2.0
            turnover_pct = round(((entradas + saidas) / 2.0) / avg_hc * 100.0, 2) if avg_hc > 0 else 0.0

        sem_rows = semanal_por_semana.get(sem_iso, [])
        ativos_sem = sum(1 for r in sem_rows if r["ATIVO_GERAL"] == 1)
        pct_ativos_sem = round((ativos_sem / len(sem_rows)) * 100.0, 1) if sem_rows else 0.0
        hs_medio_sem = (
            round(sum(r["HEALTH_SCORE_SEMANAL"] for r in sem_rows) / len(sem_rows), 1)
            if sem_rows
            else 0.0
        )

        season_id = day_season.get(d, "")
        don_delta = daily_don_delta.get(d, 0)
        acum_season[season_id] += don_delta
        trofeus_medios = (
            round(sum(r["trofeus"] for r in day_records.values()) / hc, 1) if hc > 0 else 0.0
        )

        meta = meta_by_date.get(d)
        resumo_rows.append(
            {
                "DATA_TRATADA": d,
                "SEMANA_ISO": sem_iso,
                "INICIO_SEMANA": sem_ini,
                "HEADCOUNT": hc,
                "ENTRADAS": entradas,
                "SAIDAS": saidas,
                "TURNOVER_PCT": turnover_pct,
                "MEMBROS_ATIVOS_SEMANA": ativos_sem,
                "PCT_ATIVOS_SEMANA": pct_ativos_sem,
                "HEALTH_SCORE_MEDIO_SEMANA": hs_medio_sem,
                "TEMPORADA_DOACAO": season_id,
                "DOACOES_DIA_DELTA": don_delta,
                "DOACOES_TEMPORADA_ACUM": acum_season[season_id],
                "GUERRA_ATIVA": 1 if day_war_active.get(d) else 0,
                "LIGA_ATIVA": 1 if day_liga_active.get(d) else 0,
                "CLAN_LEVEL": meta["clan_level"] if meta else None,
                "CLAN_POINTS": meta["clan_points"] if meta else None,
                "CLAN_CAPITAL_POINTS": meta["clan_capital_points"] if meta else None,
                "WAR_WIN_STREAK": meta["war_win_streak"] if meta else None,
                "WAR_LEAGUE": meta["war_league"] if meta else "",
                "TROFEUS_MEDIOS": trofeus_medios,
            }
        )

        prev_tags = cur_tags
        prev_hc = hc

    # Totais deduplicados para auditoria e dashboard
    war_event_ids = {r["EVENTO_ID"] for r in war_events}
    cwl_event_ids = {r["EVENTO_ID"] for r in cwl_events}
    cap_event_ids = {r["EVENTO_ID"] for r in cap_events}
    don_event_ids = {r["EVENTO_ID"] for r in don_events}
    jogos_event_ids = {r["EVENTO_ID"] for r in jogos_events}

    dedup_totals = {
        "war_events_count": len(war_event_ids),
        "war_attacks": sum(r["ATAQUES"] for r in war_events),
        "war_stars": sum(r["ESTRELAS"] for r in war_events),
        "cwl_seasons_count": len(cwl_event_ids),
        "cwl_attacks": sum(r["ATAQUES"] for r in cwl_events),
        "cwl_stars": sum(r["ESTRELAS"] for r in cwl_events),
        "capital_raids_count": len(cap_event_ids),
        "capital_attacks": sum(r["ATAQUES"] for r in cap_events),
        "capital_gold": sum(r["OURO_CAPITAL"] for r in cap_events),
        "donation_seasons_count": len(don_event_ids),
        "total_donations": sum(r["DOACOES"] for r in don_events),
        "total_received": sum(r["DOACOES_RECEBIDAS"] for r in don_events),
        "clan_games_events_count": len(jogos_event_ids),
        "clan_games_points_delta": sum(r["PONTOS_JOGOS_CLA"] for r in jogos_events),
    }

    clan_meta_latest: dict[str, Any] = {}
    if meta_by_date:
        latest_meta_date = max(meta_by_date.keys())
        clan_meta_latest = dict(meta_by_date[latest_meta_date])

    df_dim = _build_typed_df(
        dim_rows,
        DIM_MEMBROS_COLUMNS,
        int_cols=(
            "NIVEL_ATUAL",
            "TROFEUS_ATUAIS",
            "DIAS_NO_CLA_TOTAL",
            "DIAS_CONSECUTIVOS_ATUAIS",
            "QTD_RETORNOS",
            "SEMANAS_SEGUIDAS_SEM_CONTRIBUIR",
            "DOACOES_TEMPORADA_ATUAL",
            "RECEBIDAS_TEMPORADA_ATUAL",
        ),
        nullable_int_cols=("CV_ATUAL",),
        float_cols=("HEALTH_SCORE_ATUAL", "TAXA_DOACAO_TEMPORADA_ATUAL"),
        str_cols=(
            "TAG",
            "NOME_ATUAL",
            "CARGO_ATUAL",
            "LIGA_TROFEUS_ATUAL",
            "ESCUDO_GUERRA",
            "STATUS",
            "DATA_ENTRADA",
            "DATA_ULTIMA_PRESENCA",
            "TEMPORADA_DOACAO_ATUAL",
        ),
    )

    df_semanal = _build_typed_df(
        fato_semanal_rows,
        FATO_SEMANAL_COLUMNS,
        int_cols=(
            "DIAS_PRESENTES_SEMANA",
            "DOACOES_SEMANA",
            "DOACOES_RECEBIDAS_SEMANA",
            "GUERRAS_ESCALADO",
            "ATAQUES_GUERRA",
            "GUERRA_ATAQUES_POSSIVEIS",
            "ESTRELAS_GUERRA",
            "DESTRUICAO_GUERRA",
            "ATAQUES_LIGA",
            "LIGA_ATAQUES_POSSIVEIS",
            "ESTRELAS_LIGA",
            "DESTRUICAO_LIGA",
            "ATAQUES_CAPITAL",
            "CAPITAL_ATAQUES_POSSIVEIS",
            "OURO_CAPITAL",
            "ATIVO_GUERRA",
            "ATIVO_LIGA",
            "ATIVO_CAPITAL",
            "ATIVO_DOACAO",
            "ATIVO_GERAL",
            "META_DOACOES_SEMANA",
            "LIMIAR_ATIVO_DOACAO_SEMANA",
        ),
        nullable_float_cols=(
            "APROVEITAMENTO_GUERRA_PCT",
            "APROVEITAMENTO_LIGA_PCT",
            "APROVEITAMENTO_CAPITAL_PCT",
        ),
        float_cols=("HEALTH_SCORE_SEMANAL",),
        str_cols=("SEMANA_ISO", "INICIO_SEMANA", "FIM_SEMANA", "TAG", "NOME", "CARGO"),
    )

    df_eventos = _build_typed_df(
        all_events,
        FATO_EVENTOS_COLUMNS,
        int_cols=(
            "ESCALADO",
            "ATAQUES",
            "LIMITE_ATAQUES",
            "ESTRELAS",
            "DESTRUICAO",
            "OURO_CAPITAL",
            "DOACOES",
            "DOACOES_RECEBIDAS",
            "PONTOS_JOGOS_CLA",
        ),
        nullable_float_cols=("APROVEITAMENTO_PCT",),
        str_cols=(
            "TIPO_EVENTO",
            "EVENTO_ID",
            "DATA_INICIO",
            "DATA_FIM",
            "SEMANA_ISO",
            "TAG",
            "NOME",
            "ORIGEM_ID",
        ),
    )

    df_resumo = _build_typed_df(
        resumo_rows,
        RESUMO_CLA_COLUMNS,
        int_cols=(
            "HEADCOUNT",
            "ENTRADAS",
            "SAIDAS",
            "MEMBROS_ATIVOS_SEMANA",
            "DOACOES_DIA_DELTA",
            "DOACOES_TEMPORADA_ACUM",
            "GUERRA_ATIVA",
            "LIGA_ATIVA",
        ),
        nullable_int_cols=(
            "CLAN_LEVEL",
            "CLAN_POINTS",
            "CLAN_CAPITAL_POINTS",
            "WAR_WIN_STREAK",
        ),
        float_cols=(
            "TURNOVER_PCT",
            "PCT_ATIVOS_SEMANA",
            "HEALTH_SCORE_MEDIO_SEMANA",
            "TROFEUS_MEDIOS",
        ),
        str_cols=("DATA_TRATADA", "SEMANA_ISO", "INICIO_SEMANA", "TEMPORADA_DOACAO", "WAR_LEAGUE"),
    )

    return AnalyticalDatasets(
        dim_membros=df_dim,
        fato_semanal=df_semanal,
        fato_eventos=df_eventos,
        resumo_cla=df_resumo,
        donation_seasons=donation_seasons,
        clan_meta_latest=clan_meta_latest,
        dedup_totals=dedup_totals,
    )
