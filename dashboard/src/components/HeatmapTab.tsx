import { ArrowLeftRight } from 'lucide-react';
import { useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useStickyToolbar } from '../hooks/useStickyToolbar';
import type { Member, ScoreTier, WeekMeta, WeeklyRecord } from '../types/dashboard';
import {
  formatDecimal,
  formatInt,
  formatShortDateBR,
  formatWeekLabel,
  getScoreTier,
} from '../utils/format';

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

const DESKTOP_HEATMAP_QUERY = '(min-width: 1080px)';
const RANK_COL_WIDTH = 42;
const MEMBER_COL_WIDTH = 220;
const WEEK_COL_WIDTH = 58;

interface HeatCellStyle {
  background: string;
  borderColor: string;
  color: string;
}

const HEAT_TIER_STYLES: Record<ScoreTier, HeatCellStyle> = {
  high: {
    background: 'var(--score-high-bg)',
    borderColor: 'var(--score-high-border)',
    color: 'var(--score-high-text)',
  },
  good: {
    background: 'var(--score-good-bg)',
    borderColor: 'var(--score-good-border)',
    color: 'var(--score-good-text)',
  },
  mid: {
    background: 'var(--score-mid-bg)',
    borderColor: 'var(--score-mid-border)',
    color: 'var(--score-mid-text)',
  },
  low: {
    background: 'var(--score-low-bg)',
    borderColor: 'var(--score-low-border)',
    color: 'var(--score-low-text)',
  },
};

const HEAT_STATUS_LEGEND_STYLES = {
  on: {
    background: 'rgba(46, 196, 134, 0.24)',
    borderColor: 'rgba(46, 196, 134, 0.50)',
  },
  off: {
    background: 'rgba(229, 83, 91, 0.20)',
    borderColor: 'rgba(229, 83, 91, 0.46)',
  },
};

function getHeatStyle(score: number): HeatCellStyle {
  return HEAT_TIER_STYLES[getScoreTier(score)];
}

