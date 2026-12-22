-- Migration 001: Arquitetura Medallion (bronze, silver, gold) para PostgreSQL / Neon.
-- Observações de compatibilidade com src/config.py, src/transformer.py e src/analytics.py:
--   * data_coleta, guerra_end_time e capital_start_time são preservados como TEXT para evitar
--     deslocamento de fuso horário (UTC vs America/Sao_Paulo/TIMEZONE) e manter paridade exata
--     de EVENTO_ID (ex.: 'GUERRA_20261222T180000.000Z') com o Google Sheets e dashboard.json.
--   * Campos nullable_int em bronze.raw_member_snapshot (estrelas_guerra_total,
--     contribuicao_capital_total, pontos_jogos_cla) aceitam NULL real (nunca 0 quando ausentes).
--   * Todas as tabelas multi-clã incluem clan_tag TEXT NOT NULL na chave primária.

CREATE SCHEMA IF NOT EXISTS bronze;
CREATE SCHEMA IF NOT EXISTS silver;
CREATE SCHEMA IF NOT EXISTS gold;

CREATE TABLE IF NOT EXISTS public.schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ============================================================================
-- SCHEMA BRONZE (dados brutos imutáveis e auditoria de execuções ETL)
-- ============================================================================

CREATE TABLE IF NOT EXISTS bronze.raw_member_daily (
    clan_tag TEXT NOT NULL,
    data_tratada DATE NOT NULL,
    tag TEXT NOT NULL,
    nome TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL DEFAULT '',
    nivel INTEGER NOT NULL DEFAULT 0,
    trofeus INTEGER NOT NULL DEFAULT 0,
    doacoes INTEGER NOT NULL DEFAULT 0,
    doacoes_recebidas INTEGER NOT NULL DEFAULT 0,
    taxa_doacao DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    ataques_guerra INTEGER NOT NULL DEFAULT 0,
    estrelas_guerra INTEGER NOT NULL DEFAULT 0,
    destruicao_guerra INTEGER NOT NULL DEFAULT 0,
    ataques_liga INTEGER NOT NULL DEFAULT 0,
    estrelas_liga INTEGER NOT NULL DEFAULT 0,
    destruicao_liga INTEGER NOT NULL DEFAULT 0,
    ataques_capital INTEGER NOT NULL DEFAULT 0,
    ouro_capital INTEGER NOT NULL DEFAULT 0,
    data_coleta TEXT NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, data_tratada, tag)
);

CREATE TABLE IF NOT EXISTS bronze.raw_member_snapshot (
    clan_tag TEXT NOT NULL,
    data_tratada DATE NOT NULL,
    tag TEXT NOT NULL,
    data_coleta TEXT NOT NULL,
    cv INTEGER NOT NULL DEFAULT 0,
    liga_trofeus TEXT NOT NULL DEFAULT '',
    rank_cla INTEGER NOT NULL DEFAULT 0,
    guerra_estado TEXT NOT NULL DEFAULT '',
    guerra_end_time TEXT NOT NULL DEFAULT '',
    escalado_guerra INTEGER NOT NULL DEFAULT 0,
    guerra_limite_ataques INTEGER NOT NULL DEFAULT 0,
    liga_temporada TEXT NOT NULL DEFAULT '',
    liga_dias_escalado INTEGER NOT NULL DEFAULT 0,
    capital_start_time TEXT NOT NULL DEFAULT '',
    capital_estado TEXT NOT NULL DEFAULT '',
    capital_limite_ataques INTEGER NOT NULL DEFAULT 0,
    escudo_guerra TEXT NOT NULL DEFAULT '',
    estrelas_guerra_total INTEGER,
    contribuicao_capital_total INTEGER,
    pontos_jogos_cla INTEGER,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, data_tratada, tag)
);

CREATE TABLE IF NOT EXISTS bronze.raw_clan_meta (
    clan_tag TEXT NOT NULL,
    data_tratada DATE NOT NULL,
    data_coleta TEXT NOT NULL,
    clan_nome TEXT NOT NULL DEFAULT '',
    clan_level INTEGER NOT NULL DEFAULT 0,
    clan_points INTEGER NOT NULL DEFAULT 0,
    clan_capital_points INTEGER NOT NULL DEFAULT 0,
    war_win_streak INTEGER NOT NULL DEFAULT 0,
    war_league TEXT NOT NULL DEFAULT '',
    qtd_membros INTEGER NOT NULL DEFAULT 0,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, data_tratada)
);

CREATE TABLE IF NOT EXISTS bronze.etl_runs (
    run_id BIGSERIAL PRIMARY KEY,
    clan_tag TEXT NOT NULL,
    data_tratada DATE,
    mode TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('RUNNING', 'SUCCESS', 'FAILED')),
    rows_bronze INTEGER NOT NULL DEFAULT 0,
    rows_gold INTEGER NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at TIMESTAMPTZ,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_etl_runs_clan_started
    ON bronze.etl_runs (clan_tag, started_at DESC);

-- ============================================================================
-- SCHEMA SILVER (visão canônica unificada)
-- ============================================================================

