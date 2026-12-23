import { ChevronDown, Search, SlidersHorizontal, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { GlobalFilters, RoleFilter, StatusFilter } from '../types/dashboard';
import { ROLE_OPTIONS } from '../utils/analytics';
import { formatRoleShort } from '../utils/format';

interface FilterBarProps {
  filters: GlobalFilters;
  counts: { active: number; inactive: number; total: number; matched: number };
  partialWeeksCount: number;
  minDaysConsolidated: number;
  onChange: (next: GlobalFilters) => void;
  onReset: () => void;
}

const STATUS_OPTIONS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'ATIVO', label: 'NO CLÃ' },
  { value: 'INATIVO', label: 'EX-MEMBROS' },
  { value: 'ALL', label: 'TODOS' },
];

export function FilterBar({
  filters,
  counts,
  partialWeeksCount,
  minDaysConsolidated,
  onChange,
  onReset,
}: FilterBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [mobileExpanded, setMobileExpanded] = useState(false);
  const [isNarrow, setIsNarrow] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia('(max-width: 639px)').matches : false,
  );

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(max-width: 639px)');
    const onChange = (e: MediaQueryListEvent) => setIsNarrow(e.matches);
    setIsNarrow(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const isEditing =
        target &&
        (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT');
      if (e.key === '/' && !isEditing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const hasCustomFilter =
    filters.status !== 'ATIVO' ||
    filters.role !== 'ALL' ||
    filters.search.trim().length > 0 ||
    filters.hidePartialWeeks;

  const activeExtraFiltersCount =
    (filters.status !== 'ATIVO' ? 1 : 0) +
    (filters.role !== 'ALL' ? 1 : 0) +
    (filters.hidePartialWeeks ? 1 : 0);

  return (
    <section className="filter-bar" aria-label="Filtros globais">
      <div className="container">
        <div className="filter-grid">
          <div className="filter-primary-row">
            <div className="search-box">
              <Search size={15} className="search-icon" aria-hidden="true" />
              <label className="sr-only" htmlFor="global-search-input">
                Buscar por nome ou tag
              </label>
              <input
                ref={inputRef}
                id="global-search-input"
                type="search"
                className="search-input"
                placeholder={isNarrow ? 'Buscar membro...' : 'Buscar nome ou #TAG... (/)'}
                value={filters.search}
                onChange={(e) => onChange({ ...filters, search: e.target.value })}
              />
              {filters.search && (
                <button
                  type="button"
                  id="global-search-clear"
                  className="search-clear"
                  aria-label="Limpar busca"
                  onClick={() => onChange({ ...filters, search: '' })}
                >
                  <X size={12} aria-hidden="true" />
                </button>
              )}
            </div>

            <span className="filter-summary-pill" id="filter-matched-count">
              <strong>{counts.matched}</strong> {counts.matched === 1 ? 'membro' : 'membros'}
            </span>

            <button
              type="button"
              id="btn-toggle-mobile-filters"
              className={`mobile-filters-toggle ${mobileExpanded || activeExtraFiltersCount > 0 ? 'has-active' : ''}`}
              aria-expanded={mobileExpanded}
              aria-controls="filter-collapsible-controls"
              onClick={() => setMobileExpanded((prev) => !prev)}
            >
              <SlidersHorizontal size={13} aria-hidden="true" />
              <span>Filtros</span>
              {activeExtraFiltersCount > 0 && (
                <span className="filter-badge-count">{activeExtraFiltersCount}</span>
              )}
              <ChevronDown
                size={13}
                className={`toggle-chevron ${mobileExpanded ? 'open' : ''}`}
                aria-hidden="true"
              />
            </button>
          </div>

          <div
            id="filter-collapsible-controls"
            className={`filter-collapsible ${mobileExpanded ? 'open' : ''}`}
          >
            <div className="filter-controls-left">
              <div className="segmented" role="group" aria-label="Filtrar por vínculo com o clã">
                {STATUS_OPTIONS.map((opt) => {
                  const count =
                    opt.value === 'ATIVO'
                      ? counts.active
                      : opt.value === 'INATIVO'
                        ? counts.inactive
                        : counts.total;
                  return (
                    <button
                      key={opt.value}
                      id={`filter-status-${opt.value.toLowerCase()}`}
                      type="button"
                      className="segmented-btn"
                      aria-pressed={filters.status === opt.value}
                      onClick={() => onChange({ ...filters, status: opt.value })}
                    >
                      <span>{opt.label}</span>
                      <span className="seg-count">{count}</span>
                    </button>
                  );
                })}
              </div>

              <label className="sr-only" htmlFor="filter-role-select">
                Filtrar por cargo
              </label>
              <select
                id="filter-role-select"
                className="select-field"
                value={filters.role}
                onChange={(e) => onChange({ ...filters, role: e.target.value as RoleFilter })}
              >
                {ROLE_OPTIONS.map((role) => (
                  <option key={role} value={role}>
                    {role === 'ALL' ? 'Todos os cargos' : formatRoleShort(role)}
                  </option>
                ))}
              </select>

              <label
                className={`filter-toggle-pill ${filters.hidePartialWeeks ? 'active' : ''}`}
                htmlFor="filter-hide-partial"
                title={`Ocultar semanas com menos de ${minDaysConsolidated} dias coletados${
                  partialWeeksCount > 0
                    ? ` (${partialWeeksCount} ${partialWeeksCount === 1 ? 'parcial' : 'parciais'})`
                    : ''
                }`}
              >
                <input
                  id="filter-hide-partial"
                  type="checkbox"
                  checked={filters.hidePartialWeeks}
                  onChange={(e) => onChange({ ...filters, hidePartialWeeks: e.target.checked })}
                />
                <span>Ocultar parciais</span>
              </label>
            </div>

            {hasCustomFilter && (
              <button
                type="button"
                id="btn-reset-filters"
                className="link-btn filter-reset-btn"
                onClick={onReset}
              >
                Limpar filtros
              </button>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
