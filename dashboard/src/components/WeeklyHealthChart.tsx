import { useEffect, useMemo, useState } from 'react';
import type { WeekMeta } from '../types/dashboard';
import { formatDecimal, formatInt, formatPct, formatShortDateBR, formatWeekLabel } from '../utils/format';

interface WeeklyHealthChartProps {
  weeks: WeekMeta[];
  hidePartialWeeks: boolean;
}

const WIDTH = 640;
const HEIGHT = 260;
const PAD_LEFT = 42;
const PAD_RIGHT = 54;
const PAD_TOP = 18;
const PAD_BOTTOM = 42;
const INNER_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const INNER_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

export function WeeklyHealthChart({ weeks, hidePartialWeeks }: WeeklyHealthChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  useEffect(() => {
    setHoverIdx(null);
  }, [hidePartialWeeks]);

  const series = useMemo(
    () => (hidePartialWeeks ? weeks.filter((w) => !w.isPartial) : weeks),
    [weeks, hidePartialWeeks],
  );

  const hasPartial = useMemo(() => weeks.some((w) => w.isPartial), [weeks]);

  if (series.length === 0) {
    return (
      <div className="panel">
        <div className="panel-body empty-state">
          <p>Sem semanas suficientes para exibir o gráfico.</p>
        </div>
      </div>
    );
  }

  const xFor = (idx: number) =>
    series.length === 1 ? PAD_LEFT + INNER_W / 2 : PAD_LEFT + (idx / (series.length - 1)) * INNER_W;
  const yFor = (val: number) => PAD_TOP + INNER_H - (Math.max(0, Math.min(100, val)) / 100) * INNER_H;

  const healthPath = series
    .map((w, i) => `${i === 0 ? 'M' : 'L'} ${xFor(i).toFixed(1)} ${yFor(w.avgHealthScoreWeek).toFixed(1)}`)
    .join(' ');
  const activePath = series
    .map((w, i) => `${i === 0 ? 'M' : 'L'} ${xFor(i).toFixed(1)} ${yFor(w.activeMembersWeekPct).toFixed(1)}`)
    .join(' ');
  const healthArea = `${healthPath} L ${xFor(series.length - 1).toFixed(1)} ${(PAD_TOP + INNER_H).toFixed(1)} L ${xFor(0).toFixed(1)} ${(PAD_TOP + INNER_H).toFixed(1)} Z`;

  const yTicks = [0, 25, 50, 75, 100];
  const labelStep = series.length > 12 ? 2 : 1;
  const lastIdx = series.length - 1;
  const lastX = xFor(lastIdx);
  const minGapToLast =
    labelStep > 1 ? Math.max(40, (INNER_W / Math.max(1, lastIdx)) * 1.4) : 34;
  const activeHover = hoverIdx !== null && series[hoverIdx] ? series[hoverIdx] : null;
  const hoverXPct = hoverIdx !== null ? (xFor(hoverIdx) / WIDTH) * 100 : 50;

  return (
    <article className="panel" id="chart-weekly-health">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Evolução Semanal: Health Score &amp; Atividade</h2>
          <p className="panel-subtitle">
            Média semanal do Health Score (0–100) e % de membros com pelo menos 1 contribuição
          </p>
        </div>
      </div>

      <div className="chart-wrap">
        <div className="chart-legend">
          <span className="legend-item">
            <span className="legend-dot" style={{ background: 'var(--gold)' }} />
            Health Score Médio
          </span>
          <span className="legend-item">
            <span className="legend-dot" style={{ background: 'var(--emerald)' }} />
            % Ativos na Semana
          </span>
          {!hidePartialWeeks && hasPartial && (
            <span className="legend-item">
              <span className="legend-dot hollow" />
              Semana parcial (&lt; 4 dias)
            </span>
          )}
        </div>

        <svg
          className="chart-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Gráfico semanal de Health Score médio e percentual de ativos"
          onMouseLeave={() => setHoverIdx(null)}
        >
          <defs>
            <linearGradient id="healthAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#e5b54f" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#e5b54f" stopOpacity="0.01" />
            </linearGradient>
          </defs>

          {yTicks.map((t) => {
            const y = yFor(t);
            const isExcellent = t === 75;
            const isGood = t === 50;
            const strokeColor = isExcellent
              ? 'rgba(46, 196, 134, 0.24)'
              : isGood
                ? 'rgba(229, 181, 79, 0.24)'
                : t === 0
                  ? 'rgba(255,255,255,0.08)'
                  : 'rgba(255,255,255,0.06)';
            const dashArray = isExcellent || isGood ? '4 4' : t === 0 ? undefined : '3 4';
            return (
              <g key={t}>
                <line
                  x1={PAD_LEFT}
                  x2={WIDTH - PAD_RIGHT}
                  y1={y}
                  y2={y}
                  stroke={strokeColor}
                  strokeDasharray={dashArray}
                />
                <text
                  x={PAD_LEFT - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="var(--text-muted)"
                  fontSize="10.5"
                  fontFamily="var(--font-mono)"
                >
                  {t}
                </text>
                {isExcellent && (
                  <text
                    x={WIDTH - PAD_RIGHT + 6}
                    y={y + 3}
                    textAnchor="start"
                    fill="rgba(46, 196, 134, 0.72)"
                    fontSize="9"
                  >
                    Excelente
                  </text>
                )}
                {isGood && (
                  <text
                    x={WIDTH - PAD_RIGHT + 6}
                    y={y + 3}
                    textAnchor="start"
                    fill="rgba(229, 181, 79, 0.72)"
                    fontSize="9"
                  >
                    Bom
                  </text>
                )}
              </g>
            );
          })}

          <path d={healthArea} fill="url(#healthAreaGrad)" />

          {series.map((w, i) => {
            if (i === 0) return null;
            const prev = series[i - 1];
            const isDashed = prev.isPartial || w.isPartial;
            return (
              <g key={`seg-${w.weekIso}`}>
                <line
                  x1={xFor(i - 1)}
                  y1={yFor(prev.activeMembersWeekPct)}
                  x2={xFor(i)}
                  y2={yFor(w.activeMembersWeekPct)}
                  stroke="#2ec486"
                  strokeWidth="2.2"
                  strokeDasharray={isDashed ? '4 4' : undefined}
                />
                <line
                  x1={xFor(i - 1)}
                  y1={yFor(prev.avgHealthScoreWeek)}
                  x2={xFor(i)}
                  y2={yFor(w.avgHealthScoreWeek)}
                  stroke="#e5b54f"
                  strokeWidth="2.4"
                  strokeDasharray={isDashed ? '4 4' : undefined}
                />
              </g>
            );
          })}

          {activeHover && hoverIdx !== null && (
            <line
              x1={xFor(hoverIdx)}
              x2={xFor(hoverIdx)}
              y1={PAD_TOP}
              y2={PAD_TOP + INNER_H}
              stroke="rgba(242,201,107,0.35)"
              strokeDasharray="3 3"
            />
          )}

          {series.map((w, i) => {
            const x = xFor(i);
            const showLabel =
              i === lastIdx || (i % labelStep === 0 && lastX - x >= minGapToLast);
            const isHovered = hoverIdx === i;
            return (
              <g key={w.weekIso}>
                <circle
                  cx={x}
                  cy={yFor(w.activeMembersWeekPct)}
                  r={isHovered ? 5.5 : w.isPartial ? 4 : 3}
                  fill={w.isPartial ? '#0b0e14' : '#2ec486'}
                  stroke="#2ec486"
                  strokeWidth={w.isPartial || isHovered ? 2 : 0}
                />
                <circle
                  cx={x}
                  cy={yFor(w.avgHealthScoreWeek)}
                  r={isHovered ? 5.5 : w.isPartial ? 4 : 3.2}
                  fill={w.isPartial ? '#0b0e14' : '#e5b54f'}
                  stroke="#e5b54f"
                  strokeWidth={w.isPartial || isHovered ? 2 : 0}
                />
                {showLabel && (
                  <text
                    x={x}
                    y={HEIGHT - 16}
                    textAnchor="middle"
                    fill={w.isPartial ? '#f0a457' : 'var(--text-muted)'}
                    fontSize="10"
                    fontFamily="var(--font-mono)"
                  >
                    {w.shortLabel}
                    {w.isPartial ? '*' : ''}
                  </text>
                )}
                <rect
                  x={x - INNER_W / Math.max(series.length * 2, 1)}
                  y={PAD_TOP}
                  width={INNER_W / Math.max(series.length, 1)}
                  height={INNER_H + 22}
                  fill="transparent"
                  style={{ cursor: 'crosshair' }}
                  onMouseEnter={() => setHoverIdx(i)}
                  onFocus={() => setHoverIdx(i)}
                  onBlur={() => setHoverIdx(null)}
                  tabIndex={0}
                  aria-label={`${formatWeekLabel(w.weekIso)}: Health Score ${formatDecimal(w.avgHealthScoreWeek)}, ${formatPct(w.activeMembersWeekPct)} ativos`}
                />
              </g>
            );
          })}
          {/* fallback invisible path keeps aria bounds tidy */}
          <path d={activePath} fill="none" stroke="none" />
        </svg>

        {activeHover && (
          <div
            className="chart-tooltip"
            style={{
              top: 52,
              left: hoverXPct > 62 ? undefined : `calc(${Math.max(8, hoverXPct)}% + 12px)`,
              right: hoverXPct > 62 ? `calc(${Math.max(8, 100 - hoverXPct)}% + 12px)` : undefined,
            }}
          >
            <div className="chart-tooltip-title">
              {formatWeekLabel(activeHover.weekIso)} ({formatShortDateBR(activeHover.weekStart)}–
              {formatShortDateBR(activeHover.weekEnd)})
            </div>
            <div className="chart-tooltip-row">
              <span>Health Score médio</span>
              <strong className="text-gold">{formatDecimal(activeHover.avgHealthScoreWeek)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>% Ativos</span>
              <strong className="text-emerald">
                {formatPct(activeHover.activeMembersWeekPct)}
              </strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Ativos / Presentes</span>
              <strong>
                {activeHover.activeMembersWeek}/{activeHover.totalMembersWeek}
              </strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Meta de doações</span>
              <strong>{formatInt(activeHover.donationGoalWeek)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Limiar ativo</span>
              <strong>≥ {formatInt(activeHover.donationActiveThresholdWeek)}</strong>
            </div>
            {activeHover.isPartial && (
              <div className="chart-tooltip-note">
                {activeHover.isInProgress
                  ? `Semana em andamento (${activeHover.daysCollected} dia coletado)`
                  : `Semana parcial (${activeHover.daysCollected} dias coletados)`}
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
