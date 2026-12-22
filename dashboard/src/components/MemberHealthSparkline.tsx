import { useState } from 'react';
import type { WeeklyRecord } from '../types/dashboard';
import {
  formatDecimal,
  formatInt,
  formatShortDateBR,
  formatWeekLabel,
  formatWeekShort,
} from '../utils/format';

interface MemberHealthSparklineProps {
  history: WeeklyRecord[];
}

const WIDTH = 490;
const HEIGHT = 148;
const PAD_LEFT = 32;
const PAD_RIGHT = 14;
const PAD_TOP = 14;
const PAD_BOTTOM = 28;
const INNER_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const INNER_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

export function MemberHealthSparkline({ history }: MemberHealthSparklineProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (history.length === 0) {
    return (
      <div className="profile-stat">
        <span className="profile-stat-label">Sem histórico semanal registrado.</span>
      </div>
    );
  }

  const xFor = (idx: number) =>
    history.length === 1 ? PAD_LEFT + INNER_W / 2 : PAD_LEFT + (idx / (history.length - 1)) * INNER_W;
  const yFor = (score: number) =>
    PAD_TOP + INNER_H - (Math.max(0, Math.min(100, score)) / 100) * INNER_H;

  const linePath = history
    .map((h, i) => `${i === 0 ? 'M' : 'L'} ${xFor(i).toFixed(1)} ${yFor(h.health_score).toFixed(1)}`)
    .join(' ');
  const areaPath = `${linePath} L ${xFor(history.length - 1).toFixed(1)} ${(PAD_TOP + INNER_H).toFixed(1)} L ${xFor(0).toFixed(1)} ${(PAD_TOP + INNER_H).toFixed(1)} Z`;
  const active = hoverIdx !== null && history[hoverIdx] ? history[hoverIdx] : history[history.length - 1];
  const step = history.length > 10 ? 2 : 1;

  return (
    <div
      style={{
        background: 'var(--bg-surface)',
        border: '1px solid var(--border-subtle)',
        borderRadius: 'var(--radius-sm)',
        padding: '10px 12px 12px',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: 8,
          marginBottom: 8,
          fontSize: '0.76rem',
          color: 'var(--text-secondary)',
        }}
      >
        <span>
          <strong className="mono text-gold">{formatWeekLabel(active.week_iso)}</strong> (
          {formatShortDateBR(active.week_start)}–{formatShortDateBR(active.week_end)})
        </span>
        <span className="mono">
          Health Score <strong className="text-gold">{formatDecimal(active.health_score)}</strong> • Doa{' '}
          <strong>{formatInt(active.donations)}</strong> • Guerra{' '}
          <strong>
            {active.war_attacks}/{active.war_attacks_possible}
          </strong>
        </span>
      </div>

      <svg
        className="chart-svg"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Evolução semanal do Health Score do jogador"
        onMouseLeave={() => setHoverIdx(null)}
      >
        <defs>
          <linearGradient id="memberSparkGrad" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#e5b54f" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#e5b54f" stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0, 50, 100].map((t) => (
          <g key={t}>
            <line
              x1={PAD_LEFT}
              x2={WIDTH - PAD_RIGHT}
              y1={yFor(t)}
              y2={yFor(t)}
              stroke="rgba(255,255,255,0.06)"
              strokeDasharray={t === 0 ? undefined : '3 3'}
            />
            <text
              x={PAD_LEFT - 6}
              y={yFor(t) + 3.5}
              textAnchor="end"
              fill="#76849c"
              fontSize="9.5"
              fontFamily="var(--font-mono)"
            >
              {t}
            </text>
          </g>
        ))}

        {history.length > 1 && <path d={areaPath} fill="url(#memberSparkGrad)" />}
        {history.length > 1 && <path d={linePath} fill="none" stroke="#e5b54f" strokeWidth="2.2" />}

        {history.map((h, i) => {
          const x = xFor(i);
          const y = yFor(h.health_score);
          const isSelected = active.week_iso === h.week_iso;
          const showLbl = i % step === 0 || i === history.length - 1;
          return (
            <g key={h.week_iso}>
              <circle
                cx={x}
                cy={y}
                r={isSelected ? 4.8 : 2.8}
                fill={h.active_overall === 1 ? '#2ec486' : '#e5535b'}
                stroke="#0f141e"
                strokeWidth="1.2"
              />
              {showLbl && (
                <text
                  x={x}
                  y={HEIGHT - 8}
                  textAnchor="middle"
                  fill="#76849c"
                  fontSize="9.5"
                  fontFamily="var(--font-mono)"
                >
                  {formatWeekShort(h.week_iso)}
                </text>
              )}
              <rect
                x={x - INNER_W / Math.max(history.length * 2, 1)}
                y={PAD_TOP}
                width={Math.max(10, INNER_W / Math.max(history.length, 1))}
                height={INNER_H + 18}
                fill="transparent"
                style={{ cursor: 'pointer' }}
                onMouseEnter={() => setHoverIdx(i)}
                onClick={() => setHoverIdx(i)}
              />
            </g>
          );
        })}
      </svg>
    </div>
  );
}
