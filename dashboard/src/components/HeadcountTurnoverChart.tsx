import { useEffect, useMemo, useState } from 'react';
import type { HistoryPoint, WeekMeta } from '../types/dashboard';
import { buildHeadcountSeries } from '../utils/analytics';
import { formatDecimal, formatInt, formatPct, formatWeekLabel } from '../utils/format';

interface HeadcountTurnoverChartProps {
  historySeries: HistoryPoint[];
  weekMetas: WeekMeta[];
  hidePartialWeeks: boolean;
}

const WIDTH = 640;
const HEIGHT = 260;
const PAD_LEFT = 42;
const PAD_RIGHT = 38;
const PAD_TOP = 18;
const PAD_BOTTOM = 42;
const INNER_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const INNER_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

export function HeadcountTurnoverChart({
  historySeries,
  weekMetas,
  hidePartialWeeks,
}: HeadcountTurnoverChartProps) {
  const [mode, setMode] = useState<'weekly' | 'daily'>('weekly');
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  useEffect(() => {
    setHoverIdx(null);
  }, [hidePartialWeeks, mode]);

  const partialWeekSet = useMemo(
    () => new Set(weekMetas.filter((w) => w.isPartial).map((w) => w.weekIso)),
    [weekMetas],
  );

  const points = useMemo(() => {
    const raw = buildHeadcountSeries(historySeries, mode, weekMetas);
    return mode === 'weekly' && hidePartialWeeks ? raw.filter((p) => !p.isPartial) : raw;
  }, [historySeries, mode, weekMetas, hidePartialWeeks]);

  const totals = useMemo(() => {
    const scopedHistory =
      mode === 'weekly' && hidePartialWeeks
        ? historySeries.filter((p) => !partialWeekSet.has(p.week_iso))
        : historySeries;
    let joins = 0;
    let leaves = 0;
    let headSum = 0;
    for (const p of scopedHistory) {
      joins += p.joins;
      leaves += p.leaves;
      headSum += p.headcount;
    }
    return {
      joins,
      leaves,
      avgHeadcount: scopedHistory.length > 0 ? headSum / scopedHistory.length : 0,
    };
  }, [historySeries, mode, hidePartialWeeks, partialWeekSet]);

  if (points.length === 0) {
    return (
      <div className="panel">
        <div className="panel-body empty-state">
          <p>Sem histórico de membros disponível.</p>
        </div>
      </div>
    );
  }

  const headMin = Math.max(0, Math.min(...points.map((p) => p.headcount)) - 4);
  const headMax = Math.max(52, Math.max(...points.map((p) => p.headcount)) + 3);
  const maxFlow = Math.max(5, ...points.map((p) => Math.max(p.joins, p.leaves)));

  const xFor = (idx: number) =>
    points.length === 1 ? PAD_LEFT + INNER_W / 2 : PAD_LEFT + (idx / (points.length - 1)) * INNER_W;
  const yHead = (val: number) =>
    PAD_TOP + INNER_H * 0.56 - ((val - headMin) / Math.max(1, headMax - headMin)) * (INNER_H * 0.5);

  const zeroFlowY = PAD_TOP + INNER_H * 0.8;
  const maxBarH = INNER_H * 0.19;
  const topFlowY = zeroFlowY - maxBarH;
  const bottomFlowY = zeroFlowY + maxBarH;
  const barW = Math.max(2, Math.min(12, INNER_W / Math.max(points.length * 1.8, 1)));

  const headPath = points
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${xFor(i).toFixed(1)} ${yHead(p.headcount).toFixed(1)}`)
    .join(' ');

  const labelStep = mode === 'daily' ? Math.ceil(points.length / 8) : points.length > 12 ? 2 : 1;
  const lastIdx = points.length - 1;
  const lastX = xFor(lastIdx);
  const minGapToLast =
    mode === 'daily'
      ? 46
      : labelStep > 1
        ? Math.max(40, (INNER_W / Math.max(1, lastIdx)) * 1.4)
        : 34;
  const activeHover = hoverIdx !== null && points[hoverIdx] ? points[hoverIdx] : null;
  const hoverXPct = hoverIdx !== null ? (xFor(hoverIdx) / WIDTH) * 100 : 50;

  return (
    <article className="panel" id="chart-headcount-turnover">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Total de Membros &amp; Rotatividade dos Membros</h2>
          <p className="panel-subtitle">
            Membros no clã (linha) e entradas/saídas acumuladas ({mode === 'weekly' ? 'semanal' : 'diário'})
          </p>
        </div>
        <div className="panel-actions">
          <div className="segmented" role="group" aria-label="Granularidade do total de membros">
            <button
              type="button"
              id="btn-hc-mode-weekly"
              className="segmented-btn"
              aria-pressed={mode === 'weekly'}
              onClick={() => {
                setMode('weekly');
                setHoverIdx(null);
              }}
            >
              Semanal
            </button>
            <button
              type="button"
              id="btn-hc-mode-daily"
              className="segmented-btn"
              aria-pressed={mode === 'daily'}
              onClick={() => {
                setMode('daily');
                setHoverIdx(null);
              }}
            >
              Diário
            </button>
          </div>
        </div>
      </div>

      <div className="chart-wrap">
        <div className="chart-legend">
          <span className="legend-item">
            <span className="legend-dot" style={{ background: 'var(--steel)' }} />
            Total de Membros
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: 'var(--emerald)' }} />
            Entradas
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: 'var(--crimson)' }} />
            Saídas
          </span>
        </div>

        <svg
          className="chart-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Gráfico de evolução do total de membros, entradas e saídas"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {[headMin, Math.round((headMin + headMax) / 2), headMax].map((tick) => {
            const y = yHead(tick);
            return (
              <g key={`hc-tick-${tick}`}>
                <line
                  x1={PAD_LEFT}
                  x2={WIDTH - PAD_RIGHT}
                  y1={y}
                  y2={y}
                  stroke="rgba(255,255,255,0.06)"
                  strokeDasharray="3 4"
                />
                <text
                  x={PAD_LEFT - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="var(--text-muted)"
                  fontSize="10.5"
                  fontFamily="var(--font-mono)"
                >
                  {Math.round(tick)}
                </text>
              </g>
            );
          })}

          <line
            x1={PAD_LEFT}
            x2={WIDTH - PAD_RIGHT}
            y1={topFlowY}
            y2={topFlowY}
            stroke="rgba(255,255,255,0.04)"
            strokeDasharray="2 4"
          />
          <line
            x1={PAD_LEFT}
            x2={WIDTH - PAD_RIGHT}
            y1={zeroFlowY}
            y2={zeroFlowY}
            stroke="rgba(255,255,255,0.14)"
          />
          <line
            x1={PAD_LEFT}
            x2={WIDTH - PAD_RIGHT}
            y1={bottomFlowY}
            y2={bottomFlowY}
            stroke="rgba(255,255,255,0.04)"
            strokeDasharray="2 4"
          />
          <text
            x={WIDTH - PAD_RIGHT + 6}
            y={topFlowY + 3}
            textAnchor="start"
            fill="rgba(46, 196, 134, 0.78)"
            fontSize="9.5"
            fontFamily="var(--font-mono)"
          >
            +{maxFlow}
          </text>
          <text
            x={WIDTH - PAD_RIGHT + 6}
            y={zeroFlowY + 3}
            textAnchor="start"
            fill="var(--text-muted)"
            fontSize="9.5"
            fontFamily="var(--font-mono)"
          >
            ±0
          </text>
          <text
            x={WIDTH - PAD_RIGHT + 6}
            y={bottomFlowY + 3}
            textAnchor="start"
            fill="rgba(229, 83, 91, 0.78)"
            fontSize="9.5"
            fontFamily="var(--font-mono)"
          >
            -{maxFlow}
          </text>

          {points.map((p, i) => {
            const x = xFor(i);
            const jH = p.joins > 0 ? Math.max(2, (p.joins / maxFlow) * maxBarH) : 0;
            const lH = p.leaves > 0 ? Math.max(2, (p.leaves / maxFlow) * maxBarH) : 0;
            const showLabel =
              i === lastIdx || (i % labelStep === 0 && lastX - x >= minGapToLast);
            const barOpacity = hoverIdx === null ? 0.72 : hoverIdx === i ? 0.95 : 0.3;
            return (
              <g key={p.key}>
                {jH > 0 && (
                  <rect
                    x={x - barW / 2}
                    y={zeroFlowY - jH}
                    width={barW}
                    height={jH}
                    rx="1.5"
                    fill="#2ec486"
                    opacity={barOpacity}
                  />
                )}
                {lH > 0 && (
                  <rect
                    x={x - barW / 2}
                    y={zeroFlowY}
                    width={barW}
                    height={lH}
                    rx="1.5"
                    fill="#e5535b"
                    opacity={barOpacity}
                  />
                )}
                {showLabel && (
                  <text
                    x={x}
                    y={HEIGHT - 12}
                    textAnchor="middle"
                    fill="var(--text-muted)"
                    fontSize="10"
                    fontFamily="var(--font-mono)"
                  >
                    {p.label}
                  </text>
                )}
              </g>
            );
          })}

          <path d={headPath} fill="none" stroke="#58a6ff" strokeWidth="2.3" />

          {activeHover && hoverIdx !== null && (
            <line
              x1={xFor(hoverIdx)}
              x2={xFor(hoverIdx)}
              y1={PAD_TOP}
              y2={PAD_TOP + INNER_H}
              stroke="rgba(88,166,255,0.4)"
              strokeDasharray="3 3"
            />
          )}

          {points.map((p, i) => {
            const x = xFor(i);
            const isHovered = hoverIdx === i;
            return (
              <g key={`pt-${p.key}`}>
                {(mode === 'weekly' || isHovered) && (
                  <circle
                    cx={x}
                    cy={yHead(p.headcount)}
                    r={isHovered ? 5 : 2.8}
                    fill="#58a6ff"
                    stroke="#0b0e14"
                    strokeWidth="1.2"
                  />
                )}
                <rect
                  x={x - INNER_W / Math.max(points.length * 2, 1)}
                  y={PAD_TOP}
                  width={Math.max(4, INNER_W / Math.max(points.length, 1))}
                  height={INNER_H + 20}
                  fill="transparent"
                  style={{ cursor: 'crosshair' }}
                  onMouseEnter={() => setHoverIdx(i)}
                  onFocus={() => setHoverIdx(i)}
                  onBlur={() => setHoverIdx(null)}
                />
              </g>
            );
          })}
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
              {mode === 'weekly' ? formatWeekLabel(activeHover.key) : activeHover.key}
            </div>
            <div className="chart-tooltip-row">
              <span>Total de Membros</span>
              <strong style={{ color: 'var(--steel)' }}>{activeHover.headcount}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Entradas</span>
              <strong className="text-emerald">+{activeHover.joins}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Saídas</span>
              <strong className="text-crimson">-{activeHover.leaves}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Rotatividade média</span>
              <strong>{formatPct(activeHover.turnoverPct, 2)}</strong>
            </div>
          </div>
        )}

        <div className="chart-footer-stats">
          <span>
            Média de membros: <strong>{formatDecimal(totals.avgHeadcount, 1)}</strong>
          </span>
          <span>
            Total entradas: <strong className="text-emerald">+{formatInt(totals.joins)}</strong>
          </span>
          <span>
            Total saídas: <strong className="text-crimson">-{formatInt(totals.leaves)}</strong>
          </span>
        </div>
      </div>
    </article>
  );
}
