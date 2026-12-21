import { Search, X } from 'lucide-react';
import { useEffect, useRef } from 'react';
import type { GlobalFilters, RoleFilter, StatusFilter } from '../types/dashboard';
import { ROLE_OPTIONS } from '../utils/analytics';
import { formatRoleShort } from '../utils/format';

interface FilterBarProps {
  filters: GlobalFilters;
  counts: { active: number; inactive: number; total: number; matched: number };
  onChange: (next: GlobalFilters) => void;
  onReset: () => void;
}

const STATUS_OPTIONS: Array<{ value: StatusFilter; label: string }> = [
  { value: 'ATIVO', label: 'ATIVOS' },
  { value: 'INATIVO', label: 'INATIVOS' },
  { value: 'ALL', label: 'TODOS' },
];

export function FilterBar({ filters, counts, onChange, onReset }: FilterBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);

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
    filters.status !== 'ATIVO' || filters.role !== 'ALL' || filters.search.trim().length > 0;

  return (
    <section className="filter-bar" aria-label="Filtros globais">
      <div className="container">
        <div className="filter-grid">
          <div className="filter-controls-left">
            <div className="segmented" role="group" aria-label="Filtrar por status do membro">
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
          </div>

          <div className="filter-controls-right">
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
                placeholder="Buscar nome ou #TAG... (/)"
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

            {hasCustomFilter && (
              <button
                type="button"
                id="btn-reset-filters"
                className="link-btn"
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
