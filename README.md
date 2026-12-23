<div align="center">

<img src="docs/assets/readme-banner.png" alt="Pipeline CoC HeadCount — Clash of Clans Analytics" width="100%" />

<br />

<img src="docs/data/clan-badge.png" alt="Brasão oficial do clã" width="64" />

# Pipeline CoC HeadCount

**Pipeline diário de engenharia de dados, deduplicação analítica, cálculo de Clan Health Score (0–100) e dashboard web público para acompanhamento de clãs no Clash of Clans.**

[![Dashboard ao Vivo](https://img.shields.io/badge/Dashboard-Ao%20Vivo-E5B54F?style=for-the-badge&logo=githubpages&logoColor=0B0F17)](https://https-junior.github.io/pipeline-coc-headcount/)
[![Testes Unitários](https://github.com/https-junior/pipeline-coc-headcount/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/https-junior/pipeline-coc-headcount/actions/workflows/tests.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![PostgreSQL Neon](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![React 19 + Vite](https://img.shields.io/badge/React%2019-Vite%20+%20TS-61DAFB?style=flat-square&logo=react&logoColor=0B0F17)
![GitHub Pages](https://img.shields.io/badge/Deploy-GitHub%20Pages-222222?style=flat-square&logo=github&logoColor=white)

</div>

> **Versão legada (Google Sheets):** A versão anterior do pipeline baseada em Google Sheets está preservada na tag `v1-sheets` (e na branch `legacy/sheets`).

---

## Guia Rápido de Fork / Reuso (Outro Clã)

Este repositório é *plug-and-play* para qualquer clã do Clash of Clans utilizando **PostgreSQL Serverless (Neon)**. Não é necessário criar schemas ou tabelas manualmente: **as migrations em `sql/migrations/` criam automaticamente toda a estrutura Medallion (`bronze`, `silver`, `gold`), chaves, FKs e índices** na primeira execução.

1. **Faça um fork** deste repositório no GitHub.
2. **Crie um projeto gratuito no [Neon](https://neon.tech)** e copie a string de conexão *pooled* (`DATABASE_URL`, normalmente com `?sslmode=require`).
3. **Configure os 3 Secrets obrigatórios** em `Settings → Secrets and variables → Actions → Secrets`:
   - `DATABASE_URL`: string de conexão PostgreSQL do Neon (use a URL do pooler; o pipeline força `prepare_threshold=None` para compatibilidade com PgBouncer).
   - `SUPERCELL_EMAIL`: e-mail da conta no portal de desenvolvedores da Supercell.
   - `SUPERCELL_PASSWORD`: senha da conta no portal de desenvolvedores da Supercell.
4. **Configure a Variable obrigatória (e 1 opcional)** em `Settings → Secrets and variables → Actions → Variables` (ou no `.env` / ambiente local):
   - `CLAN_TAG` *(obrigatória)*: tag do clã (ex.: `#ABC12345`).
   - `TIMEZONE` *(opcional, padrão `America/Sao_Paulo`)*: fuso horário IANA usado em `data_coleta`, `data_tratada`, normalização de timestamps da API e `generated_at` (ex.: `UTC`, `Europe/Lisbon`, `America/New_York`).
   > Sem `DATABASE_URL` ou `CLAN_TAG`, `load_config()` interrompe a execução com erro explícito (não há fallbacks hardcoded). A `DATABASE_URL` nunca é exibida em `repr(PipelineConfig)`, logs ou `bronze.etl_runs.error_message`.
5. **Habilite permissão de escrita para workflows** em `Settings → Actions → General → Workflow permissions` selecionando **`Read and write permissions`**, permitindo que o pipeline commite automaticamente `docs/data/dashboard.json` e `docs/data/clan-badge.png`.
6. **Ative o GitHub Pages** em `Settings → Pages → Build and deployment → Source: GitHub Actions`.
7. **Dispare a primeira execução** em `Actions → Pipeline Diario CoC → Run workflow` (com `only_model` desmarcado). Na primeira execução, as migrations são aplicadas automaticamente, o banco é inicializado e o brasão oficial do clã é baixado.

Após o setup inicial, o workflow `.github/workflows/automacao.yml` roda automaticamente **todos os dias às `14:17 BRT` (`17:17 UTC`)**.

---

## Arquitetura

```mermaid
flowchart LR
    API["API Clash of Clans"] --> AUTH["coc_auth.py / coc_client.py"]
    AUTH --> TR["transformer.py"]
    AUTH --> BADGE["docs/data/clan-badge.png"]
    TR --> BRONZE["PostgreSQL Neon (bronze): raw_member_daily, raw_member_snapshot, raw_clan_meta, etl_runs"]
    BRONZE --> SILVER["PostgreSQL Neon (silver): VIEW member_daily_unified"]
    BRONZE --> AN["analytics.py (Backfill, Deduplicação, Health Score)"]
    AN --> GOLD["PostgreSQL Neon (gold): dim_membros, fato_semanal, fato_eventos, resumo_cla"]
    AN --> EXP["dashboard_export.py"]
    EXP --> JSON["docs/data/dashboard.json"]
    BADGE --> WEB["dashboard/ (Vite + React + TS)"]
    JSON --> WEB
    WEB --> PAGES["GitHub Pages (Dashboard Público)"]
```

### Módulos em `src/`

| Módulo | Responsabilidade |
| --- | --- |
| `src/config.py` | Constantes, esquemas canônicos (`*_COLUMNS` / `*_COLUMN_TYPES`), `HealthScoreConfig`, `PipelineConfig` (com `database_url` obrigatório e redação em `repr`) e `load_config()`. |
| `src/http_client.py` | Criação de `requests.Session` com retry/backoff exponencial e timeout padrão. |
| `src/coc_auth.py` | Geração e revogação garantida de chave temporária no portal da Supercell. |
| `src/coc_client.py` | Cliente HTTP da API oficial do Clash of Clans (clã, guerra atual, liga/CWL, raids da capital e perfis individuais) + download resiliente do brasão oficial em sessão HTTP limpa (sem token `Bearer`) para `docs/data/clan-badge.png`. |
| `src/transformer.py` | Transformações puras da coleta diária e serialização tipada (`dataframe_to_rows`, incluindo `nullable_int` e `nullable_float`). |
| `src/analytics.py` | Normalização via `LEFT JOIN` por `(data_tratada, tag)`, backfill histórico desde `2026-08-28`, deduplicação de eventos e cálculo do Clan Health Score. |
| `src/dashboard_export.py` | Exportação compacta e estrita (`allow_nan=False`) de `docs/data/dashboard.json` (incluindo `clan_badge_path` em `clan_summary`), sem qualquer dado sensível. |
| `src/postgres_loader.py` | Conexão `psycopg` v3 (`prepare_threshold=None`), migrations automáticas (`public.schema_migrations`), carga idempotente na camada `bronze` (`ON CONFLICT DO NOTHING`), leitura tipada, materialização atômica da camada `gold` e auditoria em `bronze.etl_runs`. |
| `src/pipeline.py` | Orquestração de `run_pipeline()` e `run_modeling()` sobre PostgreSQL, download do brasão antes do export, fechamento seguro da conexão, sanitização de `DATABASE_URL` em erros e revogação obrigatória da chave temporária da Supercell no bloco `finally`. |

---

## Persistência — Arquitetura Medallion no PostgreSQL (Neon)

O schema é versionado em `sql/migrations/001_initial_schema.sql` e aplicado automaticamente de forma transacional e idempotente via `public.schema_migrations`. Todas as tabelas de dados são **multi-clã** (incluem `clan_tag` na chave primária) e o cliente utiliza `prepare_threshold=None` para total compatibilidade com o pooler do Neon (PgBouncer).

### Camada `bronze` (dados brutos imutáveis e idempotência)

Todas as inserções usam **`ON CONFLICT (...) DO NOTHING`**, garantindo reexecução diária segura sem duplicar linhas nem sobrescrever histórico. Timestamps da API (`data_coleta`, `guerra_end_time`, `capital_start_time`) são preservados como `TEXT` para evitar deslocamento de fuso horário, e colunas opcionais aceitam `NULL` real.

| Tabela | Chave Primária | Descrição |
| --- | --- | --- |
| `bronze.raw_member_daily` | `(clan_tag, data_tratada, tag)` | Histórico diário de membros e contadores brutos (17 colunas de domínio + `clan_tag`, `data_tratada`, `ingested_at`). |
| `bronze.raw_member_snapshot` | `(clan_tag, data_tratada, tag)` | Snapshots diários enriquecidos (CV, liga de troféus, escudo, estado/ID de guerra, CWL, Capital e campos `nullable_int`: `estrelas_guerra_total`, `contribuicao_capital_total`, `pontos_jogos_cla`). |
| `bronze.raw_clan_meta` | `(clan_tag, data_tratada)` | Metadados diários do clã (nome, nível, pontos do clã, capital, sequência de vitórias, liga de guerra e total de membros). |
| `bronze.etl_runs` | `run_id` (`BIGSERIAL`) | Auditoria de execuções (`clan_tag`, `data_tratada`, `mode`: `full` / `only_model` / `skip_model`, `status`: `RUNNING` / `SUCCESS` / `FAILED`, `rows_bronze`, `rows_gold`, timestamps e `error_message` sanitizado). |

### Camada `silver` (visão canônica unificada)

| Objeto | Tipo | Descrição |
| --- | --- | --- |
| `silver.member_daily_unified` | `VIEW` | `LEFT JOIN` entre `bronze.raw_member_daily` e `bronze.raw_member_snapshot` por `(clan_tag, data_tratada, tag)`, expondo `has_snapshot` e `guerra_avaliavel`. |

### Camada `gold` (modelo analítico materializado por clã)

A cada execução de modelagem (`write_db=True`), as 4 tabelas do `clan_tag` são substituídas **atomicamente em uma única transação** (`DELETE` filhos → pai, `INSERT` pai → filhos), respeitando chaves estrangeiras e `CHECK` constraints:

| Tabela | Chave Primária / FKs | Descrição |
| --- | --- | --- |
| `gold.dim_membros` | PK `(clan_tag, tag)` | Estado atual consolidado de cada membro (evita duplicação por promoção ou troca de nome), vínculo `ATIVO`/`INATIVO`, permanência real, retornos, sequência sem contribuir, Health Score (`0–100`) e temporada de doações atual. |
| `gold.fato_semanal` | PK `(clan_tag, semana_iso, tag)` · FK → `gold.dim_membros (clan_tag, tag)` | Matriz semanal ordenada cronologicamente via `inicio_semana` (`DATE`) com métricas deduplicadas, indicadores de participação e `health_score_semanal` (`0–100`). |
| `gold.fato_eventos` | PK `(clan_tag, tipo_evento, evento_id, tag)` · FK → `gold.dim_membros (clan_tag, tag)` | Consolidado deduplicado de `GUERRA`, `LIGA`, `CAPITAL`, `DOACAO_TEMPORADA` e `JOGOS_CLA` (`origem_id` ∈ `OFICIAL`, `BACKFILL`). |
| `gold.resumo_cla` | PK `(clan_tag, data_tratada)` | Série temporal diária com `headcount`, entradas, saídas, `turnover_pct`, % de ativos na semana, Health Score médio, doações da temporada e join com `bronze.raw_clan_meta`. |

---

## Regras de Deduplicação e Backfill Retroativo

A união entre `bronze.raw_member_daily` e `bronze.raw_member_snapshot` (exposta na view `silver.member_daily_unified`) é feita via **`LEFT JOIN` por `(clan_tag, data_tratada, tag)`**, nunca pelo timestamp exato de `data_coleta`.

- **Guerra Regular (`tipo_evento = 'GUERRA'`):**
  - **Regra crítica (`preparation`):** quando `guerra_estado == 'preparation'` ou `'notInWar'`, o dia **não é avaliável** — `escalado_guerra` e `guerra_limite_ataques` são ignorados e não geram evento nem penalizam aproveitamento ou Health Score.
  - Quando `guerra_estado` é `inWar` ou `warEnded` com `guerra_end_time`, usa-se o ID oficial `GUERRA_<guerra_end_time>` (`origem_id = 'OFICIAL'`), unificando o bloco anterior de backfill caso haja continuação monotônica (intervalo `<= 2` dias sem quedas em ataques/estrelas/destruição).
  - No histórico sem snapshot (`origem_id = 'BACKFILL'`), dias consecutivos com `ataques_guerra > 0` e progressão monotônica são agrupados em `GUERRA_<data_inicio>`. A semana de referência (`semana_iso`) usa a data no fuso configurado em `TIMEZONE` (padrão `America/Sao_Paulo`) de `guerra_end_time` (oficial) ou o último dia com alteração real (backfill), descartando repetições de `warEnded`.
- **Liga de Guerras / CWL (`tipo_evento = 'LIGA'`):**
  - Usa `LIGA_<liga_temporada>` (`OFICIAL`) quando disponível, unificando blocos contíguos da mesma temporada. No backfill (`BACKFILL`), agrupa dias com `ataques_liga > 0` (tolerando gaps `<= 3` dias) sem queda de ataques nos mesmos jogadores.
  - Em `gold.fato_eventos`, usa-se o máximo por `(evento_id, tag)` (nunca soma os 8–12 dias repetidos).
  - Em `gold.fato_semanal`, calculam-se **deltas diários contra o máximo acumulado anterior** da temporada por `tag` — dias repetidos geram delta `0` e a soma das semanas reconcilia exatamente com `gold.fato_eventos`.
- **Capital do Clã (`tipo_evento = 'CAPITAL'`):**
  - Usa `CAPITAL_<YYYY-MM-DD>` a partir de `capital_start_time` no fuso configurado em `TIMEZONE` (padrão `America/Sao_Paulo`, `OFICIAL`).
  - No backfill (`BACKFILL`), mapeia cada dia para a sexta-feira da raid correspondente (sábado `-1d`, domingo `-2d`, seg–qui sexta anterior; sexta verifica reset coletivo `>= 50%` ou dia zerado para distinguir coleta pré-reset da madrugada). A transição backfill → `capital_start_time` unifica automaticamente no mesmo `evento_id`.
  - Membros presentes na janela `[sexta, segunda]` da raid ou que atacaram na raid são elegíveis ao pilar Capital na `semana_iso` da sexta-feira.
- **Temporadas de Doações (`tipo_evento = 'DOACAO_TEMPORADA'`):**
  - Resets coletivos são detectados quando `>= 50%` dos membros presentes nos dois dias com doações positivas sofrem queda.
  - Deltas diários tratam retornos (ausente no dia anterior) e saídas/retornos no mesmo dia (`don_cur < don_prev` usa `don_cur`).
- **Jogos do Clã (`tipo_evento = 'JOGOS_CLA'`):**
  - A partir de `bronze.raw_member_snapshot.pontos_jogos_cla`, apenas deltas positivos a partir da 2ª observação não nula por `tag` são contabilizados (agrupados por `JOGOS_<YYYY-MM>`).

---

## Fórmula do Clan Health Score (0–100)

Todos os pesos, metas e limiares são configuráveis via `HealthScoreConfig` (e variáveis de ambiente opcionais em `load_config()`).

| Pilar | Peso padrão | Variável opcional | Aplicabilidade | Sub-score (0–100) |
| --- | :---: | --- | --- | --- |
| Doações | `20` | `PESO_DOACOES` | Sempre | $\min\left(100,\; \frac{\text{doações}}{\text{meta da semana}} \times 100\right)$ |
| Guerra Regular | `25` | `PESO_GUERRA` | `guerra_ataques_possiveis > 0` | $0{,}70 \cdot \min\left(100,\; \frac{\text{ataques}}{\text{possíveis}} \times 100\right) + 0{,}30 \cdot \min\left(100,\; \frac{\text{estrelas}}{\text{possíveis} \times 3} \times 100\right)$ |
| Liga (CWL) | `25` | `PESO_LIGA` | `liga_ataques_possiveis > 0` | $0{,}70 \cdot \min\left(100,\; \frac{\text{ataques}}{\text{possíveis}} \times 100\right) + 0{,}30 \cdot \min\left(100,\; \frac{\text{estrelas}}{\text{possíveis} \times 3} \times 100\right)$ |
| Capital | `20` | `PESO_CAPITAL` | `capital_ataques_possiveis > 0` | $0{,}80 \cdot \min\left(100,\; \frac{\text{ataques}}{\text{possíveis}} \times 100\right) + 0{,}20 \cdot \min\left(100,\; \frac{\text{ouro}}{\text{meta de ouro}} \times 100\right)$ |
| Consistência | `10` | `PESO_CONSISTENCIA` | Sempre | `%` de semanas ativas nas últimas até 4 semanas presentes |

**Metas e limiares padrão:**
- `META_DOACOES_FATOR = 1.5`, `META_DOACOES_MIN = 100`, `META_DOACOES_MAX = 250`: meta dinâmica de doações por `semana_iso` (ver abaixo).
- `LIMIAR_ATIVO_DOACAO_PCT = 0.20`: limiar ativo = 20% da meta da semana (20–50/sem nos defaults); define `ativo_doacao = 1` (quando `doações ≥ limiar`), que compõe `ativo_geral`.
- `META_ATAQUES_CAPITAL = 6`.
- `META_OURO_CAPITAL = 12000`.
- `JANELAS_CONSISTENCIA_SEMANAS = 4`.
- `MIN_DIAS_SEMANA_CONSOLIDADA = 4`.

**Meta de doações dinâmica (por semana ISO):**

$$\text{meta} = \text{round}\left(\text{clamp}\left(\text{fator} \cdot \frac{\text{total recebidas}}{\text{doadores ativos}},\; \text{min},\; \text{max}\right)\right)$$

- `total recebidas`: soma de `doacoes_recebidas_semana` dos membros presentes na semana; `doadores ativos`: membros com `doacoes_semana > 0` (não depende de `ativo_doacao`, evitando circularidade).
- Fallback: se não houver doadores ativos ou `total recebidas <= 0`, a meta é `META_DOACOES_MIN`.
- Semanas parciais também usam a fórmula (com clamp); a proteção do `health_score_atual` e de `semanas_seguidas_sem_contribuir` permanece.
- `limiar_ativo_doacao_semana = round(meta × LIMIAR_ATIVO_DOACAO_PCT)`.

**Redistribuição proporcional:** quando um pilar não é aplicável (ex.: semana sem CWL, jogador não escalado em guerra ou guerra em `preparation`), o peso daquele pilar sai do denominador:

$$\text{Health Score Semanal} = \text{round}\left(\frac{\sum_{p \in \text{aplicáveis}} w_p \cdot s_p}{\sum_{p \in \text{aplicáveis}} w_p},\; 1\right)$$

**`health_score_atual` (`gold.dim_membros`):** média ponderada por recência com pesos `[0.40, 0.30, 0.20, 0.10]` (normalizados) sobre as últimas até 4 semanas consolidadas do membro (ignorando a semana em curso caso ela tenha menos de `MIN_DIAS_SEMANA_CONSOLIDADA` dias coletados, exceto se for a única semana do membro).

---

## Dicionário de KPIs

### `gold.dim_membros`
- `status`: `ATIVO` se presente na última data coletada do clã; senão `INATIVO`.
- `dias_no_cla_total`: total de datas coletadas em que a `tag` apareceu.
- `dias_consecutivos_atuais`: sequência atual de datas coletadas consecutivas até a última coleta (`0` para `INATIVO`).
- `qtd_retornos`: quantidade de vezes que o membro voltou após ausência em pelo menos uma coleta real do clã (dias sem execução do cron não geram falso retorno).
- `semanas_seguidas_sem_contribuir`: semanas consecutivas com `ativo_geral = 0` (com proteção para semana em curso incompleta).
- `health_score_atual`: nota ponderada de recência (0–100).
- `temporada_doacao_atual`, `doacoes_temporada_atual`, `recebidas_temporada_atual`, `taxa_doacao_temporada_atual`: acumulado na temporada de doações vigente.

### `gold.fato_semanal`
- `semana_iso` / `inicio_semana` / `fim_semana`: chave ISO (`YYYY-Www` no banco/JSON, exibida em português como `YYYY-Sww` / `Sww` no dashboard) e datas de segunda a domingo para ordenação cronológica exata.
- `aproveitamento_*_pct`: `min(100, realizados / possíveis * 100)` quando elegível; `NULL` no PostgreSQL (`null` no JSON) quando não aplicável.
- `ativo_guerra`, `ativo_liga`, `ativo_capital`, `ativo_doacao`: indicadores binários semanais (`0`/`1`).
- `ativo_geral`: `1` se qualquer um dos 4 pilares acima for `1`.
- `meta_doacoes_semana`: meta de doações dinâmica da semana (inteiro, `100–250` por padrão).
- `limiar_ativo_doacao_semana`: doações mínimas na semana para `ativo_doacao = 1` (20% da meta).
- `health_score_semanal`: nota da semana (0–100).

### `gold.fato_eventos`
- `tipo_evento`: `GUERRA`, `LIGA`, `CAPITAL`, `DOACAO_TEMPORADA` ou `JOGOS_CLA`.
- `origem_id`: `OFICIAL` (ID vindo da API via `bronze.raw_member_snapshot`) ou `BACKFILL` (reconstruído historicamente de `bronze.raw_member_daily`).

### `gold.resumo_cla`
- `turnover_pct`: `((entradas + saidas) / 2) / ((headcount_ant + headcount_atual) / 2) * 100`.
- `membros_ativos_semana`, `pct_ativos_semana`, `health_score_medio_semana`: agregados semanais de `gold.fato_semanal`.
- `doacoes_dia_delta` e `doacoes_temporada_acum`: fluxo diário e acumulado da temporada de doações.
- `clan_level`, `clan_points`, `clan_capital_points`, `war_win_streak`, `war_league`: metadados de `bronze.raw_clan_meta` quando disponíveis.

---

## Exportação JSON (`docs/data/dashboard.json`) e Brasão (`docs/data/clan-badge.png`)

O arquivo compacto e versionável contém:
- `schema_version` (`"2.0"`) e `generated_at` (ISO-8601 no fuso configurado em `TIMEZONE`, padrão `America/Sao_Paulo` / `UTC-3`)
- `clan_summary` (metadados do clã, `clan_badge_path`, KPIs consolidados, `dedup_totals` e `health_score_config`)
- `members` (`gold.dim_membros`)
- `weekly_matrix` (`gold.fato_semanal`)
- `events` (`gold.fato_eventos`)
- `donation_seasons` (resumo e top 10 doadores por temporada)
- `history_series` (`gold.resumo_cla`)

O brasão oficial do clã é salvo em `docs/data/clan-badge.png` (validando assinatura PNG e preservando o último arquivo válido em caso de falha de rede). Nenhuma credencial, e-mail ou `DATABASE_URL` é gravado nos artefatos públicos.

---

## Uso da CLI

```bash
# Execução completa diária (coleta CoC -> bronze + brasão -> modelagem -> gold + dashboard.json)
python main.py

# Reprocessa apenas camada gold e docs/data/dashboard.json (idempotente, sem chamar a API CoC)
python main.py --only-model

# Execução sem gravar na camada gold (ex.: apenas exportando dashboard.json)
python main.py --only-model --skip-db-write

# Validação local (dry-run) sem gravar na camada gold nem no dashboard.json padrão
python main.py --only-model --dry-run

# Dry-run gerando JSON em caminho alternativo
python main.py --only-model --dry-run --output-json /tmp/dashboard.json

# Coleta apenas camada bronze (pulando modelagem)
python main.py --skip-model

# Execução completa sem sobrescrever docs/data/dashboard.json
python main.py --skip-json
```

No GitHub Actions (`.github/workflows/automacao.yml`), o agendamento diário roda às **`14:17 BRT` (`17:17 UTC`)**, o disparo manual (`workflow_dispatch`) aceita o input booleano `only_model`, e alterações em `docs/data/dashboard.json` e/ou `docs/data/clan-badge.png` são commitadas automaticamente com `[skip ci]`.

---

## Dashboard Web Público (GitHub Pages)

O dashboard público vive em `dashboard/` (**Vite + React 19 + TypeScript + Vanilla CSS**, tema dark Obsidian & Burnished Gold responsivo para desktop e mobile) e consome `./data/dashboard.json` e `./data/clan-badge.png` por caminho relativo, funcionando tanto no subpath `/pipeline-coc-headcount/` quanto localmente.

- **URL pública:** `https://https-junior.github.io/pipeline-coc-headcount/`
- **Recursos globais:**
  - Cabeçalho com **brasão oficial sincronizado** (logo + favicon), tag, nível, liga de guerra, sequência de vitórias, **`Pontos do Clã`** (com tooltip explicativo) e botão **Fórmula do Health Score**.
  - Dock de filtros fixo na rolagem com **`No clã / Ex-membros / Todos`** (padrão: `No clã`), filtro por cargo, busca instantânea por nome/`#TAG` (atalho `/`) e toggle global **`Ocultar parciais`**.
  - Semanas exibidas em português (**`S`**, ex.: `2026-S51` / `S51`), mantendo compatibilidade interna com as chaves ISO do JSON.
- **Abas disponíveis:**
  1. **Visão Geral:** 5 KPI cards alinhados (incluindo **`Eventos Realizados`** com detalhamento individual por categoria), evolução semanal do Health Score e `%` de ativos, **`Total de Membros & Rotatividade dos Membros`** (semanal/diário), **`Top 10 Health Score`**, **`Lista de Atenção`** (10 itens iniciais + expansão) e modal dinâmico da fórmula (`clan_summary.health_score_config`).
  2. **Atividade Semanal:** pré-selecionada na última semana consolidada (`latest_consolidated_week`), com banner de semana em andamento/parcial quando `< 4` dias coletados, métricas de Guerra, CWL, Capital, Doações e Health Score (tabela no desktop e cards no mobile).
  3. **Histórico Semanal:** matriz cronológica com coluna `Membro` fixa (`sticky`), seletor de janela (8, 12 ou todas as semanas), inversão de ordem e alternância entre gradiente de Health Score e status.
  4. **Doações & Temporadas:** temporada atual como padrão + opção **`Todas as temporadas`** (consolidando a soma histórica com coluna `Temporadas`), KPIs, tabela e rodapé reconciliados no filtro ativo, coluna `Membro` fixa no mobile e gráfico comparativo clicável entre temporadas.
  5. **Guerras, CWL & Capital:** eventos deduplicados com filtro por tipo e evento específico, **desempate por mérito** (ex.: Guerra/CWL por ataques, estrelas totais e destruição média; Capital por ouro total, ouro médio e ataques), coluna `Membro` fixa no mobile e estado pronto para `Jogos do Clã`.
  - **Ficha do Jogador (Drawer):** acessível clicando em qualquer membro em qualquer aba, com selo de CV, liga de troféus, escudo de guerra, permanência/retornos/sequência, gráfico semanal de Health Score, histórico de eventos e doações por temporada.

### Execução local

```bash
cd dashboard
npm install
npm run dev      # servidor de desenvolvimento em http://127.0.0.1:5173
# ou build e preview de produção:
npm run build
npm run preview  # http://127.0.0.1:4173
```

### Ativação do GitHub Pages (passo único)

No repositório no GitHub, acesse:
**`Settings` → `Pages` → `Build and deployment` → `Source: GitHub Actions`**

### Como funciona o deploy automático

- Como o commit diário de `docs/data/dashboard.json` e `docs/data/clan-badge.png` em `.github/workflows/automacao.yml` usa `GITHUB_TOKEN` + `[skip ci]`, ele **não** dispara um workflow `on: push` separado.
- Por isso, `automacao.yml` chama diretamente o workflow reutilizável `.github/workflows/deploy-pages.yml` no job `deploy-pages` (`needs: rodar-etl`), passando o `commit_sha` recém-publicado e com permissões restritas (`pages: write` e `id-token: write`, **sem** `secrets: inherit`).
- Qualquer push na branch `main` alterando `dashboard/**`, `docs/data/dashboard.json`, `docs/data/clan-badge.png` ou `.github/workflows/deploy-pages.yml` também dispara o deploy automaticamente.

---

## Testes e Qualidade

O workflow `.github/workflows/tests.yml` valida automaticamente backend e frontend em todo pull request e push na `main`:

```bash
# Backend (pytest)
pip install -r requirements-dev.txt
python3 -m pytest -v

# Frontend (TypeScript + Vite build)
cd dashboard
npm ci
npm run typecheck && npm run build
```

---

<p align="center">
  <sub>Este conteúdo não é afiliado, endossado, patrocinado ou aprovado especificamente pela Supercell, e a Supercell não se responsabiliza por ele. Saiba mais na <a href="https://supercell.com/en/fan-content-policy/" target="_blank" rel="noopener noreferrer">Supercell Fan Content Policy</a>.</sub>
</p>
