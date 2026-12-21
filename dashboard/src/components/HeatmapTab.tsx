import { ArrowLeftRight } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useStickyToolbar } from '../hooks/useStickyToolbar';
import type { Member, WeekMeta, WeeklyRecord } from '../types/dashboard';
import { formatDecimal, formatInt, formatShortDateBR, getScoreTier } from '../utils/format';

interface HeatmapTabProps {
  filteredMembers: Member[];
  weeklyMatrix: WeeklyRecord[];
  weekMetas: WeekMeta[];
  hidePartialWeeks: boolean;
  onSelectMember: (tag: string) => void;
}

type WindowSize = 8 | 12 | 0;
type ColorMode = 'score' | 'status';
type MemberSort = 'score' | 'name' | 'streak' | 'active_weeks';

function getHeatStyle(score: number): { background: string; color: string } {
  const tier = getScoreTier(score);
  if (tier === 'high') {
    return { background: 'rgba(46, 196, 134, 0.28)', color: '#9cf0ca' };
  }
  if (tier === 'good') {
    return { background: 'rgba(229, 181, 79, 0.24)', color: '#f7d98e' };
  }
  if (tier === 'mid') {
    return { background: 'rgba(217, 130, 43, 0.26)', color: '#f5be84' };
  }
  return { background: 'rgba(229, 83, 91, 0.19)', color: '#f4a1a6' };
}

