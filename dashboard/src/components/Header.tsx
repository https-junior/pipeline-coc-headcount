import { Flame, Info, Shield, Trophy } from 'lucide-react';
import type { ClanSummary } from '../types/dashboard';
import { formatDateBR, formatDateTimeBR, formatInt } from '../utils/format';
import { ClanEmblemIcon } from './CocIcons';

interface HeaderProps {
  summary: ClanSummary;
  generatedAt: string;
  onOpenFormula: () => void;
}

export function Header({ summary, generatedAt, onOpenFormula }: HeaderProps) {
  return (
    <header className="site-header" id="site-header">
      <div className="container">
        <div className="header-inner">
          <div className="clan-identity">
            <div className="clan-emblem" aria-hidden="true">
              <ClanEmblemIcon size={36} />
            </div>
            <div className="clan-title-group">
              <div className="clan-name-row">
                <h1 className="clan-title">{summary.clan_name || 'Clã Clash of Clans'}</h1>
                <span className="clan-tag">{summary.clan_tag}</span>
              </div>
              <div className="clan-meta-strip">
                {summary.clan_level !== null && (
                  <span className="meta-chip">
                    <Shield size={13} className="text-gold" aria-hidden="true" />
                    Nível <strong className="mono">{summary.clan_level}</strong>
                  </span>
                )}
                {summary.war_league && (
                  <span className="meta-chip">
                    <Trophy size={13} className="text-gold" aria-hidden="true" />
                    {summary.war_league}
                  </span>
                )}
                <span className="meta-chip">
                  <Flame size={13} className="text-emerald" aria-hidden="true" />
                  Sequência de vitórias:{' '}
                  <strong className="mono">{formatInt(summary.war_win_streak ?? 0)}</strong>
                </span>
                {summary.clan_points !== null && (
                  <span className="meta-chip">
                    Pontos: <strong className="mono">{formatInt(summary.clan_points)}</strong>
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="header-actions">
            <div className="sync-meta">
              <span>
                Última coleta:{' '}
                <strong className="mono">{formatDateTimeBR(generatedAt)}</strong>
              </span>
              <span>
                Base histórica: {formatDateBR(summary.date_start)} – {formatDateBR(summary.date_end)}{' '}
                (<span className="mono">{summary.collected_days}</span> dias)
              </span>
            </div>
            <button
              type="button"
              id="btn-open-formula-header"
              className="btn-ghost"
              onClick={onOpenFormula}
            >
              <Info size={14} className="text-gold" aria-hidden="true" />
              Fórmula do Health Score
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
