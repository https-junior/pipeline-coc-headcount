# Pipeline CoC HeadCount

Pipeline diário de coleta, enriquecimento, deduplicação analítica, cálculo de **Clan Health Score (0–100)** e exportação JSON para acompanhamento de clãs no Clash of Clans.

> **Versão legada (Google Sheets):** A versão anterior do pipeline baseada em Google Sheets está preservada na tag `v1-sheets` (e na branch `legacy/sheets`).

---

## Guia Rápido de Fork / Reuso (Outro Clã)

Este repositório é plug-and-play para qualquer clã do Clash of Clans utilizando **PostgreSQL Serverless (Neon)**. Não é necessário criar schemas ou tabelas manualmente: **as migrations em `sql/migrations/` criam automaticamente toda a estrutura Medallion (`bronze`, `silver`, `gold`), chaves, FKs e índices** na primeira execução.

1. **Faça um fork** deste repositório no GitHub.
2. **Crie um projeto gratuito no [Neon](https://neon.tech)** e copie a string de conexão pooled (`DATABASE_URL`, normalmente com `?sslmode=require`).
3. **Configure os 3 Secrets obrigatórios** em `Settings → Secrets and variables → Actions → Secrets`:
   - `DATABASE_URL`: string de conexão PostgreSQL do Neon (use a URL do pooler; o pipeline força `prepare_threshold=None` para compatibilidade com PgBouncer).
   - `SUPERCELL_EMAIL`: e-mail da conta no portal de desenvolvedores da Supercell.
   - `SUPERCELL_PASSWORD`: senha da conta no portal de desenvolvedores da Supercell.
4. **Configure a Variable obrigatória (e 1 opcional)** em `Settings → Secrets and variables → Actions → Variables` (ou no `.env` / ambiente local):
   - `CLAN_TAG` *(obrigatória)*: tag do clã (ex.: `#ABC12345`).
   - `TIMEZONE` *(opcional, padrão `America/Sao_Paulo`)*: fuso horário IANA usado em `DATA_COLETA`, `DATA_TRATADA`, normalização de timestamps da API e `generated_at` (ex.: `UTC`, `Europe/Lisbon`, `America/New_York`).
   > Sem `DATABASE_URL` ou `CLAN_TAG`, `load_config()` interrompe a execução com erro explícito (não há fallbacks hardcoded). A `DATABASE_URL` nunca é exibida em `repr(PipelineConfig)`, logs ou `bronze.etl_runs.error_message`.
5. **Ative o GitHub Pages** em `Settings → Pages → Build and deployment → Source: GitHub Actions`.
6. **Dispare a primeira execução** em `Actions → Pipeline Diario CoC → Run workflow`. Na primeira execução, as migrations são aplicadas automaticamente e o banco é inicializado com `bronze`, `silver`, `gold` e auditoria em `bronze.etl_runs`.

---

## Arquitetura

```mermaid
flowchart LR
    API["API Clash of Clans"] --> AUTH["coc_auth.py / coc_client.py"]
    AUTH --> TR["transformer.py"]
    TR --> BRONZE["PostgreSQL Neon (bronze): raw_member_daily, raw_member_snapshot, raw_clan_meta, etl_runs"]
    BRONZE --> SILVER["PostgreSQL Neon (silver): VIEW member_daily_unified"]
    BRONZE --> AN["analytics.py (Backfill, Deduplicação, Health Score)"]
    AN --> GOLD["PostgreSQL Neon (gold): dim_membros, fato_semanal, fato_eventos, resumo_cla"]
    AN --> EXP["dashboard_export.py"]
    EXP --> JSON["docs/data/dashboard.json"]
    JSON --> WEB["dashboard/ (Vite + React + TS)"]
    WEB --> PAGES["GitHub Pages (Dashboard Público)"]
```

### Módulos em `src/`

| Módulo | Responsabilidade |
| --- | --- |
| `src/config.py` | Constantes, esquemas canônicos (`*_COLUMNS` / `*_COLUMN_TYPES`), `HealthScoreConfig`, `PipelineConfig` (com `database_url` obrigatório e redação em `repr`) e `load_config()`. |
| `src/http_client.py` | Criação de `requests.Session` com retry/backoff e timeout padrão. |
| `src/coc_auth.py` | Geração e revogação garantida de chave temporária no portal da Supercell. |
| `src/coc_client.py` | Cliente HTTP da API oficial do Clash of Clans (clã, guerra atual, liga/CWL, raids da capital e perfis individuais). |
| `src/transformer.py` | Transformações puras da coleta diária e serialização tipada (`dataframe_to_rows`, incluindo `nullable_int` e `nullable_float`). |
| `src/analytics.py` | Normalização via `LEFT JOIN` por `(DATA_TRATADA, TAG)`, backfill histórico desde `2026-08-28`, deduplicação de eventos e cálculo do Clan Health Score. |
| `src/dashboard_export.py` | Exportação compacta e estrita (`allow_nan=False`) de `docs/data/dashboard.json` sem qualquer dado sensível. |
| `src/postgres_loader.py` | Conexão `psycopg` v3 (`prepare_threshold=None`), migrations automáticas (`public.schema_migrations`), carga idempotente na camada `bronze` (`ON CONFLICT DO NOTHING`), leitura tipada, materialização atômica da camada `gold` e auditoria em `bronze.etl_runs`. |
| `src/pipeline.py` | Orquestração de `run_pipeline()` e `run_modeling()` sobre PostgreSQL, fechamento seguro da conexão, sanitização de `DATABASE_URL` em erros e revogação obrigatória da chave temporária da Supercell no bloco `finally`. |

---

## Persistência — Arquitetura Medallion no PostgreSQL (Neon)

O schema é versionado em `sql/migrations/001_initial_schema.sql` e aplicado automaticamente de forma transacional e idempotente via `public.schema_migrations`. Todas as tabelas de dados são **multi-clã** (incluem `clan_tag` na chave primária) e o cliente utiliza `prepare_threshold=None` para total compatibilidade com o pooler do Neon (PgBouncer).

### Camada `bronze` (dados brutos imutáveis e idempotência)

Todas as inserções usam **`ON CONFLICT (...) DO NOTHING`**, garantindo reexecução diária segura sem duplicar linhas nem sobrescrever histórico. Timestamps da API (`data_coleta`, `guerra_end_time`, `capital_start_time`) são preservados como `TEXT` para evitar deslocamento de fuso horário, e colunas opcionais aceitam `NULL` real.

| Tabela | Chave Primária | Descrição |
| --- | --- | --- |
| `bronze.raw_member_daily` | `(clan_tag, data_tratada, tag)` | Histórico diário de membros e contadores brutos (17 colunas de domínio + `clan_tag`, `data_tratada`, `ingested_at`). |
| `bronze.raw_member_snapshot` | `(clan_tag, data_tratada, tag)` | Snapshots diários enriquecidos (CV, liga de troféus, escudo, estado/ID de guerra, CWL, Capital e campos `nullable_int`: `estrelas_guerra_total`, `contribuicao_capital_total`, `pontos_jogos_cla`). |
| `bronze.raw_clan_meta` | `(clan_tag, data_tratada)` | Metadados diários do clã (nome, nível, pontos, capital, win streak, liga de guerra e headcount). |
| `bronze.etl_runs` | `run_id` (`BIGSERIAL`) | Auditoria de execuções (`clan_tag`, `data_tratada`, `mode`: `full` / `only_model` / `skip_model`, `status`: `RUNNING` / `SUCCESS` / `FAILED`, `rows_bronze`, `rows_gold`, timestamps e `error_message` sanitizado). |

### Camada `silver` (visão canônica unificada)

| Objeto | Tipo | Descrição |
| --- | --- | --- |
| `silver.member_daily_unified` | `VIEW` | `LEFT JOIN` entre `bronze.raw_member_daily` e `bronze.raw_member_snapshot` por `(clan_tag, data_tratada, tag)`, expondo `has_snapshot` e `guerra_avaliavel`. |

### Camada `gold` (modelo analítico materializado por clã)

A cada execução de modelagem (`write_db=True`), as 4 tabelas do `clan_tag` são substituídas **atomicamente em uma única transação** (`DELETE` filhos → pai, `INSERT` pai → filhos), respeitando chaves estrangeiras e `CHECK` constraints:

| Tabela | Chave Primária / FKs | Descrição |
| --- | --- | --- |
| `gold.dim_membros` | PK `(clan_tag, tag)` | Estado atual consolidado de cada membro (evita duplicação por promoção ou troca de nome), status `ATIVO`/`INATIVO`, permanência real, retornos, streak sem contribuir, Health Score (`0–100`) e temporada de doações atual. |
| `gold.fato_semanal` | PK `(clan_tag, semana_iso, tag)` · FK → `gold.dim_membros (clan_tag, tag)` | Matriz semanal ordenada cronologicamente via `inicio_semana` (`DATE`) com métricas deduplicadas, flags de atividade e `health_score_semanal` (`0–100`). |
| `gold.fato_eventos` | PK `(clan_tag, tipo_evento, evento_id, tag)` · FK → `gold.dim_membros (clan_tag, tag)` | Consolidado deduplicado de `GUERRA`, `LIGA`, `CAPITAL`, `DOACAO_TEMPORADA` e `JOGOS_CLA` (`origem_id` ∈ `OFICIAL`, `BACKFILL`). |
| `gold.resumo_cla` | PK `(clan_tag, data_tratada)` | Série temporal diária com headcount, entradas, saídas, turnover %, % de ativos na semana, Health Score médio, doações da temporada e join com `bronze.raw_clan_meta`. |

---

## Regras de Deduplicação e Backfill Retroativo

A união entre `DADOS` e `SNAPSHOTS_ENRIQUECIDOS` é feita via **`LEFT JOIN` por `(DATA_TRATADA, TAG)`** (normalizada para `YYYY-MM-DD`), nunca pelo timestamp exato de `DATA_COLETA`.

- **Guerra Regular (`TIPO_EVENTO = "GUERRA"`):**
  - **Regra crítica (`preparation`):** quando `GUERRA_ESTADO == "preparation"` ou `"notInWar"`, o dia **não é avaliável** — `ESCALADO_GUERRA` e `GUERRA_LIMITE_ATAQUES` são ignorados e não geram evento nem penalizam aproveitamento ou Health Score.
  - Quando `GUERRA_ESTADO` é `inWar` ou `warEnded` com `GUERRA_END_TIME`, usa-se o ID oficial `GUERRA_<GUERRA_END_TIME>` (`ORIGEM_ID = "OFICIAL"`), unificando o bloco anterior de backfill caso haja continuação monotônica (intervalo `<= 2` dias sem quedas em ataques/estrelas/destruição).
  - No histórico sem snapshot (`ORIGEM_ID = "BACKFILL"`), dias consecutivos com `ATAQUES_GUERRA > 0` e progressão monotônica são agrupados em `GUERRA_<DATA_INICIO>`. A semana de referência (`SEMANA_ISO`) usa a data no fuso configurado em `TIMEZONE` (padrão `America/Sao_Paulo`) de `GUERRA_END_TIME` (oficial) ou o último dia com alteração real (backfill), descartando repetições de `warEnded`.
- **Liga de Guerras / CWL (`TIPO_EVENTO = "LIGA"`):**
  - Usa `LIGA_<LIGA_TEMPORADA>` (`OFICIAL`) quando disponível, unificando blocos contíguos da mesma temporada. No backfill (`BACKFILL`), agrupa dias com `ATAQUES_LIGA > 0` (tolerando gaps `<= 3` dias) sem queda de ataques nos mesmos jogadores.
  - Em `FATO_EVENTOS`, usa-se o máximo por `(EVENTO_ID, TAG)` (nunca some os 8–12 dias repetidos).
  - Em `FATO_SEMANAL`, calculam-se **deltas diários contra o máximo acumulado anterior** da temporada por `TAG` — dias repetidos geram delta `0` e a soma das semanas reconcilia exatamente com `FATO_EVENTOS`.
- **Capital do Clã (`TIPO_EVENTO = "CAPITAL"`):**
  - Usa `CAPITAL_<YYYY-MM-DD>` a partir de `CAPITAL_START_TIME` no fuso configurado em `TIMEZONE` (padrão `America/Sao_Paulo`, `OFICIAL`).
  - No backfill (`BACKFILL`), mapeia cada dia para a sexta-feira da raid correspondente (sábado `-1d`, domingo `-2d`, seg–qui sexta anterior; sexta verifica reset coletivo `>= 50%` ou dia zerado para distinguir coleta pré-reset da madrugada). A transição backfill → `CAPITAL_START_TIME` unifica automaticamente no mesmo `EVENTO_ID`.
  - Membros presentes na janela `[sexta, segunda]` da raid ou que atacaram na raid são elegíveis ao pilar Capital na `SEMANA_ISO` da sexta-feira.
- **Temporadas de Doações (`TIPO_EVENTO = "DOACAO_TEMPORADA"`):**
  - Resets coletivos são detectados quando `>= 50%` dos membros presentes nos dois dias com doações positivas sofrem queda.
  - Deltas diários tratam retornos (ausente no dia anterior) e saídas/retornos no mesmo dia (`don_cur < don_prev` usa `don_cur`).
- **Jogos do Clã (`TIPO_EVENTO = "JOGOS_CLA"`):**
  - A partir de `SNAPSHOTS_ENRIQUECIDOS.PONTOS_JOGOS_CLA`, apenas deltas positivos a partir da 2ª observação não nula por `TAG` são contabilizados (agrupados por `JOGOS_<YYYY-MM>`).

---

## Fórmula do Clan Health Score (0–100)

Todos os pesos, metas e limiares são configuráveis via `HealthScoreConfig` (e variáveis de ambiente opcionais em `load_config()`).

| Pilar | Peso padrão | Env override | Aplicabilidade | Sub-score (0–100) |
| --- | :---: | --- | --- | --- |
| Doações | `20` | `PESO_DOACOES` | Sempre | $\min(100, \frac{\text{doações\_semana}}{\text{meta\_doacoes\_semanal}} \times 100)$ |
| Guerra Regular | `25` | `PESO_GUERRA` | `GUERRA_ATAQUES_POSSIVEIS > 0` | $0{,}70 \cdot \min(100, \frac{\text{ataques}}{\text{possíveis}} \times 100) + 0{,}30 \cdot \min(100, \frac{\text{estrelas}}{\text{possíveis} \times 3} \times 100)$ |
| Liga (CWL) | `25` | `PESO_LIGA` | `LIGA_ATAQUES_POSSIVEIS > 0` | $0{,}70 \cdot \min(100, \frac{\text{ataques}}{\text{possíveis}} \times 100) + 0{,}30 \cdot \min(100, \frac{\text{estrelas}}{\text{possíveis} \times 3} \times 100)$ |
| Capital | `20` | `PESO_CAPITAL` | `CAPITAL_ATAQUES_POSSIVEIS > 0` | $0{,}80 \cdot \min(100, \frac{\text{ataques}}{\text{possíveis}} \times 100) + 0{,}20 \cdot \min(100, \frac{\text{ouro}}{\text{meta\_ouro\_capital}} \times 100)$ |
| Consistência | `10` | `PESO_CONSISTENCIA` | Sempre | `%` de semanas com `ATIVO_GERAL = 1` nas últimas até 4 semanas presentes |

**Metas e limiares padrão:**
- `LIMIAR_ATIVO_DOACAO_SEMANAL = 50` (define `ATIVO_DOACAO = 1`, que agora compõe `ATIVO_GERAL`).
- `META_DOACOES_SEMANAL = 250`.
- `META_ATAQUES_CAPITAL = 6`.
- `META_OURO_CAPITAL = 12000`.
- `JANELAS_CONSISTENCIA_SEMANAS = 4`.
- `MIN_DIAS_SEMANA_CONSOLIDADA = 4`.

**Redistribuição proporcional:** quando um pilar não é aplicável (ex.: semana sem CWL, jogador não escalado em guerra ou guerra em `preparation`), o peso daquele pilar sai do denominador:

$$\text{HEALTH\_SCORE\_SEMANAL} = \text{round}\left(\frac{\sum_{p \in \text{aplicáveis}} w_p \cdot s_p}{\sum_{p \in \text{aplicáveis}} w_p},\; 1\right)$$

**`HEALTH_SCORE_ATUAL` (`DIM_MEMBROS`):** média ponderada por recência com pesos `[0.40, 0.30, 0.20, 0.10]` (normalizados) sobre as últimas até 4 semanas consolidadas do membro (ignorando a semana em curso caso ela tenha menos de `MIN_DIAS_SEMANA_CONSOLIDADA` dias coletados, exceto se for a única semana do membro).

---

## Dicionário de KPIs

### `DIM_MEMBROS`
- `STATUS`: `ATIVO` se presente na última data coletada do clã; senão `INATIVO`.
- `DIAS_NO_CLA_TOTAL`: total de datas coletadas em que a `TAG` apareceu.
- `DIAS_CONSECUTIVOS_ATUAIS`: sequência atual de datas coletadas consecutivas até a última coleta (`0` para `INATIVO`).
- `QTD_RETORNOS`: quantidade de vezes que o membro voltou após ausência em pelo menos uma coleta real do clã (dias sem execução do cron não geram falso retorno).
- `SEMANAS_SEGUIDAS_SEM_CONTRIBUIR`: semanas consecutivas com `ATIVO_GERAL = 0` (com proteção para semana em curso incompleta).
- `HEALTH_SCORE_ATUAL`: score ponderado de recência (0–100).
- `TEMPORADA_DOACAO_ATUAL`, `DOACOES_TEMPORADA_ATUAL`, `RECEBIDAS_TEMPORADA_ATUAL`, `TAXA_DOACAO_TEMPORADA_ATUAL`: acumulado na temporada de doações vigente.

### `FATO_SEMANAL`
- `SEMANA_ISO` / `INICIO_SEMANA` / `FIM_SEMANA`: chave ISO (`YYYY-Www`) e datas de segunda a domingo para ordenação cronológica exata.
- `APROVEITAMENTO_*_PCT`: `min(100, realizados / possíveis * 100)` quando elegível; nulo (`NULL` no PostgreSQL / `null` no JSON) quando não aplicável.
- `ATIVO_GUERRA`, `ATIVO_LIGA`, `ATIVO_CAPITAL`, `ATIVO_DOACAO`: indicadores binários semanais (`0`/`1`).
- `ATIVO_GERAL`: `1` se qualquer um dos 4 pilares de atividade acima for `1`.
- `HEALTH_SCORE_SEMANAL`: nota da semana (0–100).

### `FATO_EVENTOS`
- `TIPO_EVENTO`: `GUERRA`, `LIGA`, `CAPITAL`, `DOACAO_TEMPORADA` ou `JOGOS_CLA`.
- `ORIGEM_ID`: `OFICIAL` (ID vindo da API via `SNAPSHOTS_ENRIQUECIDOS`) ou `BACKFILL` (reconstruído historicamente de `DADOS`).

### `RESUMO_CLA`
- `TURNOVER_PCT`: `((ENTRADAS + SAIDAS) / 2) / ((HEADCOUNT_ANT + HEADCOUNT_ATUAL) / 2) * 100`.
- `MEMBROS_ATIVOS_SEMANA`, `PCT_ATIVOS_SEMANA`, `HEALTH_SCORE_MEDIO_SEMANA`: agregados semanais de `FATO_SEMANAL`.
- `DOACOES_DIA_DELTA` e `DOACOES_TEMPORADA_ACUM`: fluxo diário e acumulado da temporada de doações.
- `CLAN_LEVEL`, `CLAN_POINTS`, `CLAN_CAPITAL_POINTS`, `WAR_WIN_STREAK`, `WAR_LEAGUE`: metadados de `CLA_META_RAW` quando disponíveis.

---

## Exportação JSON (`docs/data/dashboard.json`)

O arquivo compacto e versionável contém:
- `schema_version` (`"2.0"`) e `generated_at` (ISO-8601 no fuso configurado em `TIMEZONE`, padrão `America/Sao_Paulo` / `UTC-3`)
- `clan_summary` (metadados do clã, KPIs consolidados, `dedup_totals` e `health_score_config`)
- `members` (`DIM_MEMBROS` em `snake_case`)
- `weekly_matrix` (`FATO_SEMANAL` em `snake_case`)
- `events` (`FATO_EVENTOS` em `snake_case`)
- `donation_seasons` (resumo e top 10 doadores por temporada)
- `history_series` (`RESUMO_CLA` em `snake_case`)

Nenhuma credencial, e-mail ou `DATABASE_URL` é gravado no JSON.

---

## Uso da CLI

```bash
# Execução completa diária (coleta CoC -> bronze -> modelagem -> gold + dashboard.json)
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
```

No GitHub Actions (`.github/workflows/automacao.yml`), o disparo manual (`workflow_dispatch`) também aceita o input booleano `only_model`, e alterações em `docs/data/dashboard.json` são commitadas automaticamente com `[skip ci]`.

---

## Dashboard Web Público (GitHub Pages)

O dashboard público da Fase 3 vive em `dashboard/` (**Vite + React 19 + TypeScript + Vanilla CSS**, dark mode estilo Clash of Clans) e consome `docs/data/dashboard.json` via caminho relativo (`./data/dashboard.json`), funcionando tanto no subpath `/pipeline-coc-headcount/` do GitHub Pages quanto localmente.

- **URL pública:** `https://https-junior.github.io/pipeline-coc-headcount/`
- **Abas disponíveis:**
  1. **Visão Geral & Clan Health Score:** KPIs consolidados, evolução semanal do Health Score/% de ativos, headcount/turnover (semanal e diário), Top 10 Health Score, Lista de Atenção (baseada apenas em ausência real de contribuição em semanas consolidadas) e modal dinâmico explicando a fórmula (`clan_summary.health_score_config`).
  2. **Atividade Semanal:** pré-selecionada na última semana consolidada (`latest_consolidated_week`), com badge visual de *"Semana em andamento"* / *"Semana parcial"* quando `< 4` dias coletados, badges de Guerra, CWL, Capital, Doações e Health Score (1 linha por membro no desktop e cards no mobile).
  3. **Histórico Semanal (Matriz):** heatmap cronológico com coluna `NOME` fixa (`sticky`), seletor de janela (8, 12 ou todas as semanas), inversão de ordem e alternância entre gradiente de Health Score e status `ATIVO`/`INATIVO`.
  4. **Doações & Temporadas:** KPIs, ranking e rodapé totalizador estritamente reconciliados no mesmo escopo filtrado, com comparativo clicável entre temporadas.
  5. **Guerras, CWL & Capital (Eventos):** visão deduplicada de `events[]` com filtro por tipo e evento específico (`event_id`), médias por ataque (estrelas, destruição e ouro na Capital) e estado vazio pronto para `JOGOS_CLA`.
  - **Ficha do Jogador (Drawer):** acessível clicando em qualquer membro em qualquer aba, com CV, liga de troféus, escudo de guerra, permanência, gráfico semanal de Health Score, histórico de eventos e doações por temporada.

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

- Como o commit diário de `docs/data/dashboard.json` em `.github/workflows/automacao.yml` usa `GITHUB_TOKEN` + `[skip ci]`, ele **não** dispara um workflow `on: push` separado.
- Por isso, `automacao.yml` chama diretamente o workflow reutilizável `.github/workflows/deploy-pages.yml` no job `deploy-pages` (`needs: rodar-etl`), passando o `commit_sha` recém-publicado e com permissões restritas (`pages: write` e `id-token: write`, **sem** `secrets: inherit`).
- Qualquer push na branch `main` alterando `dashboard/**`, `docs/data/dashboard.json` ou `.github/workflows/deploy-pages.yml` também dispara o deploy automaticamente.

---

## Testes

```bash
pip install -r requirements-dev.txt
python3 -m pytest -v
```