export function HeatmapTab({
  filteredMembers,
  weeklyMatrix,
  weekMetas,
  hidePartialWeeks,
  onSelectMember,
}: HeatmapTabProps) {
  const { toolbarRef, isStuck } = useStickyToolbar<HTMLDivElement>();
  const [windowSize, setWindowSize] = useState<WindowSize>(8);
  const [newestFirst, setNewestFirst] = useState(true);
  const [colorMode, setColorMode] = useState<ColorMode>('score');
  const [memberSort, setMemberSort] = useState<MemberSort>('score');

  const eligibleWeeks = useMemo(
    () => (hidePartialWeeks ? weekMetas.filter((w) => !w.isPartial) : weekMetas),
    [weekMetas, hidePartialWeeks],
  );

  const visibleWeeks = useMemo(() => {
    const sliced = windowSize === 0 ? eligibleWeeks : eligibleWeeks.slice(-windowSize);
    return newestFirst ? [...sliced].reverse() : sliced;
  }, [eligibleWeeks, windowSize, newestFirst]);

  const cellIndex = useMemo(() => {
    const map = new Map<string, WeeklyRecord>();
    for (const r of weeklyMatrix) {
      map.set(`${r.tag}__${r.week_iso}`, r);
    }
    return map;
  }, [weeklyMatrix]);

  const sortedMembers = useMemo(() => {
    return [...filteredMembers].sort((a, b) => {
      if (memberSort === 'name') return a.name.localeCompare(b.name, 'pt-BR');
      if (memberSort === 'streak') {
        return b.inactive_weeks_streak - a.inactive_weeks_streak || a.health_score_current - b.health_score_current;
      }
      if (memberSort === 'active_weeks') {
        const aCnt = visibleWeeks.reduce(
          (s, w) => s + (cellIndex.get(`${a.tag}__${w.weekIso}`)?.active_overall === 1 ? 1 : 0),
          0,
        );
        const bCnt = visibleWeeks.reduce(
          (s, w) => s + (cellIndex.get(`${b.tag}__${w.weekIso}`)?.active_overall === 1 ? 1 : 0),
          0,
        );
        return bCnt - aCnt || b.health_score_current - a.health_score_current;
      }
      return b.health_score_current - a.health_score_current || a.name.localeCompare(b.name, 'pt-BR');
    });
  }, [filteredMembers, memberSort, visibleWeeks, cellIndex]);

  function buildTooltip(memberName: string, w: WeekMeta, r: WeeklyRecord): string {
    const pillars = [
      r.active_war === 1 ? 'Guerra' : null,
      r.active_cwl === 1 ? 'CWL' : null,
      r.active_capital === 1 ? 'Capital' : null,
      r.active_donation === 1 ? 'Doação' : null,
    ].filter(Boolean);
    const pillarText = pillars.length > 0 ? pillars.join(', ') : 'Sem contribuição';
    const partialText = w.isPartial ? ` • Semana parcial (${w.daysCollected}d)` : '';
    return `${memberName} — ${w.weekIso} (${formatShortDateBR(w.weekStart)}–${formatShortDateBR(w.weekEnd)})${partialText}\nHealth Score: ${formatDecimal(r.health_score)} | Status: ${r.active_overall === 1 ? 'Ativo' : 'Inativo'}\nPilares: ${pillarText} | Doações: ${formatInt(r.donations)} | Dias: ${r.days_present}`;
  }

  return (
    <div id="panel-heatmap" role="tabpanel" aria-labelledby="tab-btn-heatmap" className="tab-panel">
      <div className="panel">
        <div
          ref={toolbarRef}
          className={`tab-toolbar tab-toolbar-sticky${isStuck ? ' is-stuck' : ''}`}
        >
          <div className="toolbar-group">
            <div className="segmented" role="group" aria-label="Janela de semanas">
              <button
                type="button"
                id="heatmap-win-8"
                className="segmented-btn"
                aria-pressed={windowSize === 8}
                onClick={() => setWindowSize(8)}
              >
                8 sem
              </button>
              <button
                type="button"
                id="heatmap-win-12"
                className="segmented-btn"
                aria-pressed={windowSize === 12}
                onClick={() => setWindowSize(12)}
              >
                12 sem
              </button>
              <button
                type="button"
                id="heatmap-win-all"
                className="segmented-btn"
                aria-pressed={windowSize === 0}
                onClick={() => setWindowSize(0)}
              >
                Todas ({eligibleWeeks.length})
              </button>
            </div>

            <button
              type="button"
              id="heatmap-invert-order"
              className="btn-ghost"
              onClick={() => setNewestFirst((v) => !v)}
            >
              <ArrowLeftRight size={14} aria-hidden="true" />
              {newestFirst ? 'Mais recente → antiga' : 'Mais antiga → recente'}
            </button>
          </div>

          <div className="toolbar-group">
            <div className="segmented" role="group" aria-label="Modo de cor da matriz">
              <button
                type="button"
                id="heatmap-mode-score"
                className="segmented-btn"
                aria-pressed={colorMode === 'score'}
                onClick={() => setColorMode('score')}
              >
                Health Score
              </button>
              <button
                type="button"
                id="heatmap-mode-status"
                className="segmented-btn"
                aria-pressed={colorMode === 'status'}
                onClick={() => setColorMode('status')}
              >
                Status
              </button>
            </div>

            <label className="sr-only" htmlFor="heatmap-member-sort">
              Ordenar membros
            </label>
            <select
              id="heatmap-member-sort"
              className="select-field"
              value={memberSort}
              onChange={(e) => setMemberSort(e.target.value as MemberSort)}
            >
              <option value="score">Ordenar: Health Score</option>
              <option value="active_weeks">Ordenar: Semanas ativas</option>
              <option value="streak">Ordenar: Sequência inativa</option>
              <option value="name">Ordenar: Nome (A–Z)</option>
            </select>
          </div>
        </div>

        {sortedMembers.length === 0 || visibleWeeks.length === 0 ? (
          <div className="panel-body empty-state">
            <p>
              {visibleWeeks.length === 0
                ? 'Nenhuma semana consolidada disponível para exibir na matriz.'
                : 'Nenhum membro encontrado para exibir na matriz.'}
            </p>
          </div>
        ) : (
          <div className="table-scroll" id="heatmap-scroll-container">
            <table className="heatmap-table" id="heatmap-table">
              <thead>
                <tr>
                  <th className="sticky-col">Membro</th>
                  {visibleWeeks.map((w) => (
                    <th
                      key={w.weekIso}
                      title={`${w.weekIso}: ${formatShortDateBR(w.weekStart)}–${formatShortDateBR(w.weekEnd)}${w.isPartial ? ` (${w.daysCollected} dias coletados)` : ''}`}
                    >
                      <span className={w.isPartial ? 'heatmap-week-partial' : undefined}>
                        {w.shortLabel}
                        {w.isPartial ? '*' : ''}
                      </span>
                      <span className="heatmap-week-sub">{formatShortDateBR(w.weekStart)}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {sortedMembers.map((m) => (
                  <tr key={m.tag}>
                    <td className="sticky-col">
                      <button
                        type="button"
                        className="member-cell-btn"
                        onClick={() => onSelectMember(m.tag)}
                      >
                        <span className="member-name-text">{m.name}</span>
                        <span className="member-sub-meta mono">
                          {formatDecimal(m.health_score_current)}
                        </span>
                      </button>
                    </td>
                    {visibleWeeks.map((w) => {
                      const rec = cellIndex.get(`${m.tag}__${w.weekIso}`);
                      if (!rec) {
                        return (
                          <td key={`${m.tag}-${w.weekIso}`}>
                            <span className="heat-absent" title={`${m.name} — ausente em ${w.weekIso}`}>
                              ·
                            </span>
                          </td>
                        );
                      }
                      const title = buildTooltip(m.name, w, rec);
                      if (colorMode === 'status') {
                        const isActive = rec.active_overall === 1;
                        return (
                          <td key={`${m.tag}-${w.weekIso}`}>
                            <button
                              type="button"
                              className={`heat-cell ${isActive ? 'heat-status-on' : 'heat-status-off'}`}
                              title={title}
                              aria-label={title}
                              onClick={() => onSelectMember(m.tag)}
                            >
                              {isActive ? 'AT' : 'IN'}
                            </button>
                          </td>
                        );
                      }
                      const st = getHeatStyle(rec.health_score);
                      return (
                        <td key={`${m.tag}-${w.weekIso}`}>
                          <button
                            type="button"
                            className="heat-cell"
                            style={st}
                            title={title}
                            aria-label={title}
                            onClick={() => onSelectMember(m.tag)}
                          >
                            {Math.round(rec.health_score)}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="heatmap-legend">
          {colorMode === 'score' ? (
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(46,196,134,0.35)' }} />
                75–100 Excelente
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(229,181,79,0.32)' }} />
                50–74 Bom
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(217,130,43,0.32)' }} />
                25–49 Atenção
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(229,83,91,0.26)' }} />
                0–24 Crítico
              </span>
            </>
          ) : (
            <>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(46,196,134,0.35)' }} />
                AT = Ativo Geral
              </span>
              <span className="legend-item">
                <span className="legend-swatch" style={{ background: 'rgba(229,83,91,0.26)' }} />
                IN = Sem contribuição
              </span>
            </>
          )}
          {!hidePartialWeeks && visibleWeeks.some((w) => w.isPartial) && (
            <span className="legend-item" style={{ marginLeft: 'auto' }}>
              <span className="heatmap-week-partial mono">*</span> Semana parcial (&lt; 4 dias coletados)
            </span>
          )}
        </div>
      </div>
    </div>
  );
}
