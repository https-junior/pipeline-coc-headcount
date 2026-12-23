import { AlertTriangle, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DonationsTab } from './components/DonationsTab';
import { EventsTab } from './components/EventsTab';
import { FilterBar } from './components/FilterBar';
import { Header } from './components/Header';
import { HealthFormulaModal } from './components/HealthFormulaModal';
import { HeatmapTab } from './components/HeatmapTab';
import { MemberDrawer } from './components/MemberDrawer';
import { OverviewTab } from './components/OverviewTab';
import { TabNav } from './components/TabNav';
import { WeeklyTab } from './components/WeeklyTab';
import type { DashboardPayload, GlobalFilters, Member, TabId } from './types/dashboard';
import {
  buildMemberMap,
  buildMemberProfile,
  buildWeekMetas,
  filterMembers,
} from './utils/analytics';

const DEFAULT_FILTERS: GlobalFilters = {
  status: 'ATIVO',
  role: 'ALL',
  search: '',
  hidePartialWeeks: false,
};

export function App() {
  const [data, setData] = useState<DashboardPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [filters, setFilters] = useState<GlobalFilters>(DEFAULT_FILTERS);
  const [selectedMemberTag, setSelectedMemberTag] = useState<string | null>(null);
  const [formulaOpen, setFormulaOpen] = useState(false);
  const stickyDockRef = useRef<HTMLDivElement>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await fetch('./data/dashboard.json', { cache: 'no-cache' });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status} ao carregar dashboard.json`);
      }
      const json = (await response.json()) as DashboardPayload;
      if (!json || !json.clan_summary || !Array.isArray(json.members)) {
        throw new Error('Estrutura de dashboard.json inválida.');
      }
      setData(json);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro desconhecido ao carregar dados.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const memberByTag = useMemo(
    () => (data ? buildMemberMap(data.members) : new Map<string, Member>()),
    [data],
  );

  const filteredMembers = useMemo(
    () => (data ? filterMembers(data.members, filters) : []),
    [data, filters],
  );

  const weekMetas = useMemo(() => {
    if (!data) return [];
    return buildWeekMetas(
      data.weekly_matrix,
      data.history_series,
      data.clan_summary.health_score_config.min_dias_semana_consolidada,
    );
  }, [data]);

  const selectedProfile = useMemo(
    () => (data && selectedMemberTag ? buildMemberProfile(selectedMemberTag, data) : null),
    [data, selectedMemberTag],
  );

  const defaultWeekIso = useMemo(() => {
    if (!data) return '';
    if (data.clan_summary.latest_consolidated_week) {
      return data.clan_summary.latest_consolidated_week;
    }
    return weekMetas[weekMetas.length - 1]?.weekIso ?? '';
  }, [data, weekMetas]);

  const latestConsolidatedWeekMeta = useMemo(
    () => weekMetas.find((w) => w.weekIso === defaultWeekIso) ?? null,
    [weekMetas, defaultWeekIso],
  );

  const partialWeeksCount = useMemo(
    () => weekMetas.filter((w) => w.isPartial).length,
    [weekMetas],
  );

  const hasData = data !== null;
  useEffect(() => {
    if (!hasData) return;
    const dockEl = stickyDockRef.current;
    if (!dockEl) return;

    const updateHeight = () => {
      const h = Math.floor(dockEl.getBoundingClientRect().height);
      if (h > 0) {
        document.documentElement.style.setProperty('--sticky-dock-height', `${h}px`);
      }
    };

    updateHeight();

    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', updateHeight);
      return () => {
        window.removeEventListener('resize', updateHeight);
      };
    }

    const observer = new ResizeObserver(() => {
      updateHeight();
    });
    observer.observe(dockEl);
    return () => {
      observer.disconnect();
    };
  }, [hasData]);

  if (loading) {
    return (
      <div className="app-shell">
        <div className="container">
          <div className="skeleton-screen" role="status" aria-label="Carregando dashboard">
            <div className="skeleton-box" style={{ height: 84 }} />
            <div className="skeleton-box" style={{ height: 48 }} />
            <div className="kpi-grid kpi-grid-5">
              <div className="skeleton-box" style={{ height: 112 }} />
              <div className="skeleton-box" style={{ height: 112 }} />
              <div className="skeleton-box" style={{ height: 112 }} />
              <div className="skeleton-box" style={{ height: 112 }} />
              <div className="skeleton-box" style={{ height: 112 }} />
            </div>
            <div className="grid-2">
              <div className="skeleton-box" style={{ height: 280 }} />
              <div className="skeleton-box" style={{ height: 280 }} />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="app-shell">
        <div className="container" style={{ paddingTop: 64 }}>
          <div className="panel">
            <div className="empty-state">
              <div className="empty-icon">
                <AlertTriangle size={22} aria-hidden="true" />
              </div>
              <h3>Não foi possível carregar os dados do clã</h3>
              <p>{error || 'Dados indisponíveis no momento.'}</p>
              <button type="button" className="btn-primary" onClick={() => void loadData()}>
                <RefreshCw size={14} aria-hidden="true" />
                Tentar novamente
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const cs = data.clan_summary;

  return (
    <div className="app-shell">
      <Header
        summary={cs}
        generatedAt={data.generated_at}
        onOpenFormula={() => setFormulaOpen(true)}
      />

      <div className="sticky-dock" id="sticky-dock" ref={stickyDockRef}>
        <TabNav activeTab={activeTab} onSelectTab={setActiveTab} />

        <FilterBar
          filters={filters}
          counts={{
            active: cs.active_members_count,
            inactive: cs.inactive_members_count,
            total: cs.total_members_historical,
            matched: filteredMembers.length,
          }}
          partialWeeksCount={partialWeeksCount}
          minDaysConsolidated={cs.health_score_config.min_dias_semana_consolidada}
          onChange={setFilters}
          onReset={() => setFilters(DEFAULT_FILTERS)}
        />
      </div>

      <main className="main-content">
        <div className="container">
          {activeTab === 'overview' && (
            <OverviewTab
              summary={cs}
              filteredMembers={filteredMembers}
              historySeries={data.history_series}
              weekMetas={weekMetas}
              filters={filters}
              onSelectMember={setSelectedMemberTag}
              onOpenFormula={() => setFormulaOpen(true)}
            />
          )}

          {activeTab === 'weekly' && (
            <WeeklyTab
              weeklyMatrix={data.weekly_matrix}
              weekMetas={weekMetas}
              defaultWeekIso={defaultWeekIso}
              memberByTag={memberByTag}
              filters={filters}
              onSelectMember={setSelectedMemberTag}
            />
          )}

          {activeTab === 'heatmap' && (
            <HeatmapTab
              filteredMembers={filteredMembers}
              weeklyMatrix={data.weekly_matrix}
              weekMetas={weekMetas}
              hidePartialWeeks={filters.hidePartialWeeks}
              onSelectMember={setSelectedMemberTag}
            />
          )}

          {activeTab === 'donations' && (
            <DonationsTab
              seasons={data.donation_seasons}
              events={data.events}
              members={data.members}
              memberByTag={memberByTag}
              filters={filters}
              onSelectMember={setSelectedMemberTag}
            />
          )}

          {activeTab === 'events' && (
            <EventsTab
              events={data.events}
              dedupTotals={cs.dedup_totals}
              memberByTag={memberByTag}
              filters={filters}
              onSelectMember={setSelectedMemberTag}
            />
          )}
        </div>
      </main>

      <footer className="site-footer">
        <div className="container">
          <div className="footer-inner">
            <span>
              {cs.clan_name} (<span className="mono">{cs.clan_tag}</span>) • Dashboard público (<span className="mono">v{data.schema_version}</span>)
            </span>
            <span>Atualização diária automática</span>
          </div>
          <p className="footer-disclaimer" id="supercell-fan-content-notice">
            Este conteúdo não é afiliado, endossado, patrocinado ou aprovado especificamente pela
            Supercell, e a Supercell não se responsabiliza por ele. Saiba mais na{' '}
            <a
              href="https://supercell.com/en/fan-content-policy/"
              target="_blank"
              rel="noopener noreferrer"
              className="footer-disclaimer-link"
            >
              Supercell Fan Content Policy
            </a>
            .
          </p>
        </div>
      </footer>

      <MemberDrawer
        profile={selectedProfile}
        weekMetas={weekMetas}
        onClose={() => setSelectedMemberTag(null)}
      />
      <HealthFormulaModal
        open={formulaOpen}
        config={cs.health_score_config}
        latestWeekMeta={latestConsolidatedWeekMeta}
        onClose={() => setFormulaOpen(false)}
      />
    </div>
  );
}
export default App;
