import { HelpCircle } from 'lucide-react';
import type { ReactNode } from 'react';

export type KpiTone = 'default' | 'gold' | 'emerald' | 'amber' | 'crimson' | 'steel';

interface KpiCardProps {
  id: string;
  label: string;
  value: string;
  unit?: string;
  sub?: ReactNode;
  tone?: KpiTone;
  accentTone?: KpiTone;
  icon?: ReactNode;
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
  accentTone,
  icon,
  compact = false,
  onInfoClick,
  infoLabel = 'Ver detalhes do indicador',
}: KpiCardProps) {
  const cardTone = accentTone ?? tone;
  const cardClass = [
    'kpi-card',
    cardTone !== 'default' ? `card-tone-${cardTone}` : '',
  ]
    .filter(Boolean)
    .join(' ');
  const valueClass = [
    'kpi-value',
    compact ? 'compact' : '',
    tone !== 'default' ? `tone-${tone}` : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <article className={cardClass} id={id}>
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        {onInfoClick ? (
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
        ) : (
          icon && (
            <span className="kpi-icon" aria-hidden="true">
              {icon}
            </span>
          )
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
