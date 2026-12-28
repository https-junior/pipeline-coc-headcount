import { ArrowDown, ArrowUp, ArrowUpDown, CalendarClock } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useStickyToolbar } from '../hooks/useStickyToolbar';
import type { GlobalFilters, Member, WeekMeta, WeeklyRecord } from '../types/dashboard';
import { matchesGlobalFilterForRow } from '../utils/analytics';
import {
  formatCompactNumber,
  formatDecimal,
  formatInt,
  formatPct,
  formatRoleShort,
  formatShortDateBR,
  formatWeekLabel,
  getScoreColor,
  getScoreTier,
} from '../utils/format';
import { CapitalGoldIcon, WarStarIcon } from './CocIcons';

interface WeeklyTabProps {
  weeklyMatrix: WeeklyRecord[];
  weekMetas: WeekMeta[];
  defaultWeekIso: string;
  memberByTag: Map<string, Member>;
  filters: GlobalFilters;
  onSelectMember: (tag: string) => void;
}

type SortKey = 'health_score' | 'name' | 'active_overall' | 'war' | 'cwl' | 'capital' | 'donations';
type ActivityQuickFilter = 'ALL' | 'ACTIVE' | 'INACTIVE';

export function WeeklyTab({
  weeklyMatrix,
  weekMetas,
  defaultWeekIso,
  memberByTag,
  filters,
  onSelectMember,
}: WeeklyTabProps) {
  const { toolbarRef, isStuck } = useStickyToolbar<HTMLDivElement>();
  const [selectedWeek, setSelectedWeek] = useState<string>(defaultWeekIso);
  const [activityFilter, setActivityFilter] = useState<ActivityQuickFilter>('ALL');
  const [sortKey, setSortKey] = useState<SortKey>('health_score');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const availableWeeks = useMemo(
    () => (filters.hidePartialWeeks ? weekMetas.filter((w) => !w.isPartial) : weekMetas),
    [weekMetas, filters.hidePartialWeeks],
  );
  const orderedWeeksDesc = useMemo(() => [...availableWeeks].reverse(), [availableWeeks]);

  useEffect(() => {
    if (availableWeeks.length === 0) return;
    const isStillAvailable = availableWeeks.some((w) => w.weekIso === selectedWeek);
    if (!isStillAvailable) {
      const hasDefault = availableWeeks.some((w) => w.weekIso === defaultWeekIso);
      setSelectedWeek(hasDefault ? defaultWeekIso : orderedWeeksDesc[0]?.weekIso ?? '');
    }
  }, [availableWeeks, defaultWeekIso, orderedWeeksDesc, selectedWeek]);

  const activeWeekMeta = useMemo(
    () =>
      availableWeeks.find((w) => w.weekIso === selectedWeek) ??
      availableWeeks.find((w) => w.weekIso === defaultWeekIso) ??
      orderedWeeksDesc[0] ??
      null,
    [availableWeeks, defaultWeekIso, orderedWeeksDesc, selectedWeek],
  );

  const weekRows = useMemo(() => {
    if (!activeWeekMeta) return [];
    return weeklyMatrix.filter((r) => {
      if (r.week_iso !== activeWeekMeta.weekIso) return false;
      if (!matchesGlobalFilterForRow(r.tag, r.name, r.role, memberByTag, filters)) return false;
      if (activityFilter === 'ACTIVE' && r.active_overall !== 1) return false;
      if (activityFilter === 'INACTIVE' && r.active_overall !== 0) return false;
      return true;
    });
  }, [weeklyMatrix, activeWeekMeta, memberByTag, filters, activityFilter]);

  const hasCwlData = useMemo(
    () => weekRows.some((r) => r.cwl_attacks_possible > 0 || r.cwl_attacks > 0),
    [weekRows],
  );

  useEffect(() => {
    if (!hasCwlData && sortKey === 'cwl') {
      setSortKey('health_score');
      setSortDir('desc');
    }
  }, [hasCwlData, sortKey]);

  const sortedRows = useMemo(() => {
    const effectiveSortKey: SortKey = !hasCwlData && sortKey === 'cwl' ? 'health_score' : sortKey;
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...weekRows].sort((a, b) => {
      let cmp = 0;
      if (effectiveSortKey === 'name') {
        const nameA = memberByTag.get(a.tag)?.name ?? a.name;
        const nameB = memberByTag.get(b.tag)?.name ?? b.name;
        cmp = nameA.localeCompare(nameB, 'pt-BR');
      } else if (effectiveSortKey === 'health_score') {
        cmp = a.health_score - b.health_score;
      } else if (effectiveSortKey === 'active_overall') {
        cmp = a.active_overall - b.active_overall;
      } else if (effectiveSortKey === 'war') {
        cmp = (a.war_attack_rate_pct ?? -1) - (b.war_attack_rate_pct ?? -1) || a.war_attacks - b.war_attacks;
      } else if (effectiveSortKey === 'cwl') {
        cmp = (a.cwl_attack_rate_pct ?? -1) - (b.cwl_attack_rate_pct ?? -1) || a.cwl_attacks - b.cwl_attacks;
      } else if (effectiveSortKey === 'capital') {
        cmp = a.capital_gold - b.capital_gold || a.capital_attacks - b.capital_attacks;
      } else if (effectiveSortKey === 'donations') {
        cmp = a.donations - b.donations;
      }
      if (cmp !== 0) return cmp * dir;
      return a.name.localeCompare(b.name, 'pt-BR');
    });
  }, [weekRows, hasCwlData, sortKey, sortDir, memberByTag]);

  const stats = useMemo(() => {
    const total = weekRows.length;
    const active = weekRows.filter((r) => r.active_overall === 1).length;
    const avgScore =
      total > 0
        ? Math.round((weekRows.reduce((s, r) => s + r.health_score, 0) / total) * 10) / 10
        : 0;
    const totalDon = weekRows.reduce((s, r) => s + r.donations, 0);
    return {
      total,
      active,
      pct: total > 0 ? Math.round((active / total) * 1000) / 10 : 0,
      avgScore,
      totalDon,
    };
  }, [weekRows]);

  function toggleSort(nextKey: SortKey) {
    if (sortKey === nextKey) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(nextKey);
      setSortDir(nextKey === 'name' ? 'asc' : 'desc');
    }
  }

  function renderSortIcon(key: SortKey) {
    if (sortKey !== key) return <ArrowUpDown size={12} aria-hidden="true" />;
    return sortDir === 'asc' ? <ArrowUp size={12} aria-hidden="true" /> : <ArrowDown size={12} aria-hidden="true" />;
  }

  function renderWarBadge(r: WeeklyRecord) {
    if (r.war_attacks_possible === 0 && r.war_attacks === 0) {
      return <span className="muted-dash">—</span>;
    }
    const rate = r.war_attack_rate_pct ?? 0;
    const tone = rate >= 100 ? 'emerald' : rate > 0 ? 'amber' : 'crimson';
    return (
      <span className="metric-stack">
        <span className={`badge badge-mono badge-${tone}`}>
          {r.war_attacks}/{r.war_attacks_possible} ({formatPct(rate, 0)})
        </span>
        {r.war_stars > 0 && (
          <span className="metric-sub coc-inline-metric">
            <span>{r.war_stars}</span>
            <WarStarIcon size={11} />
          </span>
        )}
        {r.wars_rostered > 1 && <span className="metric-sub">{r.wars_rostered}g</span>}
      </span>
    );
  }

  function renderCwlBadge(r: WeeklyRecord) {
    if (r.cwl_attacks_possible === 0 && r.cwl_attacks === 0) {
      return <span className="muted-dash">—</span>;
    }
    const rate = r.cwl_attack_rate_pct ?? 0;
    const tone = rate >= 100 ? 'emerald' : rate > 0 ? 'amber' : 'crimson';
    return (
      <span className="metric-stack">
        <span className={`badge badge-mono badge-${tone}`}>
          {r.cwl_attacks}/{r.cwl_attacks_possible} ({formatPct(rate, 0)})
        </span>
        {r.cwl_stars > 0 && (
          <span className="metric-sub coc-inline-metric">
            <span>{r.cwl_stars}</span>
            <WarStarIcon size={11} />
          </span>
        )}
      </span>
    );
  }

  function renderCapitalBadge(r: WeeklyRecord) {
    if (r.capital_attacks_possible === 0 && r.capital_attacks === 0) {
      return <span className="muted-dash">—</span>;
    }
    const rate = r.capital_attack_rate_pct ?? 0;
    const tone = rate >= 100 ? 'emerald' : rate > 0 ? 'amber' : 'crimson';
    return (
      <span className="metric-stack">
        <span className={`badge badge-mono badge-${tone}`}>
          {r.capital_attacks}/{r.capital_attacks_possible}
        </span>
        <span className="metric-sub coc-inline-metric">
          <CapitalGoldIcon size={11} />
          <span>{formatCompactNumber(r.capital_gold)}</span>
        </span>
      </span>
    );
  }

  return (
    <div id="panel-weekly" role="tabpanel" aria-labelledby="tab-btn-weekly" className="tab-panel">
      <div className="panel">
        <div
          ref={toolbarRef}
          className={`tab-toolbar tab-toolbar-sticky${isStuck ? ' is-stuck' : ''}`}
        >
          <div className="toolbar-group">
            <label htmlFor="weekly-week-select" className="toolbar-label">
              Semana
            </label>
            <select
              id="weekly-week-select"
              className="select-field mono"
              value={activeWeekMeta?.weekIso ?? ''}
              onChange={(e) => setSelectedWeek(e.target.value)}
            >
              {orderedWeeksDesc.map((w) => (
                <option key={w.weekIso} value={w.weekIso}>
                  {formatWeekLabel(w.weekIso)} ({formatShortDateBR(w.weekStart)}–{formatShortDateBR(w.weekEnd)})
                  {w.isInProgress ? ' • em andamento' : w.isPartial ? ' • parcial' : ''}
                  {w.weekIso === defaultWeekIso ? ' • consolidada' : ''}
                </option>
              ))}
            </select>

            <div className="segmented" role="group" aria-label="Filtrar atividade na semana">
              {(['ALL', 'ACTIVE', 'INACTIVE'] as ActivityQuickFilter[]).map((opt) => (
                <button
                  key={opt}
                  id={`weekly-activity-${opt.toLowerCase()}`}
                  type="button"
                  className="segmented-btn"
                  aria-pressed={activityFilter === opt}
                  onClick={() => setActivityFilter(opt)}
                >
                  {opt === 'ALL' ? 'Todos' : opt === 'ACTIVE' ? 'Ativos' : 'Inativos'}
                </button>
              ))}
            </div>
          </div>

          <div className="toolbar-stats" id="weekly-toolbar-stats">
            <span>
              Ativos na semana:{' '}
              <strong>
                {stats.active}/{stats.total} ({formatPct(stats.pct)})
              </strong>
            </span>
            <span>
              Health Score médio:{' '}
              <strong style={{ color: getScoreColor(stats.avgScore) }}>
                {formatDecimal(stats.avgScore)}
              </strong>
            </span>
            <span>
              Doações: <strong>{formatInt(stats.totalDon)}</strong>
            </span>
            {activeWeekMeta && (
              <>
                <span>
                  Meta doações: <strong>{formatInt(activeWeekMeta.donationGoalWeek)}</strong>
                </span>
                <span>
                  Limiar ativo: <strong>≥ {formatInt(activeWeekMeta.donationActiveThresholdWeek)}</strong>
                </span>
              </>
            )}
          </div>
        </div>

        {activeWeekMeta?.isPartial && (
          <div className="weekly-banner-wrap">
            <div className="status-banner" id="weekly-partial-banner" role="status">
              <CalendarClock size={16} aria-hidden="true" />
              <span>
                <strong>
                  {activeWeekMeta.isInProgress ? 'Semana em andamento' : 'Semana parcial'} (
                  {activeWeekMeta.daysCollected}/7{' '}
                  {activeWeekMeta.daysCollected === 1 ? 'dia coletado' : 'dias coletados'})
                </strong>
                {' — '}os números abaixo podem crescer até o fechamento da semana. A última semana
                consolidada é{' '}
                <button
                  type="button"
                  className="link-btn mono"
                  onClick={() => setSelectedWeek(defaultWeekIso)}
                >
                  {formatWeekLabel(defaultWeekIso)}
                </button>
                .
              </span>
            </div>
          </div>
        )}

        {sortedRows.length === 0 ? (
          <div className="panel-body empty-state">
            <p>Nenhum registro semanal encontrado para os filtros aplicados.</p>
          </div>
        ) : (
          <>
            <div className="table-scroll sticky-table-wrap desktop-only">
              <table className="data-table" id="weekly-table">
                <thead>
                  <tr>
                    <th className="rank-col" aria-label="Posição">#</th>
                    <th aria-sort={sortKey === 'name' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'name' ? 'active' : ''}`}
                        onClick={() => toggleSort('name')}
                      >
                        Membro {renderSortIcon('name')}
                      </button>
                    </th>
                    <th className="center" aria-sort={sortKey === 'active_overall' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'active_overall' ? 'active' : ''}`}
                        onClick={() => toggleSort('active_overall')}
                      >
                        Status {renderSortIcon('active_overall')}
                      </button>
                    </th>
                    <th aria-sort={sortKey === 'war' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'war' ? 'active' : ''}`}
                        onClick={() => toggleSort('war')}
                      >
                        Guerra {renderSortIcon('war')}
                      </button>
                    </th>
                    {hasCwlData && (
                      <th aria-sort={sortKey === 'cwl' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                        <button
                          type="button"
                          className={`sort-btn ${sortKey === 'cwl' ? 'active' : ''}`}
                          onClick={() => toggleSort('cwl')}
                        >
                          CWL {renderSortIcon('cwl')}
                        </button>
                      </th>
                    )}
                    <th aria-sort={sortKey === 'capital' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'capital' ? 'active' : ''}`}
                        onClick={() => toggleSort('capital')}
                      >
                        Capital (Atq • Ouro) {renderSortIcon('capital')}
                      </button>
                    </th>
                    <th className="num" aria-sort={sortKey === 'donations' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'donations' ? 'active' : ''}`}
                        onClick={() => toggleSort('donations')}
                      >
                        Doações {renderSortIcon('donations')}
                      </button>
                    </th>
                    <th className="num" aria-sort={sortKey === 'health_score' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'health_score' ? 'active' : ''}`}
                        onClick={() => toggleSort('health_score')}
                      >
                        Health Score {renderSortIcon('health_score')}
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortedRows.map((r, idx) => {
                    const member = memberByTag.get(r.tag);
                    const displayName = member?.name ?? r.name;
                    const displayRole = member?.role ?? r.role;
                    return (
                      <tr
                        key={`${r.week_iso}-${r.tag}`}
                        className="clickable"
                        onClick={() => onSelectMember(r.tag)}
                      >
                        <td className="rank-col">
                          <span className="table-rank-num">{idx + 1}</span>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="member-cell-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              onSelectMember(r.tag);
                            }}
                          >
                            <span className="member-name-text">{displayName}</span>
                            <span className="member-sub-meta">
                              {formatRoleShort(displayRole)}
                              {' • '}
                              <span className="mono">{r.days_present}d</span>
                            </span>
                          </button>
                        </td>
                        <td className="center">
                          <span className={`status-indicator ${r.active_overall === 1 ? 'is-active' : 'is-inactive'}`}>
                            <span className="status-dot" aria-hidden="true" />
                            <span>{r.active_overall === 1 ? 'Ativo' : 'Inativo'}</span>
                          </span>
                        </td>
                        <td>{renderWarBadge(r)}</td>
                        {hasCwlData && <td>{renderCwlBadge(r)}</td>}
                        <td>{renderCapitalBadge(r)}</td>
                        <td className="num">
                          <span className="metric-stack" style={{ justifyContent: 'flex-end' }}>
                            <span
                              className={`mono ${r.active_donation === 1 ? 'text-gold' : ''}`}
                              style={{ fontWeight: r.active_donation === 1 ? 700 : 500 }}
                            >
                              {formatInt(r.donations)}
                            </span>
                            <span className="metric-sub">/ rec {formatInt(r.donations_received)}</span>
                          </span>
                        </td>
                        <td className="num">
                          <span className={`score-pill score-${getScoreTier(r.health_score)}`}>
                            {formatDecimal(r.health_score)}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="mobile-only" id="weekly-mobile-cards">
              {sortedRows.map((r, idx) => {
                const member = memberByTag.get(r.tag);
                const displayName = member?.name ?? r.name;
                const displayRole = member?.role ?? r.role;
                return (
                  <button
                    key={`mob-${r.week_iso}-${r.tag}`}
                    type="button"
                    className="mobile-member-card"
                    onClick={() => onSelectMember(r.tag)}
                  >
                    <div className="mobile-card-head">
                      <div className="mobile-card-identity">
                        <span className="table-rank-slot">
                          <span className="table-rank-num">{idx + 1}</span>
                        </span>
                        <div className="mobile-card-title-wrap">
                          <div className="rank-name">{displayName}</div>
                          <div className="rank-meta">
                            {formatRoleShort(displayRole)} • <span className="mono">{r.days_present}d</span> na semana
                          </div>
                        </div>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className={`status-indicator ${r.active_overall === 1 ? 'is-active' : 'is-inactive'}`}>
                          <span className="status-dot" aria-hidden="true" />
                          <span>{r.active_overall === 1 ? 'Ativo' : 'Inativo'}</span>
                        </span>
                        <span className={`score-pill score-${getScoreTier(r.health_score)}`}>
                          {formatDecimal(r.health_score)}
                        </span>
                      </div>
                    </div>
                    <div className={`mobile-card-grid${hasCwlData ? '' : ' is-three'}`}>
                      <div className="mobile-kv">
                        <span className="mobile-kv-label">Guerra</span>
                        <span className="mobile-kv-value">{renderWarBadge(r)}</span>
                      </div>
                      {hasCwlData && (
                        <div className="mobile-kv">
                          <span className="mobile-kv-label">CWL</span>
                          <span className="mobile-kv-value">{renderCwlBadge(r)}</span>
                        </div>
                      )}
                      <div className="mobile-kv">
                        <span className="mobile-kv-label">Capital</span>
                        <span className="mobile-kv-value">{renderCapitalBadge(r)}</span>
                      </div>
                      <div className="mobile-kv">
                        <span className="mobile-kv-label">Doações</span>
                        <span className="mobile-kv-value">
                          {formatInt(r.donations)} (rec {formatInt(r.donations_received)})
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          </>
        )}

        {activeWeekMeta && (
          <div className="scope-note">
            Meta de doações da semana: <strong>{formatInt(activeWeekMeta.donationGoalWeek)}</strong>{' '}
            (membro ativo em doação com ≥{' '}
            <strong>{formatInt(activeWeekMeta.donationActiveThresholdWeek)}</strong>).{' '}
            Exibindo <strong>{stats.total}</strong> linha(s) para <strong>{formatWeekLabel(activeWeekMeta.weekIso)}</strong>.
            Total geral da semana (todos os presentes, incluindo saídas recentes):{' '}
            <strong>
              {activeWeekMeta.activeMembersWeek}/{activeWeekMeta.totalMembersWeek} (
              {formatPct(activeWeekMeta.activeMembersWeekPct)})
            </strong>
            .
          </div>
        )}
      </div>
    </div>
  );
}