CREATE OR REPLACE VIEW silver.member_daily_unified AS
SELECT
    d.clan_tag,
    d.data_tratada,
    d.tag,
    d.data_coleta,
    d.nome,
    d.cargo,
    d.nivel,
    d.trofeus,
    d.doacoes,
    d.doacoes_recebidas,
    d.taxa_doacao,
    d.ataques_guerra,
    d.estrelas_guerra,
    d.destruicao_guerra,
    d.ataques_liga,
    d.estrelas_liga,
    d.destruicao_liga,
    d.ataques_capital,
    d.ouro_capital,
    (s.tag IS NOT NULL) AS has_snapshot,
    CASE
        WHEN COALESCE(s.guerra_estado, '') IN ('preparation', 'notInWar') THEN FALSE
        WHEN COALESCE(s.guerra_estado, '') IN ('inWar', 'warEnded')
             AND COALESCE(s.guerra_end_time, '') <> '' THEN TRUE
        ELSE (d.ataques_guerra > 0)
    END AS guerra_avaliavel,
    s.data_coleta AS snapshot_data_coleta,
    s.cv,
    COALESCE(s.liga_trofeus, '') AS liga_trofeus,
    s.rank_cla,
    COALESCE(s.guerra_estado, '') AS guerra_estado,
    COALESCE(s.guerra_end_time, '') AS guerra_end_time,
    COALESCE(s.escalado_guerra, 0) AS escalado_guerra,
    COALESCE(s.guerra_limite_ataques, 0) AS guerra_limite_ataques,
    COALESCE(s.liga_temporada, '') AS liga_temporada,
    COALESCE(s.liga_dias_escalado, 0) AS liga_dias_escalado,
    COALESCE(s.capital_start_time, '') AS capital_start_time,
    COALESCE(s.capital_estado, '') AS capital_estado,
    COALESCE(s.capital_limite_ataques, 0) AS capital_limite_ataques,
    COALESCE(s.escudo_guerra, '') AS escudo_guerra,
    s.estrelas_guerra_total,
    s.contribuicao_capital_total,
    s.pontos_jogos_cla
FROM bronze.raw_member_daily AS d
LEFT JOIN bronze.raw_member_snapshot AS s
    ON s.clan_tag = d.clan_tag
   AND s.data_tratada = d.data_tratada
   AND s.tag = d.tag;

-- ============================================================================
-- SCHEMA GOLD (modelo analítico materializado por clã)
-- ============================================================================

CREATE TABLE IF NOT EXISTS gold.dim_membros (
    clan_tag TEXT NOT NULL,
    tag TEXT NOT NULL,
    nome_atual TEXT NOT NULL DEFAULT '',
    cargo_atual TEXT NOT NULL DEFAULT '',
    nivel_atual INTEGER NOT NULL DEFAULT 0,
    trofeus_atuais INTEGER NOT NULL DEFAULT 0,
    cv_atual INTEGER,
    liga_trofeus_atual TEXT NOT NULL DEFAULT '',
    escudo_guerra TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    data_entrada DATE NOT NULL,
    data_ultima_presenca DATE NOT NULL,
    dias_no_cla_total INTEGER NOT NULL DEFAULT 0,
    dias_consecutivos_atuais INTEGER NOT NULL DEFAULT 0,
    qtd_retornos INTEGER NOT NULL DEFAULT 0,
    semanas_seguidas_sem_contribuir INTEGER NOT NULL DEFAULT 0,
    health_score_atual DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    temporada_doacao_atual TEXT NOT NULL DEFAULT '',
    doacoes_temporada_atual INTEGER NOT NULL DEFAULT 0,
    recebidas_temporada_atual INTEGER NOT NULL DEFAULT 0,
    taxa_doacao_temporada_atual DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, tag),
    CONSTRAINT chk_dim_membros_status
        CHECK (status IN ('ATIVO', 'INATIVO')),
    CONSTRAINT chk_dim_membros_health_score
        CHECK (health_score_atual BETWEEN 0 AND 100)
);

