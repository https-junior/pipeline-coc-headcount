-- Meta de doações semanal dinâmica e limiar ativo de doação por semana.
ALTER TABLE gold.fato_semanal
    ADD COLUMN IF NOT EXISTS meta_doacoes_semana INTEGER NOT NULL DEFAULT 100,
    ADD COLUMN IF NOT EXISTS limiar_ativo_doacao_semana INTEGER NOT NULL DEFAULT 20;
