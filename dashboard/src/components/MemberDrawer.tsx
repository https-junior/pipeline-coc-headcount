import { Check, Copy, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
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
  formatWeekLabel,
  getScoreColor,
  getScoreTier,
  getWarPreferenceMeta,
} from '../utils/format';
import { CapitalGoldIcon, TownHallBadge, WarShieldIcon, WarStarIcon } from './CocIcons';
import { MemberHealthSparkline } from './MemberHealthSparkline';

const CLOSE_DURATION_MS = 230;

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

interface MemberDrawerProps {
  profile: MemberProfileData | null;
  onClose: () => void;
}

export function MemberDrawer({ profile, onClose }: MemberDrawerProps) {
  const [renderedProfile, setRenderedProfile] = useState<MemberProfileData | null>(profile);
  const [isOpen, setIsOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  const copyTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (profile) {
      setRenderedProfile(profile);
      setCopied(false);

      if (prefersReducedMotion()) {
        setIsOpen(true);
        return;
      }

      let raf1 = 0;
      let raf2 = 0;
      raf1 = window.requestAnimationFrame(() => {
        raf2 = window.requestAnimationFrame(() => {
          setIsOpen(true);
        });
      });
      return () => {
        window.cancelAnimationFrame(raf1);
        window.cancelAnimationFrame(raf2);
      };
    }

    setIsOpen(false);
    if (prefersReducedMotion()) {
      setRenderedProfile(null);
      return;
    }

    const timer = window.setTimeout(() => {
      setRenderedProfile(null);
    }, CLOSE_DURATION_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [profile]);

  useEffect(() => {
    return () => {
      if (copyTimerRef.current !== null) {
        window.clearTimeout(copyTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!profile) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [profile, onClose]);

  if (!renderedProfile) return null;
  const { member, weeklyHistory, combatEvents, warSummary, cwlSummary, capitalSummary, donationsBySeason } =
    renderedProfile;
  const warPref = getWarPreferenceMeta(member.war_preference);
  const maxSeasonDon = Math.max(1, ...donationsBySeason.map((d) => Math.max(d.donations, d.received)));

  async function handleCopyTag() {
    if (copyTimerRef.current !== null) {
      window.clearTimeout(copyTimerRef.current);
      copyTimerRef.current = null;
    }
    try {
      await navigator.clipboard.writeText(member.tag);
      setCopied(true);
      copyTimerRef.current = window.setTimeout(() => {
        setCopied(false);
        copyTimerRef.current = null;
      }, 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div
      className={`overlay-backdrop drawer-backdrop${isOpen ? ' is-open' : ''}`}
      id="member-drawer-backdrop"
      aria-hidden={!isOpen}
      onClick={(e) => {
        if (isOpen && e.target === e.currentTarget) onClose();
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
                <WarShieldIcon status={warPref.tone} size={13} />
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
                <div className="profile-stat-value">
                  {member.town_hall_level !== null ? (
                    <TownHallBadge level={member.town_hall_level} />
                  ) : (
                    <span className="mono">—</span>
                  )}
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
                  {warSummary.avgStars !== null ? (
                    <span className="coc-inline-metric">
                      <span className="mono">{formatDecimal(warSummary.avgStars, 2)}</span>
                      <WarStarIcon size={11} />
                      <span>/atq</span>
                    </span>
                  ) : (
                    '—'
                  )}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">CWL ({cwlSummary.events})</div>
                <div className="profile-stat-value mono">
                  {cwlSummary.attacks}/{cwlSummary.limit}
                </div>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  {cwlSummary.avgStars !== null ? (
                    <span className="coc-inline-metric">
                      <span className="mono">{formatDecimal(cwlSummary.avgStars, 2)}</span>
                      <WarStarIcon size={11} />
                      <span>/atq</span>
                    </span>
                  ) : (
                    '—'
                  )}
                </div>
              </div>
              <div className="profile-stat">
                <div className="profile-stat-label">Capital ({capitalSummary.events})</div>
                <div className="profile-stat-value mono">
                  {capitalSummary.attacks}/{capitalSummary.limit}
                </div>
                <div style={{ fontSize: '0.72rem', color: 'var(--text-secondary)' }}>
                  {capitalSummary.avgGold !== null ? (
                    <span className="coc-inline-metric">
                      <CapitalGoldIcon size={11} />
                      <span className="mono">{formatInt(capitalSummary.avgGold)}/atq</span>
                    </span>
                  ) : (
                    '—'
                  )}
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
                        {formatWeekLabel(ev.week_iso)}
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
                        {ev.event_type === 'CAPITAL' ? (
                          <span className="coc-inline-metric coc-inline-metric-end">
                            <CapitalGoldIcon size={11} />
                            <span>{formatInt(ev.capital_gold)} ouro</span>
                          </span>
                        ) : (
                          <span className="coc-inline-metric coc-inline-metric-end">
                            <span>{ev.stars}</span>
                            <WarStarIcon size={11} />
                            <span>
                              • {ev.attacks > 0 ? `${formatDecimal(ev.destruction / ev.attacks, 0)}%` : '—'}
                            </span>
                          </span>
                        )}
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