CREATE TABLE IF NOT EXISTS gold.fato_semanal (
    clan_tag TEXT NOT NULL,
    semana_iso TEXT NOT NULL,
    inicio_semana DATE NOT NULL,
    fim_semana DATE NOT NULL,
    tag TEXT NOT NULL,
    nome TEXT NOT NULL DEFAULT '',
    cargo TEXT NOT NULL DEFAULT '',
    dias_presentes_semana INTEGER NOT NULL DEFAULT 0,
    doacoes_semana INTEGER NOT NULL DEFAULT 0,
    doacoes_recebidas_semana INTEGER NOT NULL DEFAULT 0,
    guerras_escalado INTEGER NOT NULL DEFAULT 0,
    ataques_guerra INTEGER NOT NULL DEFAULT 0,
    guerra_ataques_possiveis INTEGER NOT NULL DEFAULT 0,
    estrelas_guerra INTEGER NOT NULL DEFAULT 0,
    destruicao_guerra INTEGER NOT NULL DEFAULT 0,
    aproveitamento_guerra_pct DOUBLE PRECISION,
    ataques_liga INTEGER NOT NULL DEFAULT 0,
    liga_ataques_possiveis INTEGER NOT NULL DEFAULT 0,
    estrelas_liga INTEGER NOT NULL DEFAULT 0,
    destruicao_liga INTEGER NOT NULL DEFAULT 0,
    aproveitamento_liga_pct DOUBLE PRECISION,
    ataques_capital INTEGER NOT NULL DEFAULT 0,
    capital_ataques_possiveis INTEGER NOT NULL DEFAULT 0,
    ouro_capital INTEGER NOT NULL DEFAULT 0,
    aproveitamento_capital_pct DOUBLE PRECISION,
    ativo_guerra INTEGER NOT NULL DEFAULT 0,
    ativo_liga INTEGER NOT NULL DEFAULT 0,
    ativo_capital INTEGER NOT NULL DEFAULT 0,
    ativo_doacao INTEGER NOT NULL DEFAULT 0,
    ativo_geral INTEGER NOT NULL DEFAULT 0,
    health_score_semanal DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, semana_iso, tag),
    CONSTRAINT fk_fato_semanal_membro
        FOREIGN KEY (clan_tag, tag) REFERENCES gold.dim_membros (clan_tag, tag),
    CONSTRAINT chk_fato_semanal_health_score
        CHECK (health_score_semanal BETWEEN 0 AND 100)
);

CREATE TABLE IF NOT EXISTS gold.fato_eventos (
    clan_tag TEXT NOT NULL,
    tipo_evento TEXT NOT NULL,
    evento_id TEXT NOT NULL,
    data_inicio DATE NOT NULL,
    data_fim DATE NOT NULL,
    semana_iso TEXT NOT NULL,
    tag TEXT NOT NULL,
    nome TEXT NOT NULL DEFAULT '',
    escalado INTEGER NOT NULL DEFAULT 0,
    ataques INTEGER NOT NULL DEFAULT 0,
    limite_ataques INTEGER NOT NULL DEFAULT 0,
    aproveitamento_pct DOUBLE PRECISION,
    estrelas INTEGER NOT NULL DEFAULT 0,
    destruicao INTEGER NOT NULL DEFAULT 0,
    ouro_capital INTEGER NOT NULL DEFAULT 0,
    doacoes INTEGER NOT NULL DEFAULT 0,
    doacoes_recebidas INTEGER NOT NULL DEFAULT 0,
    pontos_jogos_cla INTEGER NOT NULL DEFAULT 0,
    origem_id TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, tipo_evento, evento_id, tag),
    CONSTRAINT fk_fato_eventos_membro
        FOREIGN KEY (clan_tag, tag) REFERENCES gold.dim_membros (clan_tag, tag),
    CONSTRAINT chk_fato_eventos_tipo
        CHECK (tipo_evento IN ('GUERRA', 'LIGA', 'CAPITAL', 'DOACAO_TEMPORADA', 'JOGOS_CLA')),
    CONSTRAINT chk_fato_eventos_origem
        CHECK (origem_id IN ('OFICIAL', 'BACKFILL'))
);

CREATE TABLE IF NOT EXISTS gold.resumo_cla (
    clan_tag TEXT NOT NULL,
    data_tratada DATE NOT NULL,
    semana_iso TEXT NOT NULL,
    inicio_semana DATE NOT NULL,
    headcount INTEGER NOT NULL DEFAULT 0,
    entradas INTEGER NOT NULL DEFAULT 0,
    saidas INTEGER NOT NULL DEFAULT 0,
    turnover_pct DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    membros_ativos_semana INTEGER NOT NULL DEFAULT 0,
    pct_ativos_semana DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    health_score_medio_semana DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    temporada_doacao TEXT NOT NULL DEFAULT '',
    doacoes_dia_delta INTEGER NOT NULL DEFAULT 0,
    doacoes_temporada_acum INTEGER NOT NULL DEFAULT 0,
    guerra_ativa INTEGER NOT NULL DEFAULT 0,
    liga_ativa INTEGER NOT NULL DEFAULT 0,
    clan_level INTEGER,
    clan_points INTEGER,
    clan_capital_points INTEGER,
    war_win_streak INTEGER,
    war_league TEXT NOT NULL DEFAULT '',
    trofeus_medios DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (clan_tag, data_tratada)
);

-- ============================================================================
-- ÍNDICES ESTRATÉGICOS
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_fato_semanal_tag_inicio
    ON gold.fato_semanal (clan_tag, tag, inicio_semana DESC);

CREATE INDEX IF NOT EXISTS idx_fato_semanal_inicio
    ON gold.fato_semanal (clan_tag, inicio_semana);

CREATE INDEX IF NOT EXISTS idx_fato_eventos_tag_inicio
    ON gold.fato_eventos (clan_tag, tag, data_inicio DESC);

CREATE INDEX IF NOT EXISTS idx_dim_membros_ativos_health
    ON gold.dim_membros (clan_tag, health_score_atual DESC)
    WHERE status = 'ATIVO';
