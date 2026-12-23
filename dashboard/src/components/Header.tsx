import { Flame, Info, Shield, Trophy } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { ClanSummary } from '../types/dashboard';
import { formatDateBR, formatDateTimeBR, formatInt } from '../utils/format';
import { ClanEmblemIcon } from './CocIcons';

interface HeaderProps {
  summary: ClanSummary;
  generatedAt: string;
  onOpenFormula: () => void;
}

export function Header({ summary, generatedAt, onOpenFormula }: HeaderProps) {
  const badgeSrc = summary.clan_badge_path?.trim() || '';
  const [badgeLoaded, setBadgeLoaded] = useState(false);
  const [badgeFailed, setBadgeFailed] = useState(false);

  useEffect(() => {
    setBadgeLoaded(false);
    setBadgeFailed(false);
  }, [badgeSrc]);

  useEffect(() => {
    let link = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
    if (!link) {
      link = document.createElement('link');
      link.rel = 'icon';
      document.head.appendChild(link);
    }
    if (badgeLoaded && badgeSrc) {
      link.type = 'image/png';
      link.href = badgeSrc;
    } else {
      link.type = 'image/svg+xml';
      link.href = './favicon.svg';
    }
  }, [badgeLoaded, badgeSrc]);

  return (
    <header className="site-header" id="site-header">
      <div className="container">
        <div className="header-inner">
          <div className="clan-identity">
            <div className="clan-emblem" aria-hidden="true">
              {(!badgeSrc || badgeFailed || !badgeLoaded) && <ClanEmblemIcon size={36} />}
              {badgeSrc && !badgeFailed && (
                <img
                  src={badgeSrc}
                  alt=""
                  width={42}
                  height={42}
                  decoding="async"
                  className={`clan-badge-img${badgeLoaded ? ' is-loaded' : ''}`}
                  onLoad={() => setBadgeLoaded(true)}
                  onError={() => {
                    setBadgeLoaded(false);
                    setBadgeFailed(true);
                  }}
                />
              )}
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
                  <span
                    className="meta-chip"
                    title="Pontuação oficial de ranking do clã na Vila Principal (soma ponderada dos membros no jogo)"
                  >
                    Pontos do Clã: <strong className="mono">{formatInt(summary.clan_points)}</strong>
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="header-actions">
            <div className="sync-meta">
              <span>
                Última atualização:{' '}
                <strong className="mono">{formatDateTimeBR(generatedAt)}</strong>
              </span>
              <span>
                Período histórico: {formatDateBR(summary.date_start)} – {formatDateBR(summary.date_end)}{' '}
                (<span className="mono">{summary.collected_days}</span> dias)
              </span>
            </div>
            <button
              type="button"
              id="btn-open-formula-header"
              className="btn-ghost header-formula-btn"
              onClick={onOpenFormula}
              aria-label="Abrir fórmula do Health Score"
            >
              <Info size={14} className="text-gold" aria-hidden="true" />
              <span className="formula-label-full">Fórmula do Health Score</span>
              <span className="formula-label-short" aria-hidden="true">Fórmula</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
