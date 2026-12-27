import type { EventType, ScoreTier } from '../types/dashboard';

const intFormatter = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const dec1Formatter = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const dec2Formatter = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export function formatInt(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return intFormatter.format(Math.round(value));
}

export function formatCompactNumber(value: number): string {
  if (Math.abs(value) >= 1_000_000) {
    return `${dec2Formatter.format(value / 1_000_000)}M`;
  }
  if (Math.abs(value) >= 1_000) {
    return `${dec1Formatter.format(value / 1_000)}k`;
  }
  return formatInt(value);
}

export function formatDecimal(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  if (digits === 0) return intFormatter.format(Math.round(value));
  if (digits === 2) return dec2Formatter.format(value);
  return dec1Formatter.format(value);
}

export function formatPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return `${formatDecimal(value, digits)}%`;
}

export function formatSignedInt(value: number): string {
  if (value > 0) return `+${formatInt(value)}`;
  if (value < 0) return formatInt(value);
  return '0';
}

export function calcDonationRatio(donations: number, received: number): number | null {
  if (donations <= 0 && received <= 0) return null;
  if (received <= 0) return 1;
  return donations / received;
}

export function formatRatio(donations: number, received: number): string {
  const ratio = calcDonationRatio(donations, received);
  if (ratio === null) return '—';
  return `${dec2Formatter.format(ratio)}x`;
}

export function formatDateBR(isoDate: string): string {
  if (!isoDate) return '—';
  const parts = isoDate.slice(0, 10).split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function formatShortDateBR(isoDate: string): string {
  if (!isoDate) return '—';
  const parts = isoDate.slice(0, 10).split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}`;
}

export function formatDateTimeBR(isoDateTime: string): string {
  if (!isoDateTime) return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(isoDateTime);
  if (!match) return isoDateTime;
  const [, year, month, day, hour, minute] = match;
  const tzSuffix = isoDateTime.endsWith('-03:00') ? ' BRT' : '';
  return `${day}/${month}/${year} às ${hour}:${minute}${tzSuffix}`;
}

export function formatWeekShort(weekIso: string): string {
  const parts = weekIso.split('-');
  return parts.length === 2 ? parts[1].replace(/^W/, 'S') : weekIso;
}

export function formatWeekLabel(weekIso: string): string {
  return weekIso.replace('-W', '-S');
}

export function formatSeasonLabel(season: string): string {
  const [year, month] = season.split('-');
  const months = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];
  const idx = Number(month) - 1;
  if (!year || Number.isNaN(idx) || idx < 0 || idx > 11) return season;
  return `${months[idx]}/${year}`;
}

export function normalizeSearch(value: string): string {
  return value
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function formatEventLabel(
  eventType: EventType,
  eventId: string,
  startDate: string,
  endDate: string,
): string {
  const range =
    startDate && endDate && startDate !== endDate
      ? `${formatShortDateBR(startDate)}–${formatShortDateBR(endDate)}`
      : formatDateBR(startDate || endDate);

  if (eventType === 'GUERRA') {
    const compactMatch = /^GUERRA_(\d{4})(\d{2})(\d{2})T/.exec(eventId);
    if (compactMatch) {
      return `Guerra ${compactMatch[3]}/${compactMatch[2]}/${compactMatch[1]}`;
    }
    return `Guerra ${range}`;
  }
  if (eventType === 'LIGA') {
    const season = eventId.replace(/^LIGA_/, '');
    return `CWL ${formatSeasonLabel(season)} (${range})`;
  }
  if (eventType === 'CAPITAL') {
    return `Capital ${range}`;
  }
  if (eventType === 'JOGOS_CLA') {
    const season = eventId.replace(/^JOGOS_/, '');
    return `Jogos do Clã ${formatSeasonLabel(season)}`;
  }
  return eventId;
}

export function getScoreTier(score: number): ScoreTier {
  if (score >= 75) return 'high';
  if (score >= 50) return 'good';
  if (score >= 25) return 'mid';
  return 'low';
}

export function getScoreColor(score: number): string {
  const tier = getScoreTier(score);
  if (tier === 'high') return 'var(--emerald)';
  if (tier === 'good') return 'var(--steel)';
  if (tier === 'mid') return 'var(--amber)';
  return 'var(--crimson)';
}

export function getScoreTone(score: number): 'emerald' | 'steel' | 'amber' | 'crimson' {
  const tier = getScoreTier(score);
  if (tier === 'high') return 'emerald';
  if (tier === 'good') return 'steel';
  if (tier === 'mid') return 'amber';
  return 'crimson';
}

export function getWarPreferenceMeta(pref: string): { label: string; tone: 'in' | 'out' | 'none' } {
  const normalized = pref.toLowerCase().trim();
  if (normalized === 'in') return { label: 'Em Guerra', tone: 'in' };
  if (normalized === 'out') return { label: 'Fora de Guerra', tone: 'out' };
  return { label: 'Sem registro', tone: 'none' };
}

export function getRoleTone(role: string): 'leader' | 'coleader' | 'elder' | 'member' {
  if (role === 'LÍDER') return 'leader';
  if (role === 'COLÍDER') return 'coleader';
  if (role === 'ANCIÃO') return 'elder';
  return 'member';
}

export function formatRoleShort(role: string): string {
  if (role === 'LÍDER') return 'Líder';
  if (role === 'COLÍDER') return 'Colíder';
  if (role === 'ANCIÃO') return 'Ancião';
  if (role === 'MEMBRO') return 'Membro';
  return role || '—';
}
