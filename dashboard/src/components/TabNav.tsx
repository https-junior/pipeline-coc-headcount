import { Activity, CalendarDays, Gift, Grid3x3, Swords } from 'lucide-react';
import { type ReactNode, useCallback, useLayoutEffect, useRef, useState } from 'react';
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
  { id: 'events', label: 'Guerras, CWL, Capital & Jogos do Clã', icon: <Swords size={15} aria-hidden="true" /> },
];

export function TabNav({ activeTab, onSelectTab }: TabNavProps) {
  const navRef = useRef<HTMLElement>(null);
  const [hasScrollRight, setHasScrollRight] = useState(false);

  const updateScrollCue = useCallback(() => {
    const el = navRef.current;
    if (!el) return;
    setHasScrollRight(el.scrollWidth - el.clientWidth - el.scrollLeft > 4);
  }, []);

  useLayoutEffect(() => {
    updateScrollCue();
    const el = navRef.current;
    if (!el || typeof window === 'undefined') return;
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(updateScrollCue);
      observer.observe(el);
    }
    window.addEventListener('resize', updateScrollCue, { passive: true });
    return () => {
      observer?.disconnect();
      window.removeEventListener('resize', updateScrollCue);
    };
  }, [updateScrollCue]);

  return (
    <div className={`nav-wrapper${hasScrollRight ? ' has-scroll-right' : ''}`}>
      <div className="container">
        <nav
          ref={navRef}
          className="tab-nav"
          role="tablist"
          aria-label="Seções do dashboard"
          onScroll={updateScrollCue}
        >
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
