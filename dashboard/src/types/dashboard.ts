export interface HealthScoreConfig {
  peso_doacoes: number;
  peso_guerra: number;
  peso_liga: number;
  peso_capital: number;
  peso_consistencia: number;
  meta_doacoes_fator: number;
  meta_doacoes_min: number;
  meta_doacoes_max: number;
  limiar_ativo_doacao_pct: number;
  meta_ataques_capital: number;
  meta_ouro_capital: number;
  janelas_consistencia_semanas: number;
  min_dias_semana_consolidada: number;
}

export interface DedupTotals {
  war_events_count: number;
  war_attacks: number;
  war_stars: number;
  cwl_seasons_count: number;
  cwl_attacks: number;
  cwl_stars: number;
  capital_raids_count: number;
  capital_attacks: number;
  capital_gold: number;
  donation_seasons_count: number;
  total_donations: number;
  total_received: number;
  clan_games_events_count: number;
  clan_games_points_delta: number;
}

export interface ClanSummary {
  clan_tag: string;
  clan_name: string;
  clan_badge_path?: string;
  clan_level: number | null;
  clan_points: number | null;
  clan_capital_points: number | null;
  war_win_streak: number | null;
  war_league: string;
  date_start: string;
  date_end: string;
  collected_days: number;
  active_members_count: number;
  inactive_members_count: number;
  total_members_historical: number;
  avg_health_score_active: number;
  latest_consolidated_week: string;
  pct_active_latest_consolidated_week: number;
  current_donation_season: string;
  current_donation_season_total: number;
  current_donation_season_received: number;
  dedup_totals: DedupTotals;
  health_score_config: HealthScoreConfig;
}

export type MemberStatus = 'ATIVO' | 'INATIVO';
export type MemberRole = 'LÍDER' | 'COLÍDER' | 'ANCIÃO' | 'MEMBRO';

export interface Member {
  tag: string;
  name: string;
  role: string;
  level: number;
  trophies: number;
  town_hall_level: number | null;
  trophy_league: string;
  war_preference: string;
  status: MemberStatus;
  entry_date: string;
  last_seen_date: string;
  days_in_clan_total: number;
  consecutive_days_current: number;
  returns_count: number;
  inactive_weeks_streak: number;
  health_score_current: number;
  current_donation_season: string;
  current_season_donations: number;
  current_season_received: number;
  current_season_donation_ratio: number;
}

export interface WeeklyRecord {
  week_iso: string;
  week_start: string;
  week_end: string;
  tag: string;
  name: string;
  role: string;
  days_present: number;
  donations: number;
  donations_received: number;
  donation_goal_week: number;
  donation_active_threshold_week: number;
  wars_rostered: number;
  war_attacks: number;
  war_attacks_possible: number;
  war_stars: number;
  war_destruction: number;
  war_attack_rate_pct: number | null;
  cwl_attacks: number;
  cwl_attacks_possible: number;
  cwl_stars: number;
  cwl_destruction: number;
  cwl_attack_rate_pct: number | null;
  capital_attacks: number;
  capital_attacks_possible: number;
  capital_gold: number;
  capital_attack_rate_pct: number | null;
  active_war: number;
  active_cwl: number;
  active_capital: number;
  active_donation: number;
  active_overall: number;
  health_score: number;
}

export type EventType = 'GUERRA' | 'LIGA' | 'CAPITAL' | 'DOACAO_TEMPORADA' | 'JOGOS_CLA';
export type CompetitiveEventType = 'GUERRA' | 'LIGA' | 'CAPITAL' | 'JOGOS_CLA';

export interface EventRecord {
  event_type: EventType;
  event_id: string;
  start_date: string;
  end_date: string;
  week_iso: string;
  tag: string;
  name: string;
  rostered: number;
  attacks: number;
  attack_limit: number;
  attack_rate_pct: number | null;
  stars: number;
  destruction: number;
  capital_gold: number;
  donations: number;
  donations_received: number;
  clan_games_points: number;
  source_id: string;
}

export interface TopDonor {
  tag: string;
  name: string;
  donations: number;
  received: number;
  ratio: number;
}

export interface DonationSeason {
  season: string;
  start_date: string;
  end_date: string;
  is_current: boolean;
  total_donations: number;
  total_received: number;
  active_donors: number;
  top_donors: TopDonor[];
}

export interface HistoryPoint {
  date: string;
  week_iso: string;
  week_start: string;
  headcount: number;
  joins: number;
  leaves: number;
  turnover_pct: number;
  active_members_week: number;
  active_members_week_pct: number;
  avg_health_score_week: number;
  donation_season: string;
  donations_day_delta: number;
  donations_season_accum: number;
  war_active: number;
  cwl_active: number;
  clan_level: number | null;
  clan_points: number | null;
  clan_capital_points: number | null;
  war_win_streak: number | null;
  war_league: string;
  avg_trophies: number;
}

export interface DashboardPayload {
  schema_version: string;
  generated_at: string;
  clan_summary: ClanSummary;
  members: Member[];
  weekly_matrix: WeeklyRecord[];
  events: EventRecord[];
  donation_seasons: DonationSeason[];
  history_series: HistoryPoint[];
}

export type TabId = 'overview' | 'weekly' | 'heatmap' | 'donations' | 'events';
export type StatusFilter = 'ATIVO' | 'INATIVO' | 'ALL';
export type RoleFilter = 'ALL' | MemberRole;
export type ScoreTier = 'high' | 'good' | 'mid' | 'low';

export interface WeekMeta {
  weekIso: string;
  weekStart: string;
  weekEnd: string;
  shortLabel: string;
  daysCollected: number;
  isPartial: boolean;
  isInProgress: boolean;
  activeMembersWeek: number;
  activeMembersWeekPct: number;
  avgHealthScoreWeek: number;
  totalMembersWeek: number;
  donationGoalWeek: number;
  donationActiveThresholdWeek: number;
  totalDonationsReceivedWeek: number;
  activeDonorsWeek: number;
}

export interface GlobalFilters {
  status: StatusFilter;
  role: RoleFilter;
  search: string;
  hidePartialWeeks: boolean;
}
