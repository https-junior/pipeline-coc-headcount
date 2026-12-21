import { ArrowDown, ArrowUp, ArrowUpDown } from 'lucide-react';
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

type SortKey = 'donations' | 'received' | 'netBalance' | 'ratio' | 'name';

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

  const selectedSeason = useMemo(
    () => seasons.find((s) => s.season === selectedSeasonId) ?? orderedSeasonsDesc[0] ?? null,
    [seasons, selectedSeasonId, orderedSeasonsDesc],
  );

  const scoped = useMemo(() => {
    if (!selectedSeason) {
      return {
        rows: [],
        totals: { donations: 0, received: 0, netBalance: 0, activeDonors: 0, totalMembers: 0, ratio: null },
      };
    }
    return buildScopedDonationRows(selectedSeason, events, members, memberByTag, filters);
  }, [selectedSeason, events, members, memberByTag, filters]);

  const sortedRows = useMemo(() => {
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...scoped.rows].sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'name') cmp = a.name.localeCompare(b.name, 'pt-BR');
      else if (sortKey === 'donations') cmp = a.donations - b.donations;
      else if (sortKey === 'received') cmp = a.received - b.received;
      else if (sortKey === 'netBalance') cmp = a.netBalance - b.netBalance;
      else if (sortKey === 'ratio') {
        const aVal = a.ratioSort === Number.POSITIVE_INFINITY ? 1e9 : a.ratioSort;
        const bVal = b.ratioSort === Number.POSITIVE_INFINITY ? 1e9 : b.ratioSort;
        cmp = aVal - bVal;
      }
      if (cmp !== 0) return cmp * dir;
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

  const differsFromClanTotal =
    selectedSeason !== null &&
    (scoped.totals.donations !== selectedSeason.total_donations ||
      scoped.totals.received !== selectedSeason.total_received);

  const showPodium = sortDir === 'desc' && sortKey !== 'name';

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
              value={selectedSeason?.season ?? ''}
              onChange={(e) => setSelectedSeasonId(e.target.value)}
            >
              {orderedSeasonsDesc.map((s) => (
                <option key={s.season} value={s.season}>
                  {s.season} ({formatSeasonLabel(s.season)}) {s.is_current ? '• atual' : ''}
                </option>
              ))}
            </select>
            {selectedSeason && (
              <span className="meta-chip" style={{ fontSize: '0.78rem', color: 'var(--text-secondary)' }}>
                Período: <strong className="mono">{formatDateBR(selectedSeason.start_date)}</strong> –{' '}
                <strong className="mono">{formatDateBR(selectedSeason.end_date)}</strong>
              </span>
            )}
          </div>
          {selectedSeason?.is_current && (
            <span className="badge badge-gold">Temporada em andamento</span>
          )}
        </div>
      </div>

      <div className="kpi-grid kpi-grid-4">
        <KpiCard
          id="kpi-don-total"
          label="Total de Doações"
          value={formatInt(scoped.totals.donations)}
          tone="gold"
          sub={
            differsFromClanTotal && selectedSeason
              ? `Total geral do clã: ${formatInt(selectedSeason.total_donations)}`
              : 'Conforme filtros aplicados'
          }
        />
        <KpiCard
          id="kpi-don-received"
          label="Total Recebidas"
          value={formatInt(scoped.totals.received)}
          sub={
            differsFromClanTotal && selectedSeason
              ? `Total geral do clã: ${formatInt(selectedSeason.total_received)}`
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
          sub="Doações − Recebidas"
        />
        <KpiCard
          id="kpi-don-ratio"
          label="Taxa Média / Doadores"
          value={formatRatio(scoped.totals.donations, scoped.totals.received)}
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
        selectedSeason={selectedSeason?.season ?? ''}
        onSelectSeason={setSelectedSeasonId}
      />

      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="panel-title">
              Ranking da Temporada {selectedSeason ? selectedSeason.season : ''}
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
          <div className="table-scroll sticky-table-wrap" style={{ marginTop: 14 }}>
            <table className="data-table" id="donations-table">
              <thead>
                <tr>
                  <th aria-sort={sortKey === 'name' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                    <button
                      type="button"
                      className={`sort-btn ${sortKey === 'name' ? 'active' : ''}`}
                      onClick={() => toggleSort('name')}
                    >
                      Membro {renderSortIcon('name')}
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
                  const hasPositiveMetric =
                    sortKey === 'donations'
                      ? row.donations > 0
                      : sortKey === 'received'
                        ? row.received > 0
                        : sortKey === 'netBalance'
                          ? row.netBalance > 0
                          : row.ratioSort > 0;
                  const podiumRank =
                    showPodium && idx < 3 && hasPositiveMetric ? ((idx + 1) as 1 | 2 | 3) : null;
                  return (
                    <tr
                      key={row.tag}
                      className={`clickable${podiumRank === 1 ? ' is-podium-1' : ''}`}
                      onClick={() => onSelectMember(row.tag)}
                    >
                      <td>
                        <button
                          type="button"
                          className="member-cell-btn"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectMember(row.tag);
                          }}
                        >
                          {showPodium && (
                            <span className="table-rank-slot">
                              {podiumRank ? (
                                <PodiumBadge rank={podiumRank} size="sm" />
                              ) : (
                                <span className="table-rank-num">{idx + 1}</span>
                              )}
                            </span>
                          )}
                          <span className="member-name-text">{row.name}</span>
                          <span className="member-sub-meta">
                            {formatRoleShort(row.role)}
                            {row.status === 'INATIVO' && (
                              <span className="badge badge-neutral" style={{ padding: '1px 6px', fontSize: '0.66rem' }}>
                                Inativo
                              </span>
                            )}
                          </span>
                        </button>
                      </td>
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
                  <td>
                    Total ({scoped.totals.totalMembers} {scoped.totals.totalMembers === 1 ? 'membro' : 'membros'})
                  </td>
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
        )}

        {differsFromClanTotal && selectedSeason && (
          <div className="scope-note">
            Filtro global ativo: exibindo <strong>{formatInt(scoped.totals.donations)}</strong> doações
            ({formatInt(scoped.totals.received)} recebidas). Total geral do clã na temporada{' '}
            <strong>{selectedSeason.season}</strong>:{' '}
            <strong>{formatInt(selectedSeason.total_donations)}</strong> doações /{' '}
            <strong>{formatInt(selectedSeason.total_received)}</strong> recebidas (
            <strong>{selectedSeason.active_donors}</strong> doadores ativos). Troque o filtro para{' '}
            <strong>TODOS</strong> para incluir membros que já saíram.
          </div>
        )}
      </div>
    </div>
  );
}
