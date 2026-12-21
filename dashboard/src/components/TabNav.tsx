import { Activity, CalendarDays, Gift, Grid3x3, Swords } from 'lucide-react';
import type { ReactNode } from 'react';
import type { TabId } from '../types/dashboard';

interface TabNavProps {
  activeTab: TabId;
  onSelectTab: (tab: TabId) => void;
}

const TABS: Array<{ id: TabId; label: string; icon: ReactNode }> = [
  { id: 'overview', label: 'Visão Geral', icon: <Activity size={15} aria-hidden="true" /> },
  { id: 'weekly', label: 'Atividade Semanal', icon: <CalendarDays size={15} aria-hidden="true" /> },
  { id: 'heatmap', label: 'Histórico Semanal', icon: <Grid3x3 size={15} aria-hidden="true" /> },
  { id: 'donations', label: 'Doações & Temporadas', icon: <Gift size={15} aria-hidden="true" /> },
  { id: 'events', label: 'Guerras, CWL & Capital', icon: <Swords size={15} aria-hidden="true" /> },
];

export function TabNav({ activeTab, onSelectTab }: TabNavProps) {
  return (
    <div className="nav-wrapper">
      <div className="container">
        <nav className="tab-nav" role="tablist" aria-label="Seções do dashboard">
          {TABS.map((tab) => {
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                id={`tab-btn-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${tab.id}`}
                className="tab-button"
                onClick={() => onSelectTab(tab.id)}
              >
                {tab.icon}
                <span>{tab.label}</span>
              </button>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
