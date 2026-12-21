import { Check, Copy, Shield, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { MemberProfileData } from '../utils/analytics';
import {
  formatDateBR,
  formatDecimal,
  formatEventLabel,
  formatInt,
  formatRatio,
  formatRoleShort,
  formatSeasonLabel,
  formatSignedInt,
  getScoreColor,
  getScoreTier,
  getWarPreferenceMeta,
} from '../utils/format';
import { MemberHealthSparkline } from './MemberHealthSparkline';

interface MemberDrawerProps {
  profile: MemberProfileData | null;
  onClose: () => void;
}

export function MemberDrawer({ profile, onClose }: MemberDrawerProps) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!profile) return;
    setCopied(false);
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [profile, onClose]);

  if (!profile) return null;
  const { member, weeklyHistory, combatEvents, warSummary, cwlSummary, capitalSummary, donationsBySeason } =
    profile;
  const warPref = getWarPreferenceMeta(member.war_preference);
  const maxSeasonDon = Math.max(1, ...donationsBySeason.map((d) => Math.max(d.donations, d.received)));

  async function handleCopyTag() {
    try {
      await navigator.clipboard.writeText(member.tag);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div
      className="overlay-backdrop"
      id="member-drawer-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        className="drawer-panel"
        id="member-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="member-drawer-title"
      >
        <div className="drawer-header">
          <div>
            <h2 id="member-drawer-title" className="drawer-title">
              {member.name}
            </h2>
            <div className="drawer-tag-row">
              <button
                type="button"
                id="btn-copy-member-tag"
                className="copy-tag-btn"
                onClick={handleCopyTag}
                title="Copiar tag do jogador"
              >
                {member.tag}
                {copied ? <Check size={12} aria-hidden="true" /> : <Copy size={12} aria-hidden="true" />}
              </button>
              <span className={`badge ${member.status === 'ATIVO' ? 'badge-emerald' : 'badge-neutral'}`}>
                {member.status}
              </span>
              <span className="badge badge-steel">{formatRoleShort(member.role)}</span>
              <span
                className={`badge ${
                  warPref.tone === 'in'
                    ? 'badge-emerald'
                    : warPref.tone === 'out'
                      ? 'badge-crimson'
                      : 'badge-neutral'
                }`}
              >
                <Shield size={11} aria-hidden="true" />
                {warPref.label}
              </span>
            </div>
          </div>

          <button
            type="button"
            id="btn-close-member-drawer"
            className="btn-icon"
            onClick={onClose}
            aria-label="Fechar ficha do jogador"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="drawer-body">
          <div className="score-hero">
            <div>
              <div className="profile-stat-label">Clan Health Score Atual</div>
              <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginTop: 4 }}>
                {member.inactive_weeks_streak > 0 ? (
                  <span className="text-crimson">
                    {member.inactive_weeks_streak}{' '}
                    {member.inactive_weeks_streak === 1 ? 'semana seguida' : 'semanas seguidas'} sem
                    contribuir
                  </span>
                ) : (
                  <span className="text-emerald">Em atividade regular nas semanas consolidadas</span>
                )}
              </div>
            </div>
            <div
              className={`score-hero-num score-${getScoreTier(member.health_score_current)}`}
              style={{
                color: getScoreColor(member.health_score_current),
                background: 'transparent',
              }}
            >
              {formatDecimal(member.health_score_current)}
            </div>
          </div>

          <section>
            <h3 className="drawer-section-title">Perfil &amp; Permanência</h3>
            <div className="profile-grid">
              <div className="profile-stat">
                <div className="profile-stat-label">Centro da Vila</div>
                <div className="profile-stat-value mono">
                  {member.town_hall_level !== null ? `CV ${member.town_hall_level}` : '—'}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Liga de Troféus</div>
                <div className="profile-stat-value" style={{ fontSize: '0.82rem' }}>
                  {member.trophy_league || '—'}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Nível / Troféus</div>
                <div className="profile-stat-value mono">
                  Nv {member.level} • {formatInt(member.trophies)}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Entrada</div>
                <div className="profile-stat-value mono">{formatDateBR(member.entry_date)}</div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Última Presença</div>
                <div className="profile-stat-value mono">{formatDateBR(member.last_seen_date)}</div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Dias no Clã</div>
                <div className="profile-stat-value mono">
                  {member.days_in_clan_total}d total
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Dias Consecutivos</div>
                <div className="profile-stat-value mono">{member.consecutive_days_current}d</div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Retornos</div>
                <div className="profile-stat-value mono">{member.returns_count}</div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Sequência Inativa</div>
                <div
                  className={`profile-stat-value mono ${
                    member.inactive_weeks_streak > 0 ? 'text-crimson' : 'text-emerald'
                  }`}
                >
                  {member.inactive_weeks_streak} sem
                </div>
              </div>
            </div>
          </section>

          <section>
            <h3 className="drawer-section-title">
              Evolução Semanal do Health Score ({weeklyHistory.length} sem)
            </h3>
            <MemberHealthSparkline history={weeklyHistory} />
          </section>

          <section>
            <h3 className="drawer-section-title">Histórico de Guerras, CWL &amp; Capital</h3>
            <div className="drawer-summary-strip">
              <div className="profile-stat">
                <div className="profile-stat-label">Guerras ({warSummary.events})</div>
                <div className="profile-stat-value mono">
                  {warSummary.attacks}/{warSummary.limit}
                </div>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  {warSummary.avgStars !== null ? `${formatDecimal(warSummary.avgStars, 2)}★/atq` : '—'}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">CWL ({cwlSummary.events})</div>
                <div className="profile-stat-value mono">
                  {cwlSummary.attacks}/{cwlSummary.limit}
                </div>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  {cwlSummary.avgStars !== null ? `${formatDecimal(cwlSummary.avgStars, 2)}★/atq` : '—'}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Capital ({capitalSummary.events})</div>
                <div className="profile-stat-value mono">
                  {capitalSummary.attacks}/{capitalSummary.limit}
                </div>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  {capitalSummary.avgGold !== null ? `${formatInt(capitalSummary.avgGold)}/atq` : '—'}
                </div>
              </div>
            </div>

            {combatEvents.length === 0 ? (
              <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', margin: 0 }}>
                Nenhuma participação em Guerra, CWL ou Capital registrada.
              </p>
            ) : (
              <div className="mini-event-list">
                {combatEvents.slice(0, 20).map((ev) => (
                  <div key={`${ev.event_type}-${ev.event_id}`} className="mini-event-row">
                    <div>
                      <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                        {formatEventLabel(ev.event_type, ev.event_id, ev.start_date, ev.end_date)}
                      </div>
                      <div className="mono" style={{ fontSize: '0.71rem', color: 'var(--text-muted)' }}>
                        {ev.week_iso} • {ev.source_id}
                      </div>
                    </div>
                    <div className="mono" style={{ textAlign: 'right' }}>
                      <div>
                        <strong>
                          {ev.attacks}/{ev.attack_limit}
                        </strong>{' '}
                        atq
                      </div>
                      <div style={{ fontSize: '0.72rem', color: 'var(--gold-bright)' }}>
                        {ev.event_type === 'CAPITAL'
                          ? `${formatInt(ev.capital_gold)} ouro`
                          : `${ev.stars}★ • ${ev.attacks > 0 ? `${formatDecimal(ev.destruction / ev.attacks, 0)}%` : '—'}`}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section>
            <h3 className="drawer-section-title">Doações por Temporada</h3>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {donationsBySeason.map((d) => (
                <div
                  key={d.season}
                  style={{
                    padding: '9px 12px',
                    borderRadius: 'var(--radius-xs)',
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border-subtle)',
                  }}
                >
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      fontSize: '0.79rem',
                      marginBottom: 5,
                    }}
                  >
                    <span>
                      <strong className="mono">{formatSeasonLabel(d.season)}</strong>
                      {d.isCurrent && (
                        <span
                          className="badge badge-gold"
                          style={{ marginLeft: 6, padding: '1px 6px', fontSize: '0.66rem' }}
                        >
                          Atual
                        </span>
                      )}
                    </span>
                    <span className="mono" style={{ color: 'var(--text-secondary)' }}>
                      <strong className="text-gold">{formatInt(d.donations)}</strong> doa •{' '}
                      {formatInt(d.received)} rec •{' '}
                      <strong
                        className={
                          d.netBalance > 0
                            ? 'text-emerald'
                            : d.netBalance < 0
                              ? 'text-crimson'
                              : undefined
                        }
                      >
                        {formatSignedInt(d.netBalance)}
                      </strong>{' '}
                      ({formatRatio(d.donations, d.received)})
                    </span>
                  </div>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{ width: `${Math.min(100, (d.donations / maxSeasonDon) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </aside>
    </div>
  );
}
