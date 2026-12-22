"""Transformações puras e serialização tipada para DADOS, SNAPSHOTS_ENRIQUECIDOS e CLA_META_RAW."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, tzinfo
from typing import Any, Mapping

import pandas as pd

from src.config import (
    CLA_META_RAW_COLUMNS,
    DADOS_COLUMNS,
    SNAPSHOTS_ENRIQUECIDOS_COLUMNS,
    normalizar_tag,
    resolver_timezone,
)

MAPA_CARGOS: dict[str, str] = {
    "leader": "LÍDER",
    "coLeader": "COLÍDER",
    "admin": "ANCIÃO",
    "member": "MEMBRO",
}


@dataclass
class PipelineDatasets:
    """Conjunto de DataFrames prontos para carga no Google Sheets."""

    dados: pd.DataFrame
    snapshots_enriquecidos: pd.DataFrame
    cla_meta: pd.DataFrame
    data_coleta: str
    data_tratada: str


def to_int(valor: Any, default: int = 0) -> int:
    """Converte um valor numérico para int de forma segura."""
    if valor is None or isinstance(valor, bool):
        return default
    try:
        if pd.isna(valor):
            return default
        return int(round(float(valor)))
    except (TypeError, ValueError):
        return default


def calcular_taxa_doacao(doacoes: int, recebidas: int) -> float:
    """Calcula a taxa de doação mantendo exatamente a regra de negócio histórica."""
    if doacoes == 0 and recebidas == 0:
        return 0.0
    if doacoes > 0 and recebidas == 0:
        return 1.0
    return round(doacoes / recebidas, 4)


def extrair_liga_trofeus(membro: Mapping[str, Any]) -> str:
    """Extrai o nome da liga de troféus (suporta leagueTier novo e league legado)."""
    liga = membro.get("leagueTier") or membro.get("league") or {}
    if isinstance(liga, Mapping):
        return str(liga.get("name") or "")
    return ""


def extrair_pontos_jogos_cla(perfil: Mapping[str, Any]) -> int:
    """Extrai o valor da conquista 'Games Champion' (Jogos do Clã)."""
    achievements = perfil.get("achievements") or []
    for ach in achievements:
        if not isinstance(ach, Mapping):
            continue
        nome = str(ach.get("name") or "").strip().lower()
        if nome == "games champion":
            return to_int(ach.get("value"), default=0)
    return 0


def _processar_guerra_atual(
    dados_guerra: Mapping[str, Any] | None,
) -> tuple[str, str, dict[str, dict[str, int]]]:
    if not isinstance(dados_guerra, Mapping):
        return "", "", {}

    estado = str(dados_guerra.get("state") or "")
    if not estado or estado == "notInWar":
        return estado, "", {}

    end_time = str(dados_guerra.get("endTime") or "")
    limite_ataques = to_int(dados_guerra.get("attacksPerMember"), default=2)
    por_tag: dict[str, dict[str, int]] = {}

    clan_obj = dados_guerra.get("clan") or {}
    for membro in clan_obj.get("members") or []:
        if not isinstance(membro, Mapping) or not membro.get("tag"):
            continue
        tag = normalizar_tag(str(membro["tag"]))
        ataques = membro.get("attacks") or []
        por_tag[tag] = {
            "guerra_ataques": len(ataques),
            "guerra_estrelas": sum(to_int(a.get("stars")) for a in ataques if isinstance(a, Mapping)),
            "guerra_destruicao_total": sum(
                to_int(a.get("destructionPercentage")) for a in ataques if isinstance(a, Mapping)
            ),
            "escalado_guerra": 1,
            "guerra_limite_ataques": limite_ataques,
        }

    return estado, end_time, por_tag


def _processar_liga_cwl(
    dados_liga_grupo: Mapping[str, Any] | None,
    guerras_cwl: list[dict] | None,
    clan_tag: str,
) -> tuple[str, dict[str, dict[str, int]]]:
    if not isinstance(dados_liga_grupo, Mapping) or dados_liga_grupo.get("state") == "notInWar":
        return "", {}

    temporada = str(dados_liga_grupo.get("season") or "")
    tag_cla_norm = normalizar_tag(clan_tag)
    acumulado: dict[str, dict[str, int]] = {}

    for dados_cwl in guerras_cwl or []:
        if not isinstance(dados_cwl, Mapping):
            continue
        if dados_cwl.get("state") not in ("inWar", "warEnded"):
            continue

        clan_obj = dados_cwl.get("clan") or {}
        opp_obj = dados_cwl.get("opponent") or {}
        clan_tag_cwl = normalizar_tag(str(clan_obj["tag"])) if clan_obj.get("tag") else ""
        opp_tag_cwl = normalizar_tag(str(opp_obj["tag"])) if opp_obj.get("tag") else ""

        if clan_tag_cwl == tag_cla_norm:
            nosso_cla = clan_obj
        elif opp_tag_cwl == tag_cla_norm:
            nosso_cla = opp_obj
        else:
            continue

        for membro in nosso_cla.get("members") or []:
            if not isinstance(membro, Mapping) or not membro.get("tag"):
                continue
            tag = normalizar_tag(str(membro["tag"]))
            ataques = membro.get("attacks") or []
            entrada = acumulado.setdefault(
                tag,
                {
                    "liga_ataques": 0,
                    "liga_estrelas": 0,
                    "liga_destruicao_total": 0,
                    "liga_dias_escalado": 0,
                },
            )
            entrada["liga_ataques"] += len(ataques)
            entrada["liga_estrelas"] += sum(
                to_int(a.get("stars")) for a in ataques if isinstance(a, Mapping)
            )
            entrada["liga_destruicao_total"] += sum(
                to_int(a.get("destructionPercentage")) for a in ataques if isinstance(a, Mapping)
            )
            entrada["liga_dias_escalado"] += 1

    return temporada, acumulado


def _processar_capital(
    dados_capital: Mapping[str, Any] | None,
) -> tuple[str, str, dict[str, dict[str, int]]]:
    if not isinstance(dados_capital, Mapping):
        return "", "", {}

    items = dados_capital.get("items") or []
    if not items or not isinstance(items[0], Mapping):
        return "", "", {}

    raid = items[0]
    start_time = str(raid.get("startTime") or "")
    estado = str(raid.get("state") or "")
    por_tag: dict[str, dict[str, int]] = {}

    for membro in raid.get("members") or []:
        if not isinstance(membro, Mapping) or not membro.get("tag"):
            continue
        tag = normalizar_tag(str(membro["tag"]))
        por_tag[tag] = {
            "capital_ataques": to_int(membro.get("attacks")),
            "capital_ouro": to_int(membro.get("capitalResourcesLooted")),
            "capital_limite_ataques": to_int(membro.get("attackLimit"))
            + to_int(membro.get("bonusAttackLimit")),
        }

    return start_time, estado, por_tag


def transformar_tudo(
    *,
    dados_cla: Mapping[str, Any],
    dados_guerra: Mapping[str, Any] | None,
    dados_liga_grupo: Mapping[str, Any] | None,
    guerras_cwl: list[dict] | None,
    dados_capital: Mapping[str, Any] | None,
    perfis_jogadores: Mapping[str, dict | None] | None,
    clan_tag: str,
    data_coleta_dt: datetime | None = None,
    tz: tzinfo | str | None = None,
) -> PipelineDatasets:
    """Constrói os DataFrames de DADOS, SNAPSHOTS_ENRIQUECIDOS e CLA_META_RAW."""
    member_list = dados_cla.get("memberList")
    if not member_list:
        raise ValueError("memberList do clã está vazio ou ausente.")

    tz_obj = resolver_timezone(tz)
    if data_coleta_dt is not None:
        agora = (
            data_coleta_dt.replace(tzinfo=tz_obj)
            if data_coleta_dt.tzinfo is None
            else data_coleta_dt.astimezone(tz_obj)
        )
    else:
        agora = datetime.now(tz_obj)
    data_coleta = agora.strftime("%Y-%m-%d %H:%M:%S")
    data_tratada = agora.strftime("%Y-%m-%d")

    tag_cla_norm = normalizar_tag(str(dados_cla.get("tag") or clan_tag))

    guerra_estado, guerra_end_time, guerra_por_tag = _processar_guerra_atual(dados_guerra)
    liga_temporada, liga_por_tag = _processar_liga_cwl(dados_liga_grupo, guerras_cwl, tag_cla_norm)
    capital_start_time, capital_estado, capital_por_tag = _processar_capital(dados_capital)

    perfis_norm: dict[str, dict | None] = {}
    for raw_tag, perfil in (perfis_jogadores or {}).items():
        perfis_norm[normalizar_tag(raw_tag)] = perfil if isinstance(perfil, dict) else None

    # Base de membros normalizada
    registros_base: list[dict[str, Any]] = []
    registros_enriquecidos_base: list[dict[str, Any]] = []
    for membro in member_list:
        tag = normalizar_tag(str(membro["tag"]))
        doacoes = to_int(membro.get("donations"))
        recebidas = to_int(membro.get("donationsReceived"))
        role_raw = str(membro.get("role") or "")
        cargo = MAPA_CARGOS.get(role_raw, role_raw)

        registros_base.append(
            {
                "TAG": tag,
                "NOME": str(membro.get("name") or ""),
                "CARGO": cargo,
                "NÍVEL": to_int(membro.get("expLevel")),
                "TROFÉUS": to_int(membro.get("trophies")),
                "DOAÇÕES": doacoes,
                "DOAÇÕES_RECEBIDAS": recebidas,
                "TAXA_DOAÇÃO": float(calcular_taxa_doacao(doacoes, recebidas)),
            }
        )

        perfil = perfis_norm.get(tag)
        if perfil is not None:
            escudo_guerra = str(perfil.get("warPreference") or "")
            estrelas_total: int | None = to_int(perfil.get("warStars"))
            contribuicao_capital_total: int | None = to_int(perfil.get("clanCapitalContributions"))
            pontos_jogos_cla: int | None = extrair_pontos_jogos_cla(perfil)
        else:
            escudo_guerra = ""
            estrelas_total = None
            contribuicao_capital_total = None
            pontos_jogos_cla = None

        registros_enriquecidos_base.append(
            {
                "DATA_COLETA": data_coleta,
                "DATA_TRATADA": data_tratada,
                "TAG": tag,
                "CV": to_int(membro.get("townHallLevel")),
                "LIGA_TROFEUS": extrair_liga_trofeus(membro),
                "RANK_CLA": to_int(membro.get("clanRank")),
                "GUERRA_ESTADO": guerra_estado,
                "GUERRA_END_TIME": guerra_end_time,
                "LIGA_TEMPORADA": liga_temporada,
                "CAPITAL_START_TIME": capital_start_time,
                "CAPITAL_ESTADO": capital_estado,
                "ESCUDO_GUERRA": escudo_guerra,
                "ESTRELAS_GUERRA_TOTAL": estrelas_total,
                "CONTRIBUICAO_CAPITAL_TOTAL": contribuicao_capital_total,
                "PONTOS_JOGOS_CLA": pontos_jogos_cla,
            }
        )

    df_base = pd.DataFrame(registros_base)
    df_enr_base = pd.DataFrame(registros_enriquecidos_base)

    # DataFrames de eventos para left merge (tipagem explícita pós-merge)
    df_guerra = pd.DataFrame(
        [{"TAG": tag, **valores} for tag, valores in guerra_por_tag.items()]
    )
    df_liga = pd.DataFrame(
        [{"TAG": tag, **valores} for tag, valores in liga_por_tag.items()]
    )
    df_capital = pd.DataFrame(
        [{"TAG": tag, **valores} for tag, valores in capital_por_tag.items()]
    )

    # --- DADOS (17 colunas exatas) ---
    df_dados = df_base.copy()
    if not df_guerra.empty:
        df_dados = pd.merge(
            df_dados,
            df_guerra[["TAG", "guerra_ataques", "guerra_estrelas", "guerra_destruicao_total"]],
            on="TAG",
            how="left",
        )
    else:
        df_dados["guerra_ataques"] = 0
        df_dados["guerra_estrelas"] = 0
        df_dados["guerra_destruicao_total"] = 0

    if not df_liga.empty:
        df_dados = pd.merge(
            df_dados,
            df_liga[["TAG", "liga_ataques", "liga_estrelas", "liga_destruicao_total"]],
            on="TAG",
            how="left",
        )
    else:
        df_dados["liga_ataques"] = 0
        df_dados["liga_estrelas"] = 0
        df_dados["liga_destruicao_total"] = 0

    if not df_capital.empty:
        df_dados = pd.merge(
            df_dados,
            df_capital[["TAG", "capital_ataques", "capital_ouro"]],
            on="TAG",
            how="left",
        )
    else:
        df_dados["capital_ataques"] = 0
        df_dados["capital_ouro"] = 0

    df_dados = df_dados.rename(
        columns={
            "guerra_ataques": "ATAQUES_GUERRA",
            "guerra_estrelas": "ESTRELAS_GUERRA",
            "guerra_destruicao_total": "DESTRUIÇÃO_GUERRA",
            "liga_ataques": "ATAQUES_LIGA",
            "liga_estrelas": "ESTRELAS_LIGA",
            "liga_destruicao_total": "DESTRUIÇÃO_LIGA",
            "capital_ataques": "ATAQUES_CAPITAL",
            "capital_ouro": "OURO_CAPITAL",
        }
    )
    df_dados["DATA_COLETA"] = data_coleta

    int_cols_dados = [
        "NÍVEL",
        "TROFÉUS",
        "DOAÇÕES",
        "DOAÇÕES_RECEBIDAS",
        "ATAQUES_GUERRA",
        "ESTRELAS_GUERRA",
        "DESTRUIÇÃO_GUERRA",
        "ATAQUES_LIGA",
        "ESTRELAS_LIGA",
        "DESTRUIÇÃO_LIGA",
        "ATAQUES_CAPITAL",
        "OURO_CAPITAL",
    ]
    for col in int_cols_dados:
        df_dados[col] = df_dados[col].fillna(0).astype("int64")
    df_dados["TAXA_DOAÇÃO"] = df_dados["TAXA_DOAÇÃO"].fillna(0.0).astype("float64")
    for col in ("NOME", "TAG", "CARGO", "DATA_COLETA"):
        df_dados[col] = df_dados[col].fillna("").astype(str)

    df_dados = df_dados[DADOS_COLUMNS]

    # --- SNAPSHOTS_ENRIQUECIDOS (19 colunas exatas) ---
    df_enr = df_enr_base.copy()
    if not df_guerra.empty:
        df_enr = pd.merge(
            df_enr,
            df_guerra[["TAG", "escalado_guerra", "guerra_limite_ataques"]],
            on="TAG",
            how="left",
        )
    else:
        df_enr["escalado_guerra"] = 0
        df_enr["guerra_limite_ataques"] = 0

    if not df_liga.empty:
        df_enr = pd.merge(
            df_enr,
            df_liga[["TAG", "liga_dias_escalado"]],
            on="TAG",
            how="left",
        )
    else:
        df_enr["liga_dias_escalado"] = 0

    if not df_capital.empty:
        df_enr = pd.merge(
            df_enr,
            df_capital[["TAG", "capital_limite_ataques"]],
            on="TAG",
            how="left",
        )
    else:
        df_enr["capital_limite_ataques"] = 0

    df_enr = df_enr.rename(
        columns={
            "escalado_guerra": "ESCALADO_GUERRA",
            "guerra_limite_ataques": "GUERRA_LIMITE_ATAQUES",
            "liga_dias_escalado": "LIGA_DIAS_ESCALADO",
            "capital_limite_ataques": "CAPITAL_LIMITE_ATAQUES",
        }
    )

    for col in (
        "CV",
        "RANK_CLA",
        "ESCALADO_GUERRA",
        "GUERRA_LIMITE_ATAQUES",
        "LIGA_DIAS_ESCALADO",
        "CAPITAL_LIMITE_ATAQUES",
    ):
        df_enr[col] = df_enr[col].fillna(0).astype("int64")

    for col in ("ESTRELAS_GUERRA_TOTAL", "CONTRIBUICAO_CAPITAL_TOTAL", "PONTOS_JOGOS_CLA"):
        df_enr[col] = pd.array(df_enr[col].tolist(), dtype="Int64")

    for col in (
        "DATA_COLETA",
        "DATA_TRATADA",
        "TAG",
        "LIGA_TROFEUS",
        "GUERRA_ESTADO",
        "GUERRA_END_TIME",
        "LIGA_TEMPORADA",
        "CAPITAL_START_TIME",
        "CAPITAL_ESTADO",
        "ESCUDO_GUERRA",
    ):
        df_enr[col] = df_enr[col].fillna("").astype(str)

    df_enr = df_enr[SNAPSHOTS_ENRIQUECIDOS_COLUMNS]

    # --- CLA_META_RAW (1 linha diária, 10 colunas exatas) ---
    war_league_obj = dados_cla.get("warLeague") or {}
    war_league_name = str(war_league_obj.get("name") or "") if isinstance(war_league_obj, Mapping) else ""
    qtd_membros = to_int(dados_cla.get("members"), default=len(member_list))

    df_cla_meta = pd.DataFrame(
        [
            {
                "DATA_COLETA": data_coleta,
                "DATA_TRATADA": data_tratada,
                "CLAN_TAG": tag_cla_norm,
                "CLAN_NOME": str(dados_cla.get("name") or ""),
                "CLAN_LEVEL": to_int(dados_cla.get("clanLevel")),
                "CLAN_POINTS": to_int(dados_cla.get("clanPoints")),
                "CLAN_CAPITAL_POINTS": to_int(dados_cla.get("clanCapitalPoints")),
                "WAR_WIN_STREAK": to_int(dados_cla.get("warWinStreak")),
                "WAR_LEAGUE": war_league_name,
                "QTD_MEMBROS": qtd_membros,
            }
        ]
    )
    for col in ("CLAN_LEVEL", "CLAN_POINTS", "CLAN_CAPITAL_POINTS", "WAR_WIN_STREAK", "QTD_MEMBROS"):
        df_cla_meta[col] = df_cla_meta[col].astype("int64")
    for col in ("DATA_COLETA", "DATA_TRATADA", "CLAN_TAG", "CLAN_NOME", "WAR_LEAGUE"):
        df_cla_meta[col] = df_cla_meta[col].astype(str)

    df_cla_meta = df_cla_meta[CLA_META_RAW_COLUMNS]

    return PipelineDatasets(
        dados=df_dados,
        snapshots_enriquecidos=df_enr,
        cla_meta=df_cla_meta,
        data_coleta=data_coleta,
        data_tratada=data_tratada,
    )


def dataframe_to_rows(
    df: pd.DataFrame,
    column_types: Mapping[str, str],
) -> list[list[Any]]:
    """Serializa um DataFrame para tipos nativos Python conforme o esquema declarado."""
    colunas = df.columns.tolist()
    linhas: list[list[Any]] = []
    for row in df.itertuples(index=False, name=None):
        linha_convertida: list[Any] = []
        for col_name, value in zip(colunas, row):
            tipo = column_types[col_name]
            is_missing = pd.isna(value)
            if tipo == "int":
                linha_convertida.append(0 if is_missing else int(value))
            elif tipo == "nullable_int":
                linha_convertida.append("" if is_missing else int(value))
            elif tipo == "float":
                linha_convertida.append(0.0 if is_missing else float(value))
            elif tipo == "nullable_float":
                linha_convertida.append("" if is_missing else float(value))
            elif tipo == "str":
                linha_convertida.append("" if is_missing else str(value))
            else:
                raise ValueError(f"Tipo de coluna não suportado: {tipo}")
        linhas.append(linha_convertida)
    return linhas
