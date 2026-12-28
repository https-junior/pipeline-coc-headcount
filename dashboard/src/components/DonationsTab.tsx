import { ArrowDown, ArrowDownLeft, ArrowUp, ArrowUpDown, Gift, Scale, Users } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useStickyToolbar } from '../hooks/useStickyToolbar';
import type { DonationSeason, EventRecord, GlobalFilters, Member } from '../types/dashboard';
import { buildScopedDonationRows } from '../utils/analytics';
import {
  formatDateBR,
  formatInt,
  formatRatio,
  formatRoleShort,
  formatSeasonLabel,
  formatSignedInt,
} from '../utils/format';
import { PodiumBadge } from './CocIcons';
import { KpiCard } from './KpiCard';
import { SeasonComparisonChart } from './SeasonComparisonChart';

interface DonationsTabProps {
  seasons: DonationSeason[];
  events: EventRecord[];
  members: Member[];
  memberByTag: Map<string, Member>;
  filters: GlobalFilters;
  onSelectMember: (tag: string) => void;
}

type SortKey = 'donations' | 'received' | 'netBalance' | 'ratio' | 'seasons' | 'name';

export function DonationsTab({
  seasons,
  events,
  members,
  memberByTag,
  filters,
  onSelectMember,
}: DonationsTabProps) {
  const { toolbarRef, isStuck } = useStickyToolbar<HTMLDivElement>();
  const defaultSeason = useMemo(
    () => seasons.find((s) => s.is_current)?.season ?? seasons[seasons.length - 1]?.season ?? '',
    [seasons],
  );
  const [selectedSeasonId, setSelectedSeasonId] = useState<string>(defaultSeason);
  const [sortKey, setSortKey] = useState<SortKey>('donations');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const orderedSeasonsDesc = useMemo(
    () => [...seasons].sort((a, b) => b.season.localeCompare(a.season)),
    [seasons],
  );

  const isAllSeasons = selectedSeasonId === 'ALL';

  const selectedSeason = useMemo(() => {
    if (isAllSeasons) return null;
    return seasons.find((s) => s.season === selectedSeasonId) ?? orderedSeasonsDesc[0] ?? null;
  }, [isAllSeasons, seasons, selectedSeasonId, orderedSeasonsDesc]);

  const allSeasonsSummary = useMemo(() => {
    if (seasons.length === 0) return null;
    let totalDonations = 0;
    let totalReceived = 0;
    let startDate = '';
    let endDate = '';
    for (const s of seasons) {
      totalDonations += s.total_donations;
      totalReceived += s.total_received;
      if (s.start_date && (!startDate || s.start_date < startDate)) startDate = s.start_date;
      if (s.end_date && (!endDate || s.end_date > endDate)) endDate = s.end_date;
    }
    const donByTag = new Map<string, number>();
    for (const ev of events) {
      if (ev.event_type !== 'DOACAO_TEMPORADA') continue;
      donByTag.set(ev.tag, (donByTag.get(ev.tag) ?? 0) + ev.donations);
    }
    let activeDonors = 0;
    for (const total of donByTag.values()) {
      if (total > 0) activeDonors += 1;
    }
    return {
      totalDonations,
      totalReceived,
      startDate,
      endDate,
      activeDonors,
    };
  }, [seasons, events]);

  function handleSelectSeason(nextId: string) {
    setSelectedSeasonId(nextId);
    if (nextId !== 'ALL' && sortKey === 'seasons') {
      setSortKey('donations');
      setSortDir('desc');
    }
  }

  const scoped = useMemo(() => {
    if (!isAllSeasons && !selectedSeason) {
      return {
        rows: [],
        totals: { donations: 0, received: 0, netBalance: 0, activeDonors: 0, totalMembers: 0, ratio: null },
      };
    }
    return buildScopedDonationRows(
      isAllSeasons ? 'ALL' : selectedSeason!,
      events,
      members,
      memberByTag,
      filters,
    );
  }, [isAllSeasons, selectedSeason, events, members, memberByTag, filters]);

  const sortedRows = useMemo(() => {
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...scoped.rows].sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'name') cmp = a.name.localeCompare(b.name, 'pt-BR');
      else if (sortKey === 'seasons') cmp = a.seasonsCount - b.seasonsCount;
      else if (sortKey === 'donations') cmp = a.donations - b.donations;
      else if (sortKey === 'received') cmp = a.received - b.received;
      else if (sortKey === 'netBalance') cmp = a.netBalance - b.netBalance;
      else if (sortKey === 'ratio') cmp = a.ratioSort - b.ratioSort;
      if (cmp !== 0) return cmp * dir;
      if (b.donations !== a.donations) return b.donations - a.donations;
      if (b.netBalance !== a.netBalance) return b.netBalance - a.netBalance;
      if (Math.abs(b.ratioSort - a.ratioSort) > 1e-9) return b.ratioSort - a.ratioSort;
      return a.name.localeCompare(b.name, 'pt-BR');
    });
  }, [scoped.rows, sortKey, sortDir]);

  const maxDonation = useMemo(
    () => Math.max(1, ...scoped.rows.map((r) => r.donations)),
    [scoped.rows],
  );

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

  const clanRefTotals = isAllSeasons
    ? allSeasonsSummary
    : selectedSeason
      ? {
          totalDonations: selectedSeason.total_donations,
          totalReceived: selectedSeason.total_received,
          activeDonors: selectedSeason.active_donors,
        }
      : null;

  const differsFromClanTotal =
    clanRefTotals !== null &&
    (scoped.totals.donations !== clanRefTotals.totalDonations ||
      scoped.totals.received !== clanRefTotals.totalReceived);

  const periodStart = isAllSeasons ? allSeasonsSummary?.startDate ?? '' : selectedSeason?.start_date ?? '';
  const periodEnd = isAllSeasons ? allSeasonsSummary?.endDate ?? '' : selectedSeason?.end_date ?? '';
  const showPodium = sortDir === 'desc' && sortKey !== 'name';

  function getPodiumRank(row: (typeof sortedRows)[number], idx: number): 1 | 2 | 3 | null {
    const hasPositiveMetric =
      sortKey === 'donations'
        ? row.donations > 0
        : sortKey === 'received'
          ? row.received > 0
          : sortKey === 'netBalance'
            ? row.netBalance > 0
            : sortKey === 'seasons'
              ? row.seasonsCount > 0
              : row.ratioSort > 0;
    return showPodium && idx < 3 && hasPositiveMetric ? ((idx + 1) as 1 | 2 | 3) : null;
  }

  return (
    <div id="panel-donations" role="tabpanel" aria-labelledby="tab-btn-donations" className="tab-panel">
      <div
        ref={toolbarRef}
        className={`panel tab-toolbar-panel${isStuck ? ' is-stuck' : ''}`}
      >
        <div className="tab-toolbar">
          <div className="toolbar-group">
            <label htmlFor="donation-season-select" className="toolbar-label">
              Temporada
            </label>
            <select
              id="donation-season-select"
              className="select-field mono"
              value={isAllSeasons ? 'ALL' : selectedSeason?.season ?? ''}
              onChange={(e) => handleSelectSeason(e.target.value)}
            >
              <option value="ALL">Todas as temporadas ({seasons.length})</option>
              {orderedSeasonsDesc.map((s) => (
                <option key={s.season} value={s.season}>
                  {s.season} ({formatSeasonLabel(s.season)}) {s.is_current ? '• atual' : ''}
                </option>
              ))}
            </select>
            {(periodStart || periodEnd) && (
              <span className="meta-chip" style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                Período: <strong className="mono">{formatDateBR(periodStart)}</strong> –{' '}
                <strong className="mono">{formatDateBR(periodEnd)}</strong>
              </span>
            )}
          </div>
          {!isAllSeasons && selectedSeason?.is_current && (
            <span className="badge badge-gold">Temporada em andamento</span>
          )}
        </div>
      </div>

      <div className="kpi-grid kpi-grid-4">
        <KpiCard
          id="kpi-don-total"
          label="Total de Doações"
          value={formatInt(scoped.totals.donations)}
          accentTone="gold"
          icon={<Gift size={14} />}
          sub={
            differsFromClanTotal && clanRefTotals
              ? `Total geral do clã: ${formatInt(clanRefTotals.totalDonations)}`
              : 'Conforme filtros aplicados'
          }
        />
        <KpiCard
          id="kpi-don-received"
          label="Total Recebidas"
          value={formatInt(scoped.totals.received)}
          accentTone="steel"
          icon={<ArrowDownLeft size={14} />}
          sub={
            differsFromClanTotal && clanRefTotals
              ? `Total geral do clã: ${formatInt(clanRefTotals.totalReceived)}`
              : 'Conforme filtros aplicados'
          }
        />
        <KpiCard
          id="kpi-don-net"
          label="Saldo Líquido"
          value={formatSignedInt(scoped.totals.netBalance)}
          tone={
            scoped.totals.netBalance > 0
              ? 'emerald'
              : scoped.totals.netBalance < 0
                ? 'crimson'
                : 'default'
          }
          icon={<Scale size={14} />}
          sub="Doações − Recebidas"
        />
        <KpiCard
          id="kpi-don-ratio"
          label="Taxa Média / Doadores"
          value={formatRatio(scoped.totals.donations, scoped.totals.received)}
          accentTone="steel"
          icon={<Users size={14} />}
          sub={
            <>
              <span className="mono">{scoped.totals.activeDonors}</span> doadores ativos de{' '}
              <span className="mono">{scoped.totals.totalMembers}</span> exibidos
            </>
          }
        />
      </div>

      <SeasonComparisonChart
        seasons={seasons}
        selectedSeason={isAllSeasons ? 'ALL' : selectedSeason?.season ?? ''}
        onSelectSeason={handleSelectSeason}
      />

      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              {isAllSeasons
                ? `Ranking Acumulado — Todas as Temporadas (${seasons.length})`
                : `Ranking da Temporada ${selectedSeason ? selectedSeason.season : ''}`}
            </h2>
            <p className="panel-subtitle">
              Totais calculados conforme os filtros ativos
            </p>
          </div>
        </div>

        {sortedRows.length === 0 ? (
          <div className="panel-body empty-state">
            <p>Nenhum registro de doação encontrado para os filtros aplicados.</p>
          </div>
        ) : (
          <>
          <div className="table-scroll sticky-table-wrap desktop-only" style={{ marginTop: 14 }}>
            <table className="data-table" id="donations-table">
              <thead>
                <tr>
                  <th className="rank-col sticky-col sticky-rank-col" aria-label="Posição">#</th>
                  <th
                    className="sticky-col sticky-member-col"
                    aria-sort={sortKey === 'name' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}
                  >
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'name' ? 'active' : ''}`}
                      onClick={() => toggleSort('name')}
                    >
                      Membro {renderSortIcon('name')}
                    </button>
                  </th>
                  {isAllSeasons && (
                    <th className="num" aria-sort={sortKey === 'seasons' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                      <button
                        type="button"
                        className={`sort-btn ${sortKey === 'seasons' ? 'active' : ''}`}
                        onClick={() => toggleSort('seasons')}
                      >
                        Temporadas {renderSortIcon('seasons')}
                      </button>
                    </th>
                  )}
                  <th className="num" aria-sort={sortKey === 'donations' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'donations' ? 'active' : ''}`}
                      onClick={() => toggleSort('donations')}
                    >
                      Doações {renderSortIcon('donations')}
                    </button>
                  </th>
                  <th className="num" aria-sort={sortKey === 'received' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'received' ? 'active' : ''}`}
                      onClick={() => toggleSort('received')}
                    >
                      Recebidas {renderSortIcon('received')}
                    </button>
                  </th>
                  <th className="num" aria-sort={sortKey === 'netBalance' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'netBalance' ? 'active' : ''}`}
                      onClick={() => toggleSort('netBalance')}
                    >
                      Saldo Líquido {renderSortIcon('netBalance')}
                    </button>
                  </th>
                  <th className="num" aria-sort={sortKey === 'ratio' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'ratio' ? 'active' : ''}`}
                      onClick={() => toggleSort('ratio')}
                    >
                      Taxa {renderSortIcon('ratio')}
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody>
                {sortedRows.map((row, idx) => {
                  const podiumRank = getPodiumRank(row, idx);
                  return (
                    <tr
                      key={row.tag}
                      className={`clickable${podiumRank === 1 ? ' is-podium-1' : ''}`}
                      onClick={() => onSelectMember(row.tag)}
                    >
                      <td className="rank-col sticky-col sticky-rank-col">
                        <span className="table-rank-slot">
                          {podiumRank ? (
                            <PodiumBadge rank={podiumRank} size="sm" />
                          ) : (
                            <span className="table-rank-num">{idx + 1}</span>
                          )}
                        </span>
                      </td>
                      <td className="sticky-col sticky-member-col">
                        <button
                          type="button"
                          className="member-cell-btn"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectMember(row.tag);
                          }}
                        >
                          <span className="member-cell-info">
                            <span className="member-name-text">{row.name}</span>
                            <span className="member-sub-meta">
                              {formatRoleShort(row.role)}
                              {row.status === 'INATIVO' && (
                                <span className="badge badge-neutral" style={{ padding: '1px 6px', fontSize: '0.66rem' }}>
                                  Ex-membro
                                </span>
                              )}
                            </span>
                          </span>
                        </button>
                      </td>
                      {isAllSeasons && (
                        <td className="num mono">{row.seasonsCount}</td>
                      )}
                      <td className="num">
                        <div className="bar-cell">
                          <span className="mono" style={{ fontWeight: 700, color: row.donations > 0 ? 'var(--gold-bright)' : 'var(--text-muted)' }}>
                            {formatInt(row.donations)}
                          </span>
                          <div className="bar-track" aria-hidden="true">
                            <div
                              className="bar-fill"
                              style={{ width: `${Math.min(100, (row.donations / maxDonation) * 100)}%` }}
                            />
                          </div>
                        </div>
                      </td>
                      <td className="num mono">{formatInt(row.received)}</td>
                      <td
                        className={`num mono ${
                          row.netBalance > 0
                            ? 'text-emerald'
                            : row.netBalance < 0
                              ? 'text-crimson'
                              : ''
                        }`}
                        style={{ fontWeight: 700 }}
                      >
                        {formatSignedInt(row.netBalance)}
                      </td>
                      <td className="num mono">{formatRatio(row.donations, row.received)}</td>
                    </tr>
                  );
                })}
              </tbody>
              <tfoot id="donations-table-footer">
                <tr>
                  <td className="rank-col sticky-col sticky-rank-col" aria-hidden="true" />
                  <td className="sticky-col sticky-member-col">
                    Total ({scoped.totals.totalMembers} {scoped.totals.totalMembers === 1 ? 'membro' : 'membros'})
                  </td>
                  {isAllSeasons && (
                    <td className="num mono">{seasons.length}</td>
                  )}
                  <td className="num mono text-gold">{formatInt(scoped.totals.donations)}</td>
                  <td className="num mono">{formatInt(scoped.totals.received)}</td>
                  <td
                    className={`num mono ${
                      scoped.totals.netBalance > 0
                        ? 'text-emerald'
                        : scoped.totals.netBalance < 0
                          ? 'text-crimson'
                          : ''
                    }`}
                  >
                    {formatSignedInt(scoped.totals.netBalance)}
                  </td>
                  <td className="num mono">
                    {formatRatio(scoped.totals.donations, scoped.totals.received)}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>

          <div className="mobile-only mobile-cards-list" id="donations-mobile-cards">
            <div className="mobile-sort-bar">
              <label htmlFor="donations-mobile-sort" className="mobile-sort-label">
                Ordenar por
              </label>
              <div className="mobile-sort-controls">
                <select
                  id="donations-mobile-sort"
                  className="select-field mobile-sort-select"
                  value={sortKey}
                  onChange={(e) => {
                    const nextKey = e.target.value as SortKey;
                    setSortKey(nextKey);
                    setSortDir(nextKey === 'name' ? 'asc' : 'desc');
                  }}
                >
                  <option value="donations">Doações</option>
                  <option value="received">Recebidas</option>
                  <option value="netBalance">Saldo Líquido</option>
                  <option value="ratio">Taxa</option>
                  {isAllSeasons && <option value="seasons">Temporadas</option>}
                  <option value="name">Nome (A–Z)</option>
                </select>
                <button
                  type="button"
                  id="donations-mobile-sort-dir"
                  className="btn-ghost mobile-sort-dir-btn"
                  aria-label={sortDir === 'asc' ? 'Ordem crescente' : 'Ordem decrescente'}
                  title={sortDir === 'asc' ? 'Ordem crescente' : 'Ordem decrescente'}
                  onClick={() => setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))}
                >
                  {sortDir === 'asc' ? <ArrowUp size={14} aria-hidden="true" /> : <ArrowDown size={14} aria-hidden="true" />}
                </button>
              </div>
            </div>

            {sortedRows.map((row, idx) => {
              const podiumRank = getPodiumRank(row, idx);
              return (
                <button
                  key={`mob-${row.tag}`}
                  type="button"
                  className={`mobile-member-card${podiumRank === 1 ? ' is-podium-1' : ''}`}
                  onClick={() => onSelectMember(row.tag)}
                >
                  <div className="mobile-card-head">
                    <div className="mobile-card-identity">
                      <span className="table-rank-slot">
                        {podiumRank ? (
                          <PodiumBadge rank={podiumRank} size="sm" />
                        ) : (
                          <span className="table-rank-num">{idx + 1}</span>
                        )}
                      </span>
                      <div className="mobile-card-title-wrap">
                        <div className="rank-name">{row.name}</div>
                        <div className="rank-meta">
                          <span>{formatRoleShort(row.role)}</span>
                          {row.status === 'INATIVO' && (
                            <span className="badge badge-neutral" style={{ padding: '1px 6px', fontSize: '0.66rem' }}>
                              Ex-membro
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                    <div className="mobile-card-highlight">
                      <span
                        className={`mono mobile-card-metric-main ${row.donations > 0 ? 'text-gold' : ''}`}
                        style={{ color: row.donations > 0 ? undefined : 'var(--text-muted)' }}
                      >
                        {formatInt(row.donations)}
                      </span>
                      <span className="mobile-card-metric-sub">doações</span>
                    </div>
                  </div>

                  <div className="bar-track mobile-card-bar" aria-hidden="true">
                    <div
                      className="bar-fill"
                      style={{ width: `${Math.min(100, (row.donations / maxDonation) * 100)}%` }}
                    />
                  </div>

                  <div className={`mobile-card-grid${isAllSeasons ? '' : ' is-cols-3'}`}>
                    <div className="mobile-kv">
                      <span className="mobile-kv-label">Recebidas</span>
                      <span className="mobile-kv-value">{formatInt(row.received)}</span>
                    </div>
                    <div className="mobile-kv">
                      <span className="mobile-kv-label">Saldo Líquido</span>
                      <span
                        className={`mobile-kv-value ${
                          row.netBalance > 0
                            ? 'text-emerald'
                            : row.netBalance < 0
                              ? 'text-crimson'
                              : ''
                        }`}
                        style={{ fontWeight: 700 }}
                      >
                        {formatSignedInt(row.netBalance)}
                      </span>
                    </div>
                    <div className="mobile-kv">
                      <span className="mobile-kv-label">Taxa</span>
                      <span className="mobile-kv-value">{formatRatio(row.donations, row.received)}</span>
                    </div>
                    {isAllSeasons && (
                      <div className="mobile-kv">
                        <span className="mobile-kv-label">Temporadas</span>
                        <span className="mobile-kv-value">{row.seasonsCount}</span>
                      </div>
                    )}
                  </div>
                </button>
              );
            })}

            <div className="mobile-summary-card" id="donations-mobile-footer">
              <div className="mobile-card-head">
                <span className="mobile-summary-title">
                  Total ({scoped.totals.totalMembers} {scoped.totals.totalMembers === 1 ? 'membro' : 'membros'})
                </span>
                <div className="mobile-card-highlight">
                  <span className="mono mobile-card-metric-main text-gold">
                    {formatInt(scoped.totals.donations)}
                  </span>
                  <span className="mobile-card-metric-sub">doações</span>
                </div>
              </div>
              <div className={`mobile-card-grid${isAllSeasons ? '' : ' is-cols-3'}`}>
                <div className="mobile-kv">
                  <span className="mobile-kv-label">Recebidas</span>
                  <span className="mobile-kv-value">{formatInt(scoped.totals.received)}</span>
                </div>
                <div className="mobile-kv">
                  <span className="mobile-kv-label">Saldo Líquido</span>
                  <span
                    className={`mobile-kv-value ${
                      scoped.totals.netBalance > 0
                        ? 'text-emerald'
                        : scoped.totals.netBalance < 0
                          ? 'text-crimson'
                          : ''
                    }`}
                    style={{ fontWeight: 700 }}
                  >
                    {formatSignedInt(scoped.totals.netBalance)}
                  </span>
                </div>
                <div className="mobile-kv">
                  <span className="mobile-kv-label">Taxa</span>
                  <span className="mobile-kv-value">
                    {formatRatio(scoped.totals.donations, scoped.totals.received)}
                  </span>
                </div>
                {isAllSeasons && (
                  <div className="mobile-kv">
                    <span className="mobile-kv-label">Temporadas</span>
                    <span className="mobile-kv-value">{seasons.length}</span>
                  </div>
                )}
              </div>
            </div>
          </div>
          </>
        )}

        {differsFromClanTotal && clanRefTotals && (
          <div className="scope-note">
            Filtro global ativo: exibindo <strong>{formatInt(scoped.totals.donations)}</strong> doações
            ({formatInt(scoped.totals.received)} recebidas). Total geral do clã{' '}
            {isAllSeasons ? (
              <>
                nas <strong>{seasons.length}</strong> temporadas:{' '}
              </>
            ) : (
              <>
                na temporada <strong>{selectedSeason?.season}</strong>:{' '}
              </>
            )}
            <strong>{formatInt(clanRefTotals.totalDonations)}</strong> doações /{' '}
            <strong>{formatInt(clanRefTotals.totalReceived)}</strong> recebidas (
            <strong>{clanRefTotals.activeDonors}</strong> doadores ativos). Troque o filtro para{' '}
            <strong>TODOS</strong> para incluir membros que já saíram.
          </div>
        )}
      </div>
    </div>
  );
}