export function HeatmapTab({
  filteredMembers,
  weeklyMatrix,
  weekMetas,
  hidePartialWeeks,
  onSelectMember,
}: HeatmapTabProps) {
  const { toolbarRef, isStuck } = useStickyToolbar<HTMLDivElement>();
  const measureRef = useRef<HTMLDivElement>(null);
  const headBarRef = useRef<HTMLDivElement>(null);
  const bodyScrollRef = useRef<HTMLDivElement>(null);
  const [windowSize, setWindowSize] = useState<WindowSize>(8);
  const [newestFirst, setNewestFirst] = useState(true);
  const [colorMode, setColorMode] = useState<ColorMode>('score');
  const [memberSort, setMemberSort] = useState<MemberSort>('score');
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia(DESKTOP_HEATMAP_QUERY).matches : false,
  );
  const [containerWidth, setContainerWidth] = useState(0);
  const [hasScrollRight, setHasScrollRight] = useState(false);

  const eligibleWeeks = useMemo(
    () => (hidePartialWeeks ? weekMetas.filter((w) => !w.isPartial) : weekMetas),
    [weekMetas, hidePartialWeeks],
  );

  const visibleWeeks = useMemo(() => {
    const sliced = windowSize === 0 ? eligibleWeeks : eligibleWeeks.slice(-windowSize);
    return newestFirst ? [...sliced].reverse() : sliced;
  }, [eligibleWeeks, windowSize, newestFirst]);

  function updateBodyScrollCue() {
    const body = bodyScrollRef.current;
    if (!body) return;
    setHasScrollRight(body.scrollWidth - body.clientWidth - body.scrollLeft > 4);
  }

  useLayoutEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia(DESKTOP_HEATMAP_QUERY);
    const updateMedia = () => setIsDesktop(mq.matches);
    updateMedia();
    mq.addEventListener('change', updateMedia);

    const el = measureRef.current;
    const updateMeasurements = () => {
      if (el) setContainerWidth(el.clientWidth);
      updateBodyScrollCue();
    };
    updateMeasurements();

    let observer: ResizeObserver | null = null;
    if (el && typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(updateMeasurements);
      observer.observe(el);
    }
    window.addEventListener('resize', updateMeasurements, { passive: true });

    return () => {
      observer?.disconnect();
      mq.removeEventListener('change', updateMedia);
      window.removeEventListener('resize', updateMeasurements);
    };
  }, [visibleWeeks.length, filteredMembers.length, containerWidth]);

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

  const requiredWidth = RANK_COL_WIDTH + MEMBER_COL_WIDTH + visibleWeeks.length * WEEK_COL_WIDTH;
  const useSyncedOverflowHeader =
    isDesktop && containerWidth > 0 && requiredWidth > containerWidth + 1;

  function syncHeadScroll() {
    const head = headBarRef.current;
    const body = bodyScrollRef.current;
    if (head && body && body.scrollLeft !== head.scrollLeft) {
      body.scrollLeft = head.scrollLeft;
    }
    updateBodyScrollCue();
  }

  function handleBodyScroll() {
    if (useSyncedOverflowHeader) {
      const head = headBarRef.current;
      const body = bodyScrollRef.current;
      if (head && body && head.scrollLeft !== body.scrollLeft) {
        head.scrollLeft = body.scrollLeft;
      }
    }
    updateBodyScrollCue();
  }

  function renderWeekHeaders() {
    return (
      <tr>
        <th className="sticky-col sticky-rank-col" aria-label="Posição">
          #
        </th>
        <th className="sticky-col sticky-member-col">Membro</th>
        {visibleWeeks.map((w) => (
          <th
            key={w.weekIso}
            title={`${formatWeekLabel(w.weekIso)}: ${formatShortDateBR(w.weekStart)}–${formatShortDateBR(w.weekEnd)}${w.isPartial ? ` (${w.daysCollected} dias coletados)` : ''}`}
          >
            <span className={w.isPartial ? 'heatmap-week-partial' : undefined}>
              {w.shortLabel}
              {w.isPartial ? '*' : ''}
            </span>
            <span className="heatmap-week-sub">{formatShortDateBR(w.weekStart)}</span>
          </th>
        ))}
      </tr>
    );
  }

  function renderColGroup() {
    return (
      <colgroup>
        <col style={{ width: RANK_COL_WIDTH }} />
        <col style={{ width: MEMBER_COL_WIDTH }} />
        {visibleWeeks.map((w) => (
          <col key={w.weekIso} style={{ width: WEEK_COL_WIDTH }} />
        ))}
      </colgroup>
    );
  }

  function buildTooltip(memberName: string, w: WeekMeta, r: WeeklyRecord): string {
    const pillars = [
      r.active_war === 1 ? 'Guerra' : null,
      r.active_cwl === 1 ? 'CWL' : null,
      r.active_capital === 1 ? 'Capital' : null,
      r.active_donation === 1 ? 'Doação' : null,
    ].filter(Boolean);
    const pillarText = pillars.length > 0 ? pillars.join(', ') : 'Sem contribuição';
    const partialText = w.isPartial ? ` • Semana parcial (${w.daysCollected}d)` : '';
    return `${memberName} — ${formatWeekLabel(w.weekIso)} (${formatShortDateBR(w.weekStart)}–${formatShortDateBR(w.weekEnd)})${partialText}\nHealth Score: ${formatDecimal(r.health_score)} | Status: ${r.active_overall === 1 ? 'Ativo' : 'Inativo'}\nPilares: ${pillarText} | Doações: ${formatInt(r.donations)}/${formatInt(r.donation_goal_week)} (ativo ≥ ${formatInt(r.donation_active_threshold_week)}) | Dias: ${r.days_present}`;
  }

  return (
    <div id="panel-heatmap" role="tabpanel" aria-labelledby="tab-btn-heatmap" className="tab-panel">
      <div className="panel">
        <div
          ref={toolbarRef}
          className={`tab-toolbar tab-toolbar-sticky heatmap-toolbar${isStuck ? ' is-stuck' : ''}`}
        >
          <div className="toolbar-group heatmap-toolbar-group">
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
              className="btn-ghost heatmap-order-btn"
              aria-label={newestFirst ? 'Mais recente → antiga' : 'Mais antiga → recente'}
              title={newestFirst ? 'Mais recente → antiga' : 'Mais antiga → recente'}
              onClick={() => setNewestFirst((v) => !v)}
            >
              <ArrowLeftRight size={14} aria-hidden="true" />
              <span className="heatmap-order-label-full">
                {newestFirst ? 'Mais recente → antiga' : 'Mais antiga → recente'}
              </span>
              <span className="heatmap-order-label-short" aria-hidden="true">
                {newestFirst ? 'Rec. → Ant.' : 'Ant. → Rec.'}
              </span>
            </button>
          </div>

          <div className="toolbar-group heatmap-toolbar-group">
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

        <div className="heatmap-legend">
          {colorMode === 'score' ? (
            <>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_TIER_STYLES.high.background,
                    borderColor: HEAT_TIER_STYLES.high.borderColor,
                  }}
                />
                75–100 Excelente
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_TIER_STYLES.good.background,
                    borderColor: HEAT_TIER_STYLES.good.borderColor,
                  }}
                />
                50–74 Bom
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_TIER_STYLES.mid.background,
                    borderColor: HEAT_TIER_STYLES.mid.borderColor,
                  }}
                />
                25–49 Atenção
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_TIER_STYLES.low.background,
                    borderColor: HEAT_TIER_STYLES.low.borderColor,
                  }}
                />
                0–24 Crítico
              </span>
            </>
          ) : (
            <>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_STATUS_LEGEND_STYLES.on.background,
                    borderColor: HEAT_STATUS_LEGEND_STYLES.on.borderColor,
                  }}
                />
                AT = Ativo Geral
              </span>
              <span className="legend-item">
                <span
                  className="legend-swatch"
                  style={{
                    background: HEAT_STATUS_LEGEND_STYLES.off.background,
                    borderColor: HEAT_STATUS_LEGEND_STYLES.off.borderColor,
                  }}
                />
                IN = Sem contribuição
              </span>
            </>
          )}
          {!hidePartialWeeks && visibleWeeks.some((w) => w.isPartial) && (
            <span className="legend-item heatmap-legend-partial">
              <span className="legend-swatch legend-swatch-partial" aria-hidden="true" />
              <span>
                <span className="heatmap-week-partial mono">*</span> Semana parcial (&lt; 4 dias coletados)
              </span>
            </span>
          )}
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
          <div ref={measureRef} className={`heatmap-wrap${hasScrollRight ? ' has-scroll-right' : ''}`}>
            {useSyncedOverflowHeader && (
              <div
                ref={headBarRef}
                className="heatmap-sticky-head-bar"
                aria-hidden="true"
                onScroll={syncHeadScroll}
              >
                <table
                  className="heatmap-table heatmap-table-fixed"
                  style={{ width: requiredWidth }}
                >
                  {renderColGroup()}
                  <thead>{renderWeekHeaders()}</thead>
                </table>
              </div>
            )}

            <div
              ref={bodyScrollRef}
              className={`table-scroll${useSyncedOverflowHeader ? ' has-x-overflow' : ''}`}
              id="heatmap-scroll-container"
              onScroll={handleBodyScroll}
            >
              <table
                className={`heatmap-table${useSyncedOverflowHeader ? ' heatmap-table-fixed' : ''}`}
                id="heatmap-table"
                style={useSyncedOverflowHeader ? { width: requiredWidth } : undefined}
              >
                {useSyncedOverflowHeader && renderColGroup()}
                <thead className={useSyncedOverflowHeader ? 'heatmap-thead-hidden' : undefined}>
                  {renderWeekHeaders()}
                </thead>
                <tbody>
                  {sortedMembers.map((m, idx) => (
                    <tr key={m.tag}>
                      <td className="sticky-col sticky-rank-col">
                        <span className="table-rank-num">{idx + 1}</span>
                      </td>
                      <td className="sticky-col sticky-member-col">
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
                              <span className="heat-absent" title={`${m.name} — ausente em ${formatWeekLabel(w.weekIso)}`}>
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
                                className={`heat-cell ${isActive ? 'heat-status-on' : 'heat-status-off'}${w.isPartial ? ' heat-cell-partial' : ''}`}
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
                              className={`heat-cell${w.isPartial ? ' heat-cell-partial' : ''}`}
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
          </div>
        )}
      </div>
    </div>
  );
}
