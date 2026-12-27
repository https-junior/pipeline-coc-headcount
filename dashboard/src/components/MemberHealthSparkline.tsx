import { useEffect, useMemo, useState } from 'react';
import type { WeekMeta, WeeklyRecord } from '../types/dashboard';
import {
  formatDecimal,
  formatInt,
  formatShortDateBR,
  formatWeekLabel,
  formatWeekShort,
  getScoreColor,
} from '../utils/format';

interface MemberHealthSparklineProps {
  history: WeeklyRecord[];
  weekMetas: WeekMeta[];
}

const WIDTH = 490;
const HEIGHT = 148;
const PAD_LEFT = 32;
const PAD_RIGHT = 18;
const PAD_TOP = 14;
const PAD_BOTTOM = 28;
const INNER_W = WIDTH - PAD_LEFT - PAD_RIGHT;
const INNER_H = HEIGHT - PAD_TOP - PAD_BOTTOM;

export function MemberHealthSparkline({ history, weekMetas }: MemberHealthSparklineProps) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  useEffect(() => {
    setHoverIdx(null);
  }, [history]);

  const weekMetaMap = useMemo(
    () => new Map(weekMetas.map((w) => [w.weekIso, w])),
    [weekMetas],
  );

  const defaultIdx = useMemo(() => {
    for (let i = history.length - 1; i >= 0; i -= 1) {
      if (!weekMetaMap.get(history[i].week_iso)?.isPartial) {
        return i;
      }
    }
    return Math.max(0, history.length - 1);
  }, [history, weekMetaMap]);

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

  const selectedIdx = hoverIdx !== null && history[hoverIdx] ? hoverIdx : defaultIdx;
  const active = history[selectedIdx];
  const activeMeta = weekMetaMap.get(active.week_iso);
  const activeIsPartial = activeMeta?.isPartial ?? false;
  const step = history.length > 10 ? 2 : 1;
  const lastIdx = history.length - 1;
  const lastX = xFor(lastIdx);
  const minGapToLast = step > 1 ? Math.max(36, (INNER_W / Math.max(1, lastIdx)) * 1.4) : 30;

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
        <span className="sparkline-header-week">
          <strong className="mono text-gold">{formatWeekLabel(active.week_iso)}</strong> (
          {formatShortDateBR(active.week_start)}–{formatShortDateBR(active.week_end)})
          {activeIsPartial && (
            <span
              className="badge badge-amber sparkline-partial-badge"
              title={
                activeMeta
                  ? `${activeMeta.daysCollected}/7 ${activeMeta.daysCollected === 1 ? 'dia coletado' : 'dias coletados'}`
                  : 'Semana parcial'
              }
            >
              parcial
            </span>
          )}
        </span>
        <span className="mono">
          Health Score{' '}
          <strong style={{ color: getScoreColor(active.health_score) }}>
            {formatDecimal(active.health_score)}
          </strong>{' '}
          • Doa{' '}
          <strong>
            {formatInt(active.donations)}/{formatInt(active.donation_goal_week)}
          </strong> • Guerra{' '}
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
              fill="var(--text-muted)"
              fontSize="9.5"
              fontFamily="var(--font-mono)"
            >
              {t}
            </text>
          </g>
        ))}

        {history.length > 1 && <path d={areaPath} fill="url(#memberSparkGrad)" />}

        <line
          x1={xFor(selectedIdx)}
          x2={xFor(selectedIdx)}
          y1={PAD_TOP}
          y2={PAD_TOP + INNER_H}
          stroke="rgba(242,201,107,0.28)"
          strokeDasharray="3 3"
        />

        {history.map((h, i) => {
          if (i === 0) return null;
          const prev = history[i - 1];
          const isDashed =
            (weekMetaMap.get(prev.week_iso)?.isPartial ?? false) ||
            (weekMetaMap.get(h.week_iso)?.isPartial ?? false);
          return (
            <line
              key={`seg-${h.week_iso}`}
              x1={xFor(i - 1)}
              y1={yFor(prev.health_score)}
              x2={xFor(i)}
              y2={yFor(h.health_score)}
              stroke="#e5b54f"
              strokeWidth="2.2"
              strokeDasharray={isDashed ? '4 4' : undefined}
            />
          );
        })}

        {history.map((h, i) => {
          const x = xFor(i);
          const y = yFor(h.health_score);
          const isPartial = weekMetaMap.get(h.week_iso)?.isPartial ?? false;
          const isSelected = selectedIdx === i;
          const showLbl = i === lastIdx || (i % step === 0 && lastX - x >= minGapToLast);
          return (
            <g key={h.week_iso}>
              <circle
                cx={x}
                cy={y}
                r={isPartial ? (isSelected ? 5 : 3.8) : isSelected ? 4.8 : 2.8}
                fill={
                  isPartial
                    ? '#0f141e'
                    : h.active_overall === 1
                      ? '#2ec486'
                      : '#e5535b'
                }
                stroke={
                  isPartial
                    ? '#f0a457'
                    : isSelected
                      ? '#f2c96b'
                      : '#0f141e'
                }
                strokeWidth={isPartial ? (isSelected ? 2.2 : 1.8) : isSelected ? 1.8 : 1.2}
              />
              {showLbl && (
                <text
                  x={x}
                  y={HEIGHT - 8}
                  textAnchor="middle"
                  fill={isPartial ? '#f0a457' : 'var(--text-muted)'}
                  fontSize="9.5"
                  fontFamily="var(--font-mono)"
                >
                  {formatWeekShort(h.week_iso)}
                  {isPartial ? '*' : ''}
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
