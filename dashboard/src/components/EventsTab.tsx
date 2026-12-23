import { ArrowDown, ArrowUp, ArrowUpDown, Trophy } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useStickyToolbar } from '../hooks/useStickyToolbar';
import type { CompetitiveEventType, DedupTotals, EventRecord, GlobalFilters, Member } from '../types/dashboard';
import { buildScopedEvents } from '../utils/analytics';
import {
  formatDecimal,
  formatEventLabel,
  formatInt,
  formatPct,
  formatRoleShort,
  formatWeekLabel,
} from '../utils/format';
import { CapitalGoldIcon, PodiumBadge, WarStarIcon } from './CocIcons';
import { KpiCard } from './KpiCard';

interface EventsTabProps {
  events: EventRecord[];
  dedupTotals: DedupTotals;
  memberByTag: Map<string, Member>;
  filters: GlobalFilters;
  onSelectMember: (tag: string) => void;
}

type SortKey =
  | 'name'
  | 'participations'
  | 'attacks'
  | 'rate'
  | 'avgStars'
  | 'avgDestruction'
  | 'gold'
  | 'avgGold'
  | 'clanGames';

function getAttackRateBadgeTone(rate: number | null): 'emerald' | 'gold' | 'amber' | 'crimson' {
  const value = rate ?? 0;
  if (value >= 90) return 'emerald';
  if (value >= 75) return 'gold';
  if (value >= 50) return 'amber';
  return 'crimson';
}

