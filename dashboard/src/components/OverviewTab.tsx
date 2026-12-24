import { Activity, AlertTriangle, Award, ChevronRight, Gift, Swords, Users } from 'lucide-react';
import { useMemo, useState } from 'react';
import type { ClanSummary, GlobalFilters, HistoryPoint, Member, WeekMeta } from '../types/dashboard';
import {
  formatDecimal,
  formatInt,
  formatPct,
  formatRoleShort,
  formatWeekLabel,
  getScoreTier,
} from '../utils/format';
import { PodiumBadge, TownHallBadge } from './CocIcons';
import { HeadcountTurnoverChart } from './HeadcountTurnoverChart';
import { KpiCard } from './KpiCard';
import { WeeklyHealthChart } from './WeeklyHealthChart';

interface OverviewTabProps {
  summary: ClanSummary;
  filteredMembers: Member[];
  historySeries: HistoryPoint[];
  weekMetas: WeekMeta[];
  filters: GlobalFilters;
  onSelectMember: (tag: string) => void;
  onOpenFormula: () => void;
}

export function OverviewTab({
  summary,
  filteredMembers,
  historySeries,
  weekMetas,
  filters,
  onSelectMember,
  onOpenFormula,
}: OverviewTabProps) {
  const [showAllAttention, setShowAllAttention] = useState(false);

  const isFilteredFromDefault =
    filters.status !== 'ATIVO' || filters.role !== 'ALL' || filters.search.trim().length > 0;

  const filteredAvgHealth = useMemo(() => {
    if (filteredMembers.length === 0) return 0;
    const sum = filteredMembers.reduce((acc, m) => acc + m.health_score_current, 0);
    return Math.round((sum / filteredMembers.length) * 10) / 10;
  }, [filteredMembers]);

  const consolidatedMeta = useMemo(
    () => weekMetas.find((w) => w.weekIso === summary.latest_consolidated_week) ?? null,
    [weekMetas, summary.latest_consolidated_week],
  );

  const hsCfg = summary.health_score_config;
  const limiarPctNum = hsCfg.limiar_ativo_doacao_pct * 100;
  const limiarPctTxt = Number.isInteger(limiarPctNum)
    ? formatPct(limiarPctNum, 0)
    : formatPct(limiarPctNum, 1);
  const limiarMin = Math.round(hsCfg.meta_doacoes_min * hsCfg.limiar_ativo_doacao_pct);
  const limiarMax = Math.round(hsCfg.meta_doacoes_max * hsCfg.limiar_ativo_doacao_pct);

  const top10 = useMemo(() => {
    return [...filteredMembers]
      .sort((a, b) => {
        if (b.health_score_current !== a.health_score_current) {
          return b.health_score_current - a.health_score_current;
        }
        return a.name.localeCompare(b.name, 'pt-BR');
      })
      .slice(0, 10);
  }, [filteredMembers]);

  const attentionList = useMemo(() => {
    return [...filteredMembers]
      .filter((m) => m.inactive_weeks_streak > 0)
      .sort((a, b) => {
        if (b.inactive_weeks_streak !== a.inactive_weeks_streak) {
          return b.inactive_weeks_streak - a.inactive_weeks_streak;
        }
        if (a.health_score_current !== b.health_score_current) {
          return a.health_score_current - b.health_score_current;
        }
        return a.name.localeCompare(b.name, 'pt-BR');
      });
  }, [filteredMembers]);

  const visibleAttention = showAllAttention ? attentionList : attentionList.slice(0, 10);
  const dt = summary.dedup_totals;
  const eventItems = useMemo(() => {
    const items = [
      {
        key: 'wars',
        count: dt.war_events_count,
        label: dt.war_events_count === 1 ? 'Guerra' : 'Guerras',
        metric: `${formatInt(dt.war_attacks)} atq`,
      },
      {
        key: 'cwl',
        count: dt.cwl_seasons_count,
        label: dt.cwl_seasons_count === 1 ? 'Liga' : 'Ligas',
        metric: `${formatInt(dt.cwl_attacks)} atq`,
      },
      {
        key: 'capital',
        count: dt.capital_raids_count,
        label: 'Capital',
        metric: `${formatInt(dt.capital_attacks)} atq`,
      },
    ];
    if (dt.clan_games_events_count > 0) {
      items.push({
        key: 'clan_games',
        count: dt.clan_games_events_count,
        label: dt.clan_games_events_count === 1 ? 'Jogo' : 'Jogos',
        metric: `${formatInt(dt.clan_games_points_delta)} pts`,
      });
    }
    return items;
  }, [dt]);
  const hasClanGames = dt.clan_games_events_count > 0;
  const displayedHealth = isFilteredFromDefault
    ? filteredAvgHealth
    : summary.avg_health_score_active;

  return (
    <div id="panel-overview" role="tabpanel" aria-labelledby="tab-btn-overview" className="tab-panel">
      <div className="kpi-grid kpi-grid-5">
        <KpiCard
          id="kpi-avg-health"
          label={isFilteredFromDefault ? 'Health Score Médio (Filtro)' : 'Health Score Médio'}
          value={formatDecimal(displayedHealth)}
          unit="/ 100"
          tone={
            displayedHealth >= 75
              ? 'emerald'
              : displayedHealth >= 50
                ? 'gold'
                : displayedHealth >= 25
                  ? 'amber'
                  : 'crimson'
          }
          sub={
            isFilteredFromDefault
              ? `Média geral dos membros no clã: ${formatDecimal(summary.avg_health_score_active)}`
              : `${summary.active_members_count} membros no clã avaliados`
          }
          onInfoClick={onOpenFormula}
          infoLabel="Abrir fórmula do Clan Health Score"
        />

        <KpiCard
          id="kpi-headcount"
          label="Total de Membros"
          value={formatInt(summary.active_members_count)}
          accentTone="steel"
          icon={<Users size={14} />}
          sub={
            <>
              <span className="mono">{summary.inactive_members_count}</span> ex-membros •{' '}
              <span className="mono">{summary.total_members_historical}</span> total
            </>
          }
        />

        <KpiCard
          id="kpi-latest-consolidated"
          label="Ativos na Última Semana"
          value={formatPct(summary.pct_active_latest_consolidated_week)}
          accentTone={summary.pct_active_latest_consolidated_week >= 70 ? 'emerald' : 'gold'}
          icon={<Activity size={14} />}
          sub={
            <span className="mono">
              {formatWeekLabel(summary.latest_consolidated_week)}
              {consolidatedMeta
                ? ` • ${consolidatedMeta.activeMembersWeek}/${consolidatedMeta.totalMembersWeek} presentes`
                : ''}
            </span>
          }
        />

        <KpiCard
          id="kpi-current-donations"
          label="Doações Temporada Atual"
          value={formatInt(summary.current_donation_season_total)}
          accentTone="gold"
          icon={<Gift size={14} />}
          sub={
            <>
              Temporada <span className="mono text-gold">{summary.current_donation_season}</span> • Recebidas:{' '}
              <span className="mono">{formatInt(summary.current_donation_season_received)}</span>
            </>
          }
        />

        <article className="kpi-card kpi-card-events card-tone-gold" id="kpi-events-summary">
          <div className="kpi-top">
            <span className="kpi-label">Eventos Realizados</span>
            <span className="kpi-icon" aria-hidden="true">
              <Swords size={14} />
            </span>
          </div>
          <div className={`events-kpi-grid ${hasClanGames ? 'is-four' : 'is-three'}`}>
            {eventItems.map((item) => (
              <div key={item.key} className="events-kpi-item">
                <span className="events-kpi-title">
                  <strong className="mono">{formatInt(item.count)}</strong> {item.label}
                </span>
                <span className="events-kpi-metric mono">{item.metric}</span>
              </div>
            ))}
          </div>
        </article>
      </div>

      <div className="grid-2">
        <WeeklyHealthChart weeks={weekMetas} hidePartialWeeks={filters.hidePartialWeeks} />
        <HeadcountTurnoverChart
          historySeries={historySeries}
          weekMetas={weekMetas}
          hidePartialWeeks={filters.hidePartialWeeks}
        />
      </div>

      <div className="grid-2 grid-2-start">
        <section className="panel" id="block-top-10" aria-labelledby="top-10-heading">
          <div className="panel-header">
            <div>
              <h2 id="top-10-heading" className="panel-title">
                <Award size={16} className="text-gold" aria-hidden="true" />
                Top 10 Health Score
              </h2>
              <p className="panel-subtitle">
                Maiores notas entre os membros filtrados
              </p>
            </div>
          </div>

          {top10.length === 0 ? (
            <div className="panel-body empty-state">
              <p>Nenhum membro corresponde aos filtros selecionados.</p>
            </div>
          ) : (
            <div className="rank-list">
              {top10.map((m, idx) => (
                <button
                  key={m.tag}
                  id={`top10-member-${idx + 1}`}
                  type="button"
                  className={`rank-item${idx === 0 ? ' is-rank-1' : ''}`}
                  onClick={() => onSelectMember(m.tag)}
                >
                  <div className="rank-left">
                    {idx < 3 ? (
                      <PodiumBadge rank={(idx + 1) as 1 | 2 | 3} size="md" />
                    ) : (
                      <span className="rank-pos">{idx + 1}</span>
                    )}
                    <div className="rank-info">
                      <div className="rank-name">{m.name}</div>
                      <div className="rank-meta">
                        <span className="rank-meta-group">
                          <span>{formatRoleShort(m.role)}</span>
                          {m.town_hall_level !== null && (
                            <>
                              <span aria-hidden="true">•</span>
                              <TownHallBadge level={m.town_hall_level} compact />
                            </>
                          )}
                        </span>
                        <span className="rank-meta-sep" aria-hidden="true">
                          •
                        </span>
                        <span>
                          <span className="mono">{m.days_in_clan_total}d</span> no clã
                        </span>
                      </div>
                    </div>
                  </div>
                  <div className="rank-right">
                    <span className={`score-pill score-${getScoreTier(m.health_score_current)}`}>
                      {formatDecimal(m.health_score_current)}
                    </span>
                    <ChevronRight size={15} color="var(--text-muted)" aria-hidden="true" />
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="panel" id="block-attention" aria-labelledby="attention-heading">
          <div className="panel-header">
            <div>
              <h2 id="attention-heading" className="panel-title">
                <AlertTriangle size={16} className="text-crimson" aria-hidden="true" />
                Lista de Atenção ({attentionList.length})
              </h2>
              <p className="panel-subtitle">
                Baseada apenas em semanas consolidadas sem contribuição real (guerra, CWL, capital ou
                doação ≥ {limiarPctTxt} da meta semanal, entre {formatInt(limiarMin)} e{' '}
                {formatInt(limiarMax)})
              </p>
            </div>
          </div>

          {attentionList.length === 0 ? (
            <div className="panel-body empty-state">
              <p>Nenhum membro em sequência de inatividade neste filtro.</p>
            </div>
          ) : (
            <div className="rank-list">
              {visibleAttention.map((m) => (
                <button
                  key={m.tag}
                  type="button"
                  className="rank-item"
                  onClick={() => onSelectMember(m.tag)}
                >
                  <div className="rank-left">
                    <span
                      className="rank-pos alert"
                      title={`${m.inactive_weeks_streak} ${m.inactive_weeks_streak === 1 ? 'semana' : 'semanas'} sem contribuir`}
                    >
                      {m.inactive_weeks_streak}s
                    </span>
                    <div className="rank-info">
                      <div className="rank-name">{m.name}</div>
                      <div className="rank-meta">
                        <span>
                          <span className="mono">{m.inactive_weeks_streak}</span>
                          {'\u00A0'}
                          {m.inactive_weeks_streak === 1 ? 'semana sem contribuir' : 'semanas sem contribuir'}
                        </span>
                        <span className="rank-meta-sep" aria-hidden="true">
                          •
                        </span>
                        <span>{formatRoleShort(m.role)}</span>
                      </div>
                    </div>
                  </div>
                  <div className="rank-right">
                    <span className={`score-pill score-${getScoreTier(m.health_score_current)}`}>
                      {formatDecimal(m.health_score_current)}
                    </span>
                    <ChevronRight size={15} color="var(--text-muted)" aria-hidden="true" />
                  </div>
                </button>
              ))}

              {attentionList.length > 10 && (
                <div className="rank-list-footer">
                  <button
                    type="button"
                    id="btn-toggle-all-attention"
                    className="btn-ghost"
                    onClick={() => setShowAllAttention((prev) => !prev)}
                  >
                    {showAllAttention
                      ? 'Mostrar menos'
                      : `Ver todos (${attentionList.length})`}
                  </button>
                </div>
              )}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
