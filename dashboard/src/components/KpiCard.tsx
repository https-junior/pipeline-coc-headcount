import { HelpCircle } from 'lucide-react';
import type { ReactNode } from 'react';

interface KpiCardProps {
  id: string;
  label: string;
  value: string;
  unit?: string;
  sub?: ReactNode;
  tone?: 'default' | 'gold' | 'emerald' | 'amber' | 'crimson';
  compact?: boolean;
  onInfoClick?: () => void;
  infoLabel?: string;
}

export function KpiCard({
  id,
  label,
  value,
  unit,
  sub,
  tone = 'default',
  compact = false,
  onInfoClick,
  infoLabel = 'Ver detalhes do indicador',
}: KpiCardProps) {
  const valueClass = [
    'kpi-value',
    compact ? 'compact' : '',
    tone !== 'default' ? `tone-${tone}` : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <article className="kpi-card" id={id}>
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        {onInfoClick && (
          <button
            type="button"
            id={`${id}-info-btn`}
            className="kpi-info-btn"
            onClick={onInfoClick}
            aria-label={infoLabel}
            title={infoLabel}
          >
            <HelpCircle size={13} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="kpi-value-row">
        <span className={valueClass}>{value}</span>
        {unit && <span className="kpi-unit">{unit}</span>}
      </div>
      {sub && <div className="kpi-sub">{sub}</div>}
    </article>
  );
}
