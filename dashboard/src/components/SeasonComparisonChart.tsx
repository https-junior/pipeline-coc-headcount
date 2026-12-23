import { useEffect, useState } from 'react';
import type { DonationSeason } from '../types/dashboard';
import {
  formatCompactNumber,
  formatInt,
  formatRatio,
  formatSeasonLabel,
  formatShortDateBR,
} from '../utils/format';

interface SeasonComparisonChartProps {
  seasons: DonationSeason[];
  selectedSeason: string;
  onSelectSeason: (season: string) => void;
}

function getIsCompact(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia('(max-width: 639px)').matches;
}

export function SeasonComparisonChart({
  seasons,
  selectedSeason,
  onSelectSeason,
}: SeasonComparisonChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [isCompact, setIsCompact] = useState<boolean>(getIsCompact);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(max-width: 639px)');
    const onChange = (e: MediaQueryListEvent) => setIsCompact(e.matches);
    setIsCompact(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  if (seasons.length === 0) return null;

  const width = isCompact ? 380 : 1040;
  const height = isCompact ? 236 : 240;
  const padLeft = isCompact ? 44 : 60;
  const padRight = isCompact ? 8 : 24;
  const padTop = 26;
  const padBottom = isCompact ? 42 : 44;
  const innerW = width - padLeft - padRight;
  const innerH = height - padTop - padBottom;

  const maxVal = Math.max(
    1000,
    ...seasons.map((s) => Math.max(s.total_donations, s.total_received)),
  );
  const slotW = innerW / seasons.length;
  const barGap = isCompact ? 4 : 10;
  const barW = isCompact
    ? Math.min(18, Math.max(9, slotW * 0.27))
    : Math.min(28, Math.max(14, slotW * 0.24));
  const highlightW = isCompact
    ? slotW * 0.92
    : Math.min(slotW * 0.86, Math.max(122, barW * 2 + barGap + 48));
  const yFor = (val: number) => padTop + innerH - (val / maxVal) * innerH;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((r) => Math.round((maxVal * r) / 100) * 100);
  const hovered = hoverIdx !== null && seasons[hoverIdx] ? seasons[hoverIdx] : null;

  return (
    <article className="panel" id="chart-donation-seasons">
      <div className="panel-header">
        <div>
          <h2 className="panel-title">Comparativo entre Temporadas (Total Geral do Clã)</h2>
          <p className="panel-subtitle">
            Clique em uma temporada para atualizar os KPIs e o ranking abaixo
          </p>
        </div>
      </div>

      <div className="chart-wrap">
        <div className="chart-legend">
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: 'var(--gold)' }} />
            Doações
          </span>
          <span className="legend-item">
            <span className="legend-swatch" style={{ background: 'var(--steel)' }} />
            Recebidas
          </span>
        </div>

        <svg
          className="chart-svg chart-svg-seasons"
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label="Comparativo de doações e recebidas por temporada"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {ticks.map((t, tickIdx) => {
            const y = yFor(t);
            return (
              <g key={`don-tick-${tickIdx}-${t}`}>
                <line
                  x1={padLeft}
                  x2={width - padRight}
                  y1={y}
                  y2={y}
                  stroke="rgba(255,255,255,0.06)"
                  strokeDasharray={t === 0 ? undefined : '3 4'}
                />
                <text
                  x={padLeft - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="var(--text-muted)"
                  fontSize={isCompact ? 10 : 11}
                  fontFamily="var(--font-mono)"
                >
                  {isCompact ? formatCompactNumber(t) : formatInt(t)}
                </text>
              </g>
            );
          })}

          {seasons.map((s, idx) => {
            const cx = padLeft + idx * slotW + slotW / 2;
            const isAllSelected = selectedSeason === 'ALL';
            const isSelected = s.season === selectedSeason;
            const isHovered = hoverIdx === idx;
            const donY = yFor(s.total_donations);
            const recY = yFor(s.total_received);
            const donH = Math.max(2, padTop + innerH - donY);
            const recH = Math.max(2, padTop + innerH - recY);
            const opacity = isAllSelected || isSelected || isHovered ? 1 : 0.48;
            const donBarX = cx - barW - barGap / 2;
            const recBarX = cx + barGap / 2;

            return (
              <g
                key={s.season}
                role="button"
                tabIndex={0}
                aria-label={`Selecionar temporada ${s.season}: ${formatInt(s.total_donations)} doações`}
                style={{ cursor: 'pointer' }}
                onClick={() => onSelectSeason(s.season)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    onSelectSeason(s.season);
                  }
                }}
                onMouseEnter={() => setHoverIdx(idx)}
              >
                <rect
                  x={cx - highlightW / 2}
                  y={6}
                  width={highlightW}
                  height={height - 8}
                  rx={isCompact ? 8 : 10}
                  fill={
                    isSelected
                      ? 'rgba(229,181,79,0.06)'
                      : isHovered
                        ? 'rgba(255,255,255,0.025)'
                        : 'transparent'
                  }
                  stroke={
                    isSelected
                      ? 'rgba(229,181,79,0.38)'
                      : isHovered
                        ? 'rgba(255,255,255,0.08)'
                        : 'none'
                  }
                  strokeWidth={1}
                />
                <rect
                  x={donBarX}
                  y={donY}
                  width={barW}
                  height={donH}
                  rx={isCompact ? 3 : 4}
                  fill="#e5b54f"
                  opacity={opacity}
                />
                <rect
                  x={recBarX}
                  y={recY}
                  width={barW}
                  height={recH}
                  rx={isCompact ? 3 : 4}
                  fill="#58a6ff"
                  opacity={opacity}
                />
                {isSelected && (
                  <>
                    <text
                      x={isCompact ? cx - 2 : cx - barW / 2 - barGap / 2}
                      y={Math.max(isCompact ? 17 : 18, donY - (isCompact ? 6 : 7))}
                      textAnchor={isCompact ? 'end' : 'middle'}
                      fill="#f2c96b"
                      fontSize={isCompact ? 9.2 : 10.5}
                      fontWeight={700}
                      fontFamily="var(--font-mono)"
                    >
                      {formatCompactNumber(s.total_donations)}
                    </text>
                    <text
                      x={isCompact ? cx + 2 : cx + barW / 2 + barGap / 2}
                      y={Math.max(isCompact ? 17 : 18, recY - (isCompact ? 6 : 7))}
                      textAnchor={isCompact ? 'start' : 'middle'}
                      fill="#7eb8ff"
                      fontSize={isCompact ? 9.2 : 10.5}
                      fontWeight={600}
                      fontFamily="var(--font-mono)"
                    >
                      {formatCompactNumber(s.total_received)}
                    </text>
                  </>
                )}
                <text
                  x={cx}
                  y={height - 22}
                  textAnchor="middle"
                  fill={isSelected ? '#f2c96b' : '#a4b0c3'}
                  fontSize={isCompact ? 10.5 : 12}
                  fontWeight={isSelected ? 700 : 500}
                  fontFamily="var(--font-mono)"
                >
                  {s.season}
                </text>
                <text
                  x={cx}
                  y={height - 7}
                  textAnchor="middle"
                  fill="var(--text-muted)"
                  fontSize={isCompact ? 8.8 : 10.5}
                >
                  {formatShortDateBR(s.start_date)}–{formatShortDateBR(s.end_date)}
                </text>
              </g>
            );
          })}
        </svg>

        {hovered && (
          <div
            className="chart-tooltip"
            style={{
              top: 48,
              left: hoverIdx !== null && hoverIdx > seasons.length / 2 - 1 ? 16 : undefined,
              right: hoverIdx !== null && hoverIdx > seasons.length / 2 - 1 ? undefined : 16,
            }}
          >
            <div className="chart-tooltip-title">
              {formatSeasonLabel(hovered.season)} {hovered.is_current ? '• Atual' : ''}
            </div>
            <div className="chart-tooltip-row">
              <span>Doações</span>
              <strong className="text-gold">{formatInt(hovered.total_donations)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Recebidas</span>
              <strong style={{ color: 'var(--steel)' }}>{formatInt(hovered.total_received)}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Doadores ativos</span>
              <strong>{hovered.active_donors}</strong>
            </div>
            <div className="chart-tooltip-row">
              <span>Taxa</span>
              <strong>{formatRatio(hovered.total_donations, hovered.total_received)}</strong>
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
