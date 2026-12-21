import { useState } from 'react';
import type { DonationSeason } from '../types/dashboard';
import { formatInt, formatRatio, formatSeasonLabel, formatShortDateBR } from '../utils/format';

interface SeasonComparisonChartProps {
  seasons: DonationSeason[];
  selectedSeason: string;
  onSelectSeason: (season: string) => void;
}

const WIDTH = 680;
const HEIGHT = 230;
const PAD_LEFT = 54;
const PAD_RIGHT = 20;
const PAD_TOP = 18;
const PAD_BOTTOM = 44;
const INNER_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const INNER_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

export function SeasonComparisonChart({
  seasons,
  selectedSeason,
  onSelectSeason,
}: SeasonComparisonChartProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (seasons.length === 0) return null;

  const maxVal = Math.max(
    1000,
    ...seasons.map((s) => Math.max(s.total_donations, s.total_received)),
  );
  const slotW = INNER_W / seasons.length;
  const barW = Math.min(34, Math.max(12, slotW * 0.28));
  const yFor = (val: number) => PAD_TOP + INNER_H - (val / maxVal) * INNER_H;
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
          className="chart-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Comparativo de doações e recebidas por temporada"
          onMouseLeave={() => setHoverIdx(null)}
        >
          {ticks.map((t) => {
            const y = yFor(t);
            return (
              <g key={`don-tick-${t}`}>
                <line
                  x1={PAD_LEFT}
                  x2={WIDTH - PAD_RIGHT}
                  y1={y}
                  y2={y}
                  stroke="rgba(255,255,255,0.06)"
                  strokeDasharray={t === 0 ? undefined : '3 4'}
                />
                <text
                  x={PAD_LEFT - 8}
                  y={y + 4}
                  textAnchor="end"
                  fill="#76849c"
                  fontSize="10"
                  fontFamily="var(--font-mono)"
                >
                  {formatInt(t)}
                </text>
              </g>
            );
          })}

          {seasons.map((s, idx) => {
            const cx = PAD_LEFT + idx * slotW + slotW / 2;
            const isAllSelected = selectedSeason === 'ALL';
            const isSelected = s.season === selectedSeason;
            const isHovered = hoverIdx === idx;
            const donY = yFor(s.total_donations);
            const recY = yFor(s.total_received);
            const donH = Math.max(2, PAD_TOP + INNER_H - donY);
            const recH = Math.max(2, PAD_TOP + INNER_H - recY);
            const opacity = isAllSelected || isSelected || isHovered ? 1 : 0.48;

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
                  x={cx - slotW * 0.44}
                  y={PAD_TOP - 4}
                  width={slotW * 0.88}
                  height={INNER_H + 34}
                  rx="8"
                  fill={isSelected ? 'rgba(229,181,79,0.08)' : isHovered ? 'rgba(255,255,255,0.03)' : 'transparent'}
                />
                <rect
                  x={cx - barW - 3}
                  y={donY}
                  width={barW}
                  height={donH}
                  rx="4"
                  fill="#e5b54f"
                  opacity={opacity}
                />
                <rect
                  x={cx + 3}
                  y={recY}
                  width={barW}
                  height={recH}
                  rx="4"
                  fill="#58a6ff"
                  opacity={opacity}
                />
                <text
                  x={cx}
                  y={HEIGHT - 20}
                  textAnchor="middle"
                  fill={isSelected ? '#f2c96b' : '#a4b0c3'}
                  fontSize="11"
                  fontWeight={isSelected ? 700 : 500}
                  fontFamily="var(--font-mono)"
                >
                  {s.season}
                </text>
                <text
                  x={cx}
                  y={HEIGHT - 6}
                  textAnchor="middle"
                  fill="#76849c"
                  fontSize="9.5"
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
