import type {
  CompetitiveEventType,
  DashboardPayload,
  DonationSeason,
  EventRecord,
  GlobalFilters,
  HistoryPoint,
  Member,
  RoleFilter,
  StatusFilter,
  WeekMeta,
  WeeklyRecord,
} from '../types/dashboard';
import { calcDonationRatio, formatWeekShort, normalizeSearch } from './format';

export const ROLE_OPTIONS: RoleFilter[] = ['ALL', 'LÍDER', 'COLÍDER', 'ANCIÃO', 'MEMBRO'];

export function buildMemberMap(members: Member[]): Map<string, Member> {
  const map = new Map<string, Member>();
  for (const m of members) {
    map.set(m.tag, m);
  }
  return map;
}

export function matchesSearch(query: string, ...fields: string[]): boolean {
  const q = normalizeSearch(query);
  if (!q) return true;
  const qNoHash = q.replace(/^#/, '');
  return fields.some((field) => {
    const normalized = normalizeSearch(field);
    if (normalized.includes(q)) return true;
    return qNoHash.length > 0 && normalized.replace(/^#/, '').includes(qNoHash);
  });
}

export function filterMembers(members: Member[], filters: GlobalFilters): Member[] {
  return members.filter((m) => {
    if (filters.status !== 'ALL' && m.status !== filters.status) return false;
    if (filters.role !== 'ALL' && m.role !== filters.role) return false;
    return matchesSearch(filters.search, m.name, m.tag);
  });
}

export function matchesGlobalFilterForRow(
  tag: string,
  rowName: string,
  rowRole: string,
  memberByTag: Map<string, Member>,
  filters: GlobalFilters,
): boolean {
  const member = memberByTag.get(tag);
  const status: StatusFilter = member ? member.status : 'INATIVO';
  const role = member ? member.role : rowRole;

  if (filters.status !== 'ALL' && status !== filters.status) return false;
  if (filters.role !== 'ALL' && role !== filters.role) return false;
  return matchesSearch(filters.search, member?.name ?? '', rowName, tag);
}

export function buildWeekMetas(
  weeklyMatrix: WeeklyRecord[],
  historySeries: HistoryPoint[],
  minDaysConsolidated: number,
): WeekMeta[] {
  const daysByWeek = new Map<string, number>();
  const histByWeek = new Map<string, HistoryPoint>();

  for (const row of historySeries) {
    daysByWeek.set(row.week_iso, (daysByWeek.get(row.week_iso) ?? 0) + 1);
    histByWeek.set(row.week_iso, row);
  }

  const weekBounds = new Map<
    string,
    {
      weekStart: string;
      weekEnd: string;
      count: number;
      activeCount: number;
      scoreSum: number;
      goal: number;
      threshold: number;
      receivedSum: number;
      activeDonorsCount: number;
    }
  >();
  for (const row of weeklyMatrix) {
    const prev = weekBounds.get(row.week_iso);
    if (!prev) {
      weekBounds.set(row.week_iso, {
        weekStart: row.week_start,
        weekEnd: row.week_end,
        count: 1,
        activeCount: row.active_overall === 1 ? 1 : 0,
        scoreSum: row.health_score,
        goal: row.donation_goal_week ?? 0,
        threshold: row.donation_active_threshold_week ?? 0,
        receivedSum: row.donations_received,
        activeDonorsCount: row.donations > 0 ? 1 : 0,
      });
    } else {
      prev.count += 1;
      prev.activeCount += row.active_overall === 1 ? 1 : 0;
      prev.scoreSum += row.health_score;
      prev.receivedSum += row.donations_received;
      if (row.donations > 0) prev.activeDonorsCount += 1;
    }
  }

  const sortedEntries = Array.from(weekBounds.entries()).sort((a, b) =>
    a[1].weekStart.localeCompare(b[1].weekStart),
  );
  const lastWeekIso = sortedEntries.length > 0 ? sortedEntries[sortedEntries.length - 1][0] : '';

  return sortedEntries.map(([weekIso, stats]) => {
    const daysCollected = daysByWeek.get(weekIso) ?? 0;
    const isPartial = daysCollected < minDaysConsolidated;
    const hist = histByWeek.get(weekIso);
    const activeMembersWeek = hist ? hist.active_members_week : stats.activeCount;
    const activeMembersWeekPct = hist
      ? hist.active_members_week_pct
      : stats.count > 0
        ? Math.round((stats.activeCount / stats.count) * 1000) / 10
        : 0;
    const avgHealthScoreWeek = hist
      ? hist.avg_health_score_week
      : stats.count > 0
        ? Math.round((stats.scoreSum / stats.count) * 10) / 10
        : 0;

    return {
      weekIso,
      weekStart: stats.weekStart,
      weekEnd: stats.weekEnd,
      shortLabel: formatWeekShort(weekIso),
      daysCollected,
      isPartial,
      isInProgress: isPartial && weekIso === lastWeekIso,
      activeMembersWeek,
      activeMembersWeekPct,
      avgHealthScoreWeek,
      totalMembersWeek: stats.count,
      donationGoalWeek: stats.goal,
      donationActiveThresholdWeek: stats.threshold,
      totalDonationsReceivedWeek: stats.receivedSum,
      activeDonorsWeek: stats.activeDonorsCount,
    };
  });
}

export interface HeadcountSeriesPoint {
  key: string;
  label: string;
  dateRange: string;
  headcount: number;
  joins: number;
  leaves: number;
  turnoverPct: number;
  isPartial?: boolean;
}

export function buildHeadcountSeries(
  historySeries: HistoryPoint[],
  mode: 'weekly' | 'daily',
  weekMetas: WeekMeta[],
): HeadcountSeriesPoint[] {
  if (mode === 'daily') {
    return historySeries.map((pt) => ({
      key: pt.date,
      label: `${pt.date.slice(8, 10)}/${pt.date.slice(5, 7)}`,
      dateRange: pt.date,
      headcount: pt.headcount,
      joins: pt.joins,
      leaves: pt.leaves,
      turnoverPct: pt.turnover_pct,
    }));
  }

  const partialMap = new Map(weekMetas.map((w) => [w.weekIso, w.isPartial]));
  const grouped = new Map<
    string,
    {
      weekStart: string;
      firstDate: string;
      lastDate: string;
      headcount: number;
      joins: number;
      leaves: number;
      turnoverSum: number;
      count: number;
    }
  >();

  for (const pt of historySeries) {
    const prev = grouped.get(pt.week_iso);
    if (!prev) {
      grouped.set(pt.week_iso, {
        weekStart: pt.week_start,
        firstDate: pt.date,
        lastDate: pt.date,
        headcount: pt.headcount,
        joins: pt.joins,
        leaves: pt.leaves,
        turnoverSum: pt.turnover_pct,
        count: 1,
      });
    } else {
      prev.lastDate = pt.date;
      prev.headcount = pt.headcount;
      prev.joins += pt.joins;
      prev.leaves += pt.leaves;
      prev.turnoverSum += pt.turnover_pct;
      prev.count += 1;
    }
  }

  return Array.from(grouped.entries())
    .sort((a, b) => a[1].weekStart.localeCompare(b[1].weekStart))
    .map(([weekIso, g]) => ({
      key: weekIso,
      label: formatWeekShort(weekIso),
      dateRange: `${g.firstDate} a ${g.lastDate}`,
      headcount: g.headcount,
      joins: g.joins,
      leaves: g.leaves,
      turnoverPct: Math.round((g.turnoverSum / g.count) * 100) / 100,
      isPartial: partialMap.get(weekIso) ?? false,
    }));
}

export interface ScopedDonationRow {
  tag: string;
  name: string;
  role: string;
  status: Member['status'];
  seasonsCount: number;
  donations: number;
  received: number;
  netBalance: number;
  ratioSort: number;
  isActiveDonor: boolean;
}

export interface ScopedDonationsResult {
  rows: ScopedDonationRow[];
  totals: {
    donations: number;
    received: number;
    netBalance: number;
    activeDonors: number;
    totalMembers: number;
    ratio: number | null;
  };
}

export function buildScopedDonationRows(
  selectedSeason: DonationSeason | 'ALL',
  events: EventRecord[],
  members: Member[],
  memberByTag: Map<string, Member>,
  filters: GlobalFilters,
): ScopedDonationsResult {
  const combined: ScopedDonationRow[] = [];

  if (selectedSeason === 'ALL') {
    const grouped = new Map<
      string,
      { donations: number; received: number; seasons: Set<string>; names: Set<string> }
    >();

    for (const ev of events) {
      if (ev.event_type !== 'DOACAO_TEMPORADA') continue;
      const prev = grouped.get(ev.tag);
      if (!prev) {
        grouped.set(ev.tag, {
          donations: ev.donations,
          received: ev.donations_received,
          seasons: new Set([ev.event_id]),
          names: new Set(ev.name ? [ev.name] : []),
        });
      } else {
        prev.donations += ev.donations;
        prev.received += ev.donations_received;
        prev.seasons.add(ev.event_id);
        if (ev.name) prev.names.add(ev.name);
      }
    }

    for (const [tag, g] of grouped.entries()) {
      const member = memberByTag.get(tag);
      const role = member?.role ?? 'MEMBRO';
      const status = member?.status ?? 'INATIVO';
      const nameList = Array.from(g.names);
      const fallbackName = nameList[nameList.length - 1] ?? tag;
      const name = member?.name ?? fallbackName;

      if (filters.status !== 'ALL' && status !== filters.status) continue;
      if (filters.role !== 'ALL' && role !== filters.role) continue;
      if (!matchesSearch(filters.search, member?.name ?? '', ...nameList, tag)) continue;

      combined.push({
        tag,
        name,
        role,
        status,
        seasonsCount: g.seasons.size,
        donations: g.donations,
        received: g.received,
        netBalance: g.donations - g.received,
        ratioSort: calcDonationRatio(g.donations, g.received) ?? -1,
        isActiveDonor: g.donations > 0,
      });
    }
  } else {
    const eventId = `DOACAO_${selectedSeason.season}`;
    const seen = new Set<string>();

    for (const ev of events) {
      if (ev.event_type !== 'DOACAO_TEMPORADA' || ev.event_id !== eventId) continue;
      seen.add(ev.tag);
      const member = memberByTag.get(ev.tag);
      const role = member?.role ?? 'MEMBRO';
      const name = member?.name ?? ev.name;
      const status = member?.status ?? 'INATIVO';
      if (!matchesGlobalFilterForRow(ev.tag, ev.name, role, memberByTag, filters)) continue;

      combined.push({
        tag: ev.tag,
        name,
        role,
        status,
        seasonsCount: 1,
        donations: ev.donations,
        received: ev.donations_received,
        netBalance: ev.donations - ev.donations_received,
        ratioSort: calcDonationRatio(ev.donations, ev.donations_received) ?? -1,
        isActiveDonor: ev.donations > 0,
      });
    }

    // Para a temporada atual, inclui membros ATIVOS sem registro no evento (0/0)
    // mantendo soma de doações e contagem de doadores ativos inalteradas.
    if (selectedSeason.is_current) {
      for (const m of members) {
        if (m.status !== 'ATIVO' || seen.has(m.tag)) continue;
        if (!matchesGlobalFilterForRow(m.tag, m.name, m.role, memberByTag, filters)) continue;
        combined.push({
          tag: m.tag,
          name: m.name,
          role: m.role,
          status: m.status,
          seasonsCount: 0,
          donations: 0,
          received: 0,
          netBalance: 0,
          ratioSort: -1,
          isActiveDonor: false,
        });
      }
    }
  }

  let donations = 0;
  let received = 0;
  let activeDonors = 0;
  for (const row of combined) {
    donations += row.donations;
    received += row.received;
    if (row.donations > 0) activeDonors += 1;
  }

  return {
    rows: combined,
    totals: {
      donations,
      received,
      netBalance: donations - received,
      activeDonors,
      totalMembers: combined.length,
      ratio: calcDonationRatio(donations, received),
    },
  };
}

export interface EventOption {
  eventId: string;
  startDate: string;
  endDate: string;
  weekIso: string;
  sourceId: string;
  participantCount: number;
}

export const CLAN_GAMES_INDIVIDUAL_GOAL = 4000;

export interface ScopedEventRow {
  tag: string;
  name: string;
  role: string;
  status: Member['status'];
  participations: number;
  attacks: number;
  attackLimit: number;
  attackRatePct: number | null;
  stars: number;
  avgStarsPerAttack: number | null;
  destruction: number;
  avgDestructionPerAttack: number | null;
  capitalGold: number;
  avgGoldPerAttack: number | null;
  clanGamesPoints: number;
  avgClanGamesPerEvent: number | null;
  clanGamesGoalsHit: number;
  clanGamesGoalRatePct: number | null;
}

export interface ScopedEventsResult {
  eventOptions: EventOption[];
  rows: ScopedEventRow[];
  kpis: {
    eventsCount: number;
    participantsCount: number;
    totalAttacks: number;
    totalAttackLimit: number;
    attackRatePct: number | null;
    totalStars: number;
    avgStarsPerAttack: number | null;
    avgDestructionPerAttack: number | null;
    totalCapitalGold: number;
    avgGoldPerAttack: number | null;
    totalClanGamesPoints: number;
    clanGamesGoalHits: number;
    clanGamesParticipationsTotal: number;
    clanGamesGoalHitPct: number | null;
    avgClanGamesPerEvent: number | null;
  };
}

export function buildScopedEvents(
  eventType: CompetitiveEventType,
  selectedEventId: string,
  events: EventRecord[],
  memberByTag: Map<string, Member>,
  filters: GlobalFilters,
): ScopedEventsResult {
  const typeEvents = events.filter((e) => e.event_type === eventType);

  const optionMap = new Map<string, EventOption>();
  for (const e of typeEvents) {
    const prev = optionMap.get(e.event_id);
    if (!prev) {
      optionMap.set(e.event_id, {
        eventId: e.event_id,
        startDate: e.start_date,
        endDate: e.end_date,
        weekIso: e.week_iso,
        sourceId: e.source_id,
        participantCount: 1,
      });
    } else {
      prev.participantCount += 1;
      if (e.start_date && e.start_date < prev.startDate) prev.startDate = e.start_date;
      if (e.end_date && e.end_date > prev.endDate) prev.endDate = e.end_date;
      if (e.source_id === 'OFICIAL') prev.sourceId = 'OFICIAL';
    }
  }

  const eventOptions = Array.from(optionMap.values()).sort((a, b) => {
    const dateCmp = b.startDate.localeCompare(a.startDate);
    if (dateCmp !== 0) return dateCmp;
    return b.eventId.localeCompare(a.eventId);
  });

  const validEventId =
    selectedEventId === 'ALL' || optionMap.has(selectedEventId) ? selectedEventId : 'ALL';

  const filteredEvents = typeEvents.filter((e) => {
    if (validEventId !== 'ALL' && e.event_id !== validEventId) return false;
    return matchesGlobalFilterForRow(e.tag, e.name, 'MEMBRO', memberByTag, filters);
  });

  const grouped = new Map<
    string,
    {
      name: string;
      role: string;
      status: Member['status'];
      events: Set<string>;
      attacks: number;
      attackLimit: number;
      stars: number;
      destruction: number;
      capitalGold: number;
      clanGamesPoints: number;
      clanGamesGoalsHit: number;
    }
  >();

  for (const e of filteredEvents) {
    const member = memberByTag.get(e.tag);
    const prev = grouped.get(e.tag);
    const hitGoal = e.clan_games_points >= CLAN_GAMES_INDIVIDUAL_GOAL ? 1 : 0;
    if (!prev) {
      grouped.set(e.tag, {
        name: member?.name ?? e.name,
        role: member?.role ?? 'MEMBRO',
        status: member?.status ?? 'INATIVO',
        events: new Set([e.event_id]),
        attacks: e.attacks,
        attackLimit: e.attack_limit,
        stars: e.stars,
        destruction: e.destruction,
        capitalGold: e.capital_gold,
        clanGamesPoints: e.clan_games_points,
        clanGamesGoalsHit: hitGoal,
      });
    } else {
      prev.events.add(e.event_id);
      prev.attacks += e.attacks;
      prev.attackLimit += e.attack_limit;
      prev.stars += e.stars;
      prev.destruction += e.destruction;
      prev.capitalGold += e.capital_gold;
      prev.clanGamesPoints += e.clan_games_points;
      prev.clanGamesGoalsHit += hitGoal;
    }
  }

  let totalAttacks = 0;
  let totalAttackLimit = 0;
  let totalStars = 0;
  let totalDestruction = 0;
  let totalCapitalGold = 0;
  let totalClanGamesPoints = 0;
  let totalClanGamesGoalHits = 0;
  let totalClanGamesParticipations = 0;

  const rows: ScopedEventRow[] = [];
  for (const [tag, g] of grouped.entries()) {
    totalAttacks += g.attacks;
    totalAttackLimit += g.attackLimit;
    totalStars += g.stars;
    totalDestruction += g.destruction;
    totalCapitalGold += g.capitalGold;
    totalClanGamesPoints += g.clanGamesPoints;
    totalClanGamesGoalHits += g.clanGamesGoalsHit;
    totalClanGamesParticipations += g.events.size;

    rows.push({
      tag,
      name: g.name,
      role: g.role,
      status: g.status,
      participations: g.events.size,
      attacks: g.attacks,
      attackLimit: g.attackLimit,
      attackRatePct:
        g.attackLimit > 0 ? Math.min(100, (g.attacks / g.attackLimit) * 100) : null,
      stars: g.stars,
      avgStarsPerAttack: g.attacks > 0 ? g.stars / g.attacks : null,
      destruction: g.destruction,
      avgDestructionPerAttack: g.attacks > 0 ? g.destruction / g.attacks : null,
      capitalGold: g.capitalGold,
      avgGoldPerAttack: g.attacks > 0 ? g.capitalGold / g.attacks : null,
      clanGamesPoints: g.clanGamesPoints,
      avgClanGamesPerEvent: g.events.size > 0 ? g.clanGamesPoints / g.events.size : null,
      clanGamesGoalsHit: g.clanGamesGoalsHit,
      clanGamesGoalRatePct: g.events.size > 0 ? (g.clanGamesGoalsHit / g.events.size) * 100 : null,
    });
  }

  const eventsCount = validEventId === 'ALL' ? eventOptions.length : 1;

  return {
    eventOptions,
    rows,
    kpis: {
      eventsCount,
      participantsCount: rows.length,
      totalAttacks,
      totalAttackLimit,
      attackRatePct:
        totalAttackLimit > 0 ? Math.min(100, (totalAttacks / totalAttackLimit) * 100) : null,
      totalStars,
      avgStarsPerAttack: totalAttacks > 0 ? totalStars / totalAttacks : null,
      avgDestructionPerAttack: totalAttacks > 0 ? totalDestruction / totalAttacks : null,
      totalCapitalGold,
      avgGoldPerAttack: totalAttacks > 0 ? totalCapitalGold / totalAttacks : null,
      totalClanGamesPoints,
      clanGamesGoalHits: totalClanGamesGoalHits,
      clanGamesParticipationsTotal: totalClanGamesParticipations,
      clanGamesGoalHitPct:
        totalClanGamesParticipations > 0
          ? (totalClanGamesGoalHits / totalClanGamesParticipations) * 100
          : null,
      avgClanGamesPerEvent: eventsCount > 0 ? totalClanGamesPoints / eventsCount : null,
    },
  };
}

export interface MemberProfileData {
  member: Member;
  weeklyHistory: WeeklyRecord[];
  combatEvents: EventRecord[];
  warSummary: { events: number; attacks: number; limit: number; stars: number; avgStars: number | null };
  cwlSummary: { events: number; attacks: number; limit: number; stars: number; avgStars: number | null };
  capitalSummary: { events: number; attacks: number; limit: number; gold: number; avgGold: number | null };
  donationsBySeason: Array<{
    season: string;
    isCurrent: boolean;
    donations: number;
    received: number;
    netBalance: number;
  }>;
}

export function buildMemberProfile(tag: string, payload: DashboardPayload): MemberProfileData | null {
  const member = payload.members.find((m) => m.tag === tag);
  if (!member) return null;

  const weeklyHistory = payload.weekly_matrix
    .filter((w) => w.tag === tag)
    .sort((a, b) => a.week_start.localeCompare(b.week_start));

  const memberEvents = payload.events.filter((e) => e.tag === tag);
  const combatEvents = memberEvents
    .filter((e) => e.event_type === 'GUERRA' || e.event_type === 'LIGA' || e.event_type === 'CAPITAL')
    .sort((a, b) => {
      const dateCmp = b.start_date.localeCompare(a.start_date);
      if (dateCmp !== 0) return dateCmp;
      return b.event_id.localeCompare(a.event_id);
    });

  const wars = combatEvents.filter((e) => e.event_type === 'GUERRA');
  const cwls = combatEvents.filter((e) => e.event_type === 'LIGA');
  const caps = combatEvents.filter((e) => e.event_type === 'CAPITAL');

  const warAtk = wars.reduce((s, e) => s + e.attacks, 0);
  const warLim = wars.reduce((s, e) => s + e.attack_limit, 0);
  const warStars = wars.reduce((s, e) => s + e.stars, 0);

  const cwlAtk = cwls.reduce((s, e) => s + e.attacks, 0);
  const cwlLim = cwls.reduce((s, e) => s + e.attack_limit, 0);
  const cwlStars = cwls.reduce((s, e) => s + e.stars, 0);

  const capAtk = caps.reduce((s, e) => s + e.attacks, 0);
  const capLim = caps.reduce((s, e) => s + e.attack_limit, 0);
  const capGold = caps.reduce((s, e) => s + e.capital_gold, 0);

  const donMap = new Map<string, EventRecord>();
  for (const e of memberEvents) {
    if (e.event_type === 'DOACAO_TEMPORADA') {
      donMap.set(e.event_id.replace(/^DOACAO_/, ''), e);
    }
  }

  const donationsBySeason = [...payload.donation_seasons]
    .sort((a, b) => b.season.localeCompare(a.season))
    .map((s) => {
      const ev = donMap.get(s.season);
      const donations = ev ? ev.donations : s.is_current ? member.current_season_donations : 0;
      const received = ev ? ev.donations_received : s.is_current ? member.current_season_received : 0;
      return {
        season: s.season,
        isCurrent: s.is_current,
        donations,
        received,
        netBalance: donations - received,
      };
    });

  return {
    member,
    weeklyHistory,
    combatEvents,
    warSummary: {
      events: wars.length,
      attacks: warAtk,
      limit: warLim,
      stars: warStars,
      avgStars: warAtk > 0 ? warStars / warAtk : null,
    },
    cwlSummary: {
      events: cwls.length,
      attacks: cwlAtk,
      limit: cwlLim,
      stars: cwlStars,
      avgStars: cwlAtk > 0 ? cwlStars / cwlAtk : null,
    },
    capitalSummary: {
      events: caps.length,
      attacks: capAtk,
      limit: capLim,
      gold: capGold,
      avgGold: capAtk > 0 ? capGold / capAtk : null,
    },
    donationsBySeason,
  };
}