export function EventsTab({
  events,
  dedupTotals,
  memberByTag,
  filters,
  onSelectMember,
}: EventsTabProps) {
  const { toolbarRef, isStuck } = useStickyToolbar<HTMLDivElement>();
  const [eventType, setEventType] = useState<CompetitiveEventType>('GUERRA');
  const [selectedEventId, setSelectedEventId] = useState<string>('ALL');
  const [sortKey, setSortKey] = useState<SortKey>('attacks');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const scoped = useMemo(
    () => buildScopedEvents(eventType, selectedEventId, events, memberByTag, filters),
    [eventType, selectedEventId, events, memberByTag, filters],
  );

  const selectedOption = useMemo(
    () =>
      selectedEventId === 'ALL'
        ? null
        : scoped.eventOptions.find((opt) => opt.eventId === selectedEventId) ?? null,
    [scoped.eventOptions, selectedEventId],
  );

  const sortedRows = useMemo(() => {
    const dir = sortDir === 'asc' ? 1 : -1;
    return [...scoped.rows].sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'name') cmp = a.name.localeCompare(b.name, 'pt-BR');
      else if (sortKey === 'participations') cmp = a.participations - b.participations;
      else if (sortKey === 'attacks') cmp = a.attacks - b.attacks;
      else if (sortKey === 'rate') cmp = (a.attackRatePct ?? -1) - (b.attackRatePct ?? -1);
      else if (sortKey === 'avgStars') cmp = (a.avgStarsPerAttack ?? -1) - (b.avgStarsPerAttack ?? -1);
      else if (sortKey === 'avgDestruction')
        cmp = (a.avgDestructionPerAttack ?? -1) - (b.avgDestructionPerAttack ?? -1);
      else if (sortKey === 'gold') cmp = a.capitalGold - b.capitalGold;
      else if (sortKey === 'avgGold') cmp = (a.avgGoldPerAttack ?? -1) - (b.avgGoldPerAttack ?? -1);
      else if (sortKey === 'clanGames') cmp = a.clanGamesPoints - b.clanGamesPoints;
      if (cmp !== 0) return cmp * dir;
      if (eventType === 'GUERRA' || eventType === 'LIGA') {
        if (b.stars !== a.stars) return b.stars - a.stars;
        const destDiff = (b.avgDestructionPerAttack ?? -1) - (a.avgDestructionPerAttack ?? -1);
        if (Math.abs(destDiff) > 1e-9) return destDiff;
        if (b.attacks !== a.attacks) return b.attacks - a.attacks;
        return a.name.localeCompare(b.name, 'pt-BR');
      }
      if (eventType === 'CAPITAL') {
        if (b.capitalGold !== a.capitalGold) return b.capitalGold - a.capitalGold;
        const goldDiff = (b.avgGoldPerAttack ?? -1) - (a.avgGoldPerAttack ?? -1);
        if (Math.abs(goldDiff) > 1e-9) return goldDiff;
        if (b.attacks !== a.attacks) return b.attacks - a.attacks;
        return a.name.localeCompare(b.name, 'pt-BR');
      }
      if (eventType === 'JOGOS_CLA') {
        if (b.clanGamesPoints !== a.clanGamesPoints) return b.clanGamesPoints - a.clanGamesPoints;
        return a.name.localeCompare(b.name, 'pt-BR');
      }
      return a.name.localeCompare(b.name, 'pt-BR');
    });
  }, [scoped.rows, sortKey, sortDir, eventType]);

  function handleChangeType(nextType: CompetitiveEventType) {
    setEventType(nextType);
    setSelectedEventId('ALL');
    setSortKey(nextType === 'CAPITAL' ? 'gold' : nextType === 'JOGOS_CLA' ? 'clanGames' : 'attacks');
    setSortDir('desc');
  }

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

  const typeOptions: Array<{ type: CompetitiveEventType; label: string; count: number }> = [
    { type: 'GUERRA', label: 'Guerras', count: dedupTotals.war_events_count },
    { type: 'LIGA', label: 'CWL (Liga)', count: dedupTotals.cwl_seasons_count },
    { type: 'CAPITAL', label: 'Capital', count: dedupTotals.capital_raids_count },
    { type: 'JOGOS_CLA', label: 'Jogos do Clã', count: dedupTotals.clan_games_events_count },
  ];

  const isCombat = eventType === 'GUERRA' || eventType === 'LIGA';
  const showPodium = sortDir === 'desc' && sortKey !== 'name';

  return (
    <div id="panel-events" role="tabpanel" aria-labelledby="tab-btn-events" className="tab-panel">
      <div
        ref={toolbarRef}
        className={`panel tab-toolbar-panel${isStuck ? ' is-stuck' : ''}`}
      >
        <div className="tab-toolbar">
          <div className="pill-tabs" role="group" aria-label="Tipo de evento">
            {typeOptions.map((opt) => (
              <button
                key={opt.type}
                id={`events-type-${opt.type.toLowerCase()}`}
                type="button"
                className="pill-tab"
                aria-pressed={eventType === opt.type}
                onClick={() => handleChangeType(opt.type)}
              >
                <span>{opt.label}</span>
                <span className="pill-count">{opt.count}</span>
              </button>
            ))}
          </div>

          {scoped.eventOptions.length > 0 && (
            <div className="toolbar-group">
              <label htmlFor="event-id-select" className="toolbar-label">
                Evento
              </label>
              <select
                id="event-id-select"
                className="select-field"
                value={selectedEventId}
                onChange={(e) => setSelectedEventId(e.target.value)}
              >
                <option value="ALL">
                  Todos os eventos ({scoped.eventOptions.length})
                </option>
                {scoped.eventOptions.map((opt) => (
                  <option key={opt.eventId} value={opt.eventId}>
                    {formatEventLabel(eventType, opt.eventId, opt.startDate, opt.endDate)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </div>

      {eventType === 'JOGOS_CLA' && scoped.eventOptions.length === 0 ? (
        <div className="panel">
          <div className="empty-state" id="events-clan-games-empty">
            <div className="empty-icon">
              <Trophy size={20} aria-hidden="true" />
            </div>
            <h3>Sem eventos de Jogos do Clã registrados ainda</h3>
            <p>
              A pontuação dos Jogos do Clã é contabilizada automaticamente assim que o próximo evento
              começar e os membros pontuarem. Esta aba será preenchida automaticamente.
            </p>
          </div>
        </div>
      ) : (
        <>
          <div className="kpi-grid kpi-grid-4">
            <KpiCard
              id="kpi-ev-count"
              label={selectedEventId === 'ALL' ? 'Eventos / Participantes' : 'Participantes'}
              value={
                selectedEventId === 'ALL'
                  ? String(scoped.kpis.eventsCount)
                  : String(scoped.kpis.participantsCount)
              }
              unit={
                selectedEventId === 'ALL'
                  ? `• ${scoped.kpis.participantsCount} jog.`
                  : undefined
              }
              accentTone="steel"
              sub={
                selectedOption
                  ? `Semana ${formatWeekLabel(selectedOption.weekIso)}`
                  : 'Participantes únicos no período'
              }
            />

            <KpiCard
              id="kpi-ev-rate"
              label="Aproveitamento de Ataques"
              value={formatPct(scoped.kpis.attackRatePct)}
              tone={
                (scoped.kpis.attackRatePct ?? 0) >= 90
                  ? 'emerald'
                  : (scoped.kpis.attackRatePct ?? 0) >= 75
                    ? 'gold'
                    : 'amber'
              }
              sub={
                <span className="mono">
                  {formatInt(scoped.kpis.totalAttacks)} / {formatInt(scoped.kpis.totalAttackLimit)} ataques
                </span>
              }
            />

            {isCombat ? (
              <>
                <KpiCard
                  id="kpi-ev-stars"
                  label="Média Estrelas / Ataque"
                  value={formatDecimal(scoped.kpis.avgStarsPerAttack, 2)}
                  accentTone="gold"
                  sub={
                    <span className="mono coc-inline-metric">
                      <WarStarIcon size={11} />
                      <span>{formatInt(scoped.kpis.totalStars)} estrelas totais</span>
                    </span>
                  }
                />
                <KpiCard
                  id="kpi-ev-destruction"
                  label="Média Destruição / Ataque"
                  value={formatPct(scoped.kpis.avgDestructionPerAttack, 1)}
                  accentTone="steel"
                  sub="Destruição acumulada ÷ ataques realizados"
                />
              </>
            ) : eventType === 'CAPITAL' ? (
              <>
                <KpiCard
                  id="kpi-ev-gold"
                  label="Ouro Total da Capital"
                  value={formatInt(scoped.kpis.totalCapitalGold)}
                  accentTone="gold"
                  sub="Total no período filtrado"
                />
                <KpiCard
                  id="kpi-ev-gold-avg"
                  label="Ouro Médio / Ataque"
                  value={formatInt(scoped.kpis.avgGoldPerAttack)}
                  accentTone="emerald"
                  sub="Ouro total ÷ ataques realizados"
                />
              </>
            ) : (
              <>
                <KpiCard
                  id="kpi-ev-cg-points"
                  label="Pontos Jogos do Clã"
                  value={formatInt(scoped.kpis.totalClanGamesPoints)}
                  accentTone="gold"
                />
                <KpiCard
                  id="kpi-ev-cg-avg"
                  label="Média / Participante"
                  value={formatInt(
                    scoped.kpis.participantsCount > 0
                      ? scoped.kpis.totalClanGamesPoints / scoped.kpis.participantsCount
                      : 0,
                  )}
                  accentTone="steel"
                />
              </>
            )}
          </div>

          <div className="panel">
            {sortedRows.length === 0 ? (
              <div className="panel-body empty-state">
                <p>Nenhum participante corresponde aos filtros aplicados.</p>
              </div>
            ) : (
              <div className="table-scroll sticky-table-wrap">
                <table className="data-table" id="events-table">
                  <thead>
                    <tr>
                      <th
                        className="sticky-col"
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
                      {selectedEventId === 'ALL' && (
                        <th className="num" aria-sort={sortKey === 'participations' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                          <button
                            type="button"
                            className={`sort-btn ${sortKey === 'participations' ? 'active' : ''}`}
                            onClick={() => toggleSort('participations')}
                          >
                            Eventos {renderSortIcon('participations')}
                          </button>
                        </th>
                      )}
                      <th className="num" aria-sort={sortKey === 'attacks' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                        <button
                          type="button"
                          className={`sort-btn ${sortKey === 'attacks' ? 'active' : ''}`}
                          onClick={() => toggleSort('attacks')}
                        >
                          Ataques {renderSortIcon('attacks')}
                        </button>
                      </th>
                      <th className="num" aria-sort={sortKey === 'rate' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                        <button
                          type="button"
                          className={`sort-btn ${sortKey === 'rate' ? 'active' : ''}`}
                          onClick={() => toggleSort('rate')}
                        >
                          Aproveit. {renderSortIcon('rate')}
                        </button>
                      </th>
                      {isCombat && (
                        <>
                          <th className="num" aria-sort={sortKey === 'avgStars' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                            <button
                              type="button"
                              className={`sort-btn ${sortKey === 'avgStars' ? 'active' : ''}`}
                              onClick={() => toggleSort('avgStars')}
                            >
                              Estrelas / Atq {renderSortIcon('avgStars')}
                            </button>
                          </th>
                          <th className="num" aria-sort={sortKey === 'avgDestruction' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                            <button
                              type="button"
                              className={`sort-btn ${sortKey === 'avgDestruction' ? 'active' : ''}`}
                              onClick={() => toggleSort('avgDestruction')}
                            >
                              Destruição / Atq {renderSortIcon('avgDestruction')}
                            </button>
                          </th>
                        </>
                      )}
                      {eventType === 'CAPITAL' && (
                        <>
                          <th className="num" aria-sort={sortKey === 'gold' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                            <button
                              type="button"
                              className={`sort-btn ${sortKey === 'gold' ? 'active' : ''}`}
                              onClick={() => toggleSort('gold')}
                            >
                              Ouro Total {renderSortIcon('gold')}
                            </button>
                          </th>
                          <th className="num" aria-sort={sortKey === 'avgGold' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                            <button
                              type="button"
                              className={`sort-btn ${sortKey === 'avgGold' ? 'active' : ''}`}
                              onClick={() => toggleSort('avgGold')}
                            >
                              Ouro / Atq {renderSortIcon('avgGold')}
                            </button>
                          </th>
                        </>
                      )}
                      {eventType === 'JOGOS_CLA' && (
                        <th className="num" aria-sort={sortKey === 'clanGames' ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'}>
                          <button
                            type="button"
                            className={`sort-btn ${sortKey === 'clanGames' ? 'active' : ''}`}
                            onClick={() => toggleSort('clanGames')}
                          >
                            Pontos {renderSortIcon('clanGames')}
                          </button>
                        </th>
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {sortedRows.map((row, idx) => {
                      const hasPositiveMetric =
                        eventType === 'CAPITAL'
                          ? row.capitalGold > 0
                          : eventType === 'JOGOS_CLA'
                            ? row.clanGamesPoints > 0
                            : row.attacks > 0;
                      const podiumRank =
                        showPodium && idx < 3 && hasPositiveMetric ? ((idx + 1) as 1 | 2 | 3) : null;
                      return (
                        <tr
                          key={row.tag}
                          className={`clickable${podiumRank === 1 ? ' is-podium-1' : ''}`}
                          onClick={() => onSelectMember(row.tag)}
                        >
                          <td className="sticky-col">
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
                              <span className="member-cell-info">
                                <span className="member-name-text">{row.name}</span>
                                <span className="member-sub-meta">
                                  {formatRoleShort(row.role)}
                                  {row.status === 'INATIVO' && (
                                    <span className="badge badge-neutral" style={{ padding: '1px 6px', fontSize: '0.66rem' }}>
                                      Inativo
                                    </span>
                                  )}
                                </span>
                              </span>
                            </button>
                          </td>
                          {selectedEventId === 'ALL' && (
                            <td className="num mono">{row.participations}</td>
                          )}
                          <td className="num mono">
                            {row.attacks}/{row.attackLimit}
                          </td>
                          <td className="num">
                            <span
                              className={`badge badge-mono badge-${getAttackRateBadgeTone(row.attackRatePct)}`}
                            >
                              {formatPct(row.attackRatePct, 1)}
                            </span>
                          </td>
                          {isCombat && (
                            <>
                              <td className="num">
                                <span className="metric-stack" style={{ justifyContent: 'flex-end' }}>
                                  <strong className="mono text-gold">
                                    {formatDecimal(row.avgStarsPerAttack, 2)}
                                  </strong>
                                  <span className="metric-sub coc-inline-metric" style={{ gap: 0 }}>
                                    <span>({row.stars}</span>
                                    <span style={{ display: 'inline-flex', alignItems: 'center', marginLeft: 1 }}>
                                      <WarStarIcon size={11} />
                                    </span>
                                    <span>)</span>
                                  </span>
                                </span>
                              </td>
                              <td className="num mono">
                                {formatPct(row.avgDestructionPerAttack, 1)}
                              </td>
                            </>
                          )}
                          {eventType === 'CAPITAL' && (
                            <>
                              <td className="num">
                                <span
                                  className="coc-inline-metric coc-inline-metric-end mono text-gold"
                                  style={{ fontWeight: 700 }}
                                >
                                  <CapitalGoldIcon size={12} />
                                  <span>{formatInt(row.capitalGold)}</span>
                                </span>
                              </td>
                              <td className="num mono">{formatInt(row.avgGoldPerAttack)}</td>
                            </>
                          )}
                          {eventType === 'JOGOS_CLA' && (
                            <td className="num mono text-gold">{formatInt(row.clanGamesPoints)}</td>
                          )}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
