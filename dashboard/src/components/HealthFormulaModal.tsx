import { X } from 'lucide-react';
import { useEffect } from 'react';
import type { HealthScoreConfig, WeekMeta } from '../types/dashboard';
import { formatInt, formatPct, formatWeekLabel } from '../utils/format';

interface HealthFormulaModalProps {
  open: boolean;
  config: HealthScoreConfig;
  latestWeekMeta?: WeekMeta | null;
  onClose: () => void;
}

export function HealthFormulaModal({ open, config, latestWeekMeta, onClose }: HealthFormulaModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const limiarMin = Math.round(config.meta_doacoes_min * config.limiar_ativo_doacao_pct);
  const limiarMax = Math.round(config.meta_doacoes_max * config.limiar_ativo_doacao_pct);
  const fatorTxt = String(config.meta_doacoes_fator).replace('.', ',');

  const pillars = [
    {
      name: 'Doações',
      weight: config.peso_doacoes,
      when: 'Sempre aplicável',
      formula: `até 100 pontos: (doações na semana ÷ meta da semana) × 100. Meta da semana = clamp(${fatorTxt} × recebidas da semana ÷ doadores ativos, ${formatInt(config.meta_doacoes_min)}, ${formatInt(config.meta_doacoes_max)}) (doadores ativos = membros com doações > 0; fallback = ${formatInt(config.meta_doacoes_min)} quando não há doadores ou recebidas)`,
    },
    {
      name: 'Guerra Regular',
      weight: config.peso_guerra,
      when: 'Quando escalado (exclui dia de preparação)',
      formula: '70% aproveitamento de ataques + 30% estrelas (sobre 3 × possíveis)',
    },
    {
      name: 'Liga (CWL)',
      weight: config.peso_liga,
      when: 'Quando há ataques possíveis na CWL',
      formula: '70% aproveitamento de ataques + 30% estrelas (sobre 3 × possíveis)',
    },
    {
      name: 'Capital do Clã',
      weight: config.peso_capital,
      when: 'Quando presente na janela da raid (sex–seg)',
      formula: `80% aproveitamento de ataques + 20% ouro (meta ${formatInt(config.meta_ouro_capital)})`,
    },
    {
      name: 'Consistência',
      weight: config.peso_consistencia,
      when: 'Sempre aplicável',
      formula: `% de semanas com participação ativa nas últimas até ${config.janelas_consistencia_semanas} semanas`,
    },
  ];

  const totalWeights =
    config.peso_doacoes +
    config.peso_guerra +
    config.peso_liga +
    config.peso_capital +
    config.peso_consistencia;

  return (
    <div
      className="overlay-backdrop centered"
      id="formula-modal-backdrop"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className="modal-panel"
        id="formula-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="formula-modal-title"
      >
        <div className="modal-header">
          <h2 id="formula-modal-title">Fórmula do Clan Health Score (0–100)</h2>
          <button
            type="button"
            id="btn-close-formula-modal"
            className="btn-icon"
            onClick={onClose}
            aria-label="Fechar explicação da fórmula"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>

        <div className="modal-body">
          <p style={{ margin: 0 }}>
            A nota semanal mede o engajamento real de cada jogador usando os pesos configurados
            para o clã (soma base: <strong className="mono text-gold">{totalWeights}</strong>). Quando
            um pilar não se aplica na semana (ex.: sem CWL, não escalado em guerra ou guerra em
            preparação), seu peso é redistribuído proporcionalmente entre os pilares aplicáveis.
          </p>

          <div className="formula-box">
            <strong>Nota Semanal</strong> = soma(peso × nota do pilar) ÷ soma(pesos aplicáveis)
            <br />
            <strong>Health Score Atual</strong> = média ponderada das últimas até 4 semanas consolidadas{' '}
            <span className="formula-weights">(40% • 30% • 20% • 10%)</span>
          </div>

          <div className="table-scroll pillar-table-wrap">
            <table className="pillar-table">
              <thead>
                <tr>
                  <th>Pilar</th>
                  <th>Peso</th>
                  <th>Aplicabilidade</th>
                  <th>Cálculo da nota do pilar (0–100)</th>
                </tr>
              </thead>
              <tbody>
                {pillars.map((p) => (
                  <tr key={p.name}>
                    <td>
                      <strong>{p.name}</strong>
                    </td>
                    <td className="mono text-gold">{p.weight}</td>
                    <td>{p.when}</td>
                    <td style={{ fontSize: '0.78rem' }}>
                      {p.formula}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="pillar-cards" aria-label="Pilares do Clan Health Score">
            {pillars.map((p) => (
              <div key={p.name} className="pillar-card">
                <div className="pillar-card-head">
                  <strong className="pillar-card-name">{p.name}</strong>
                  <span className="badge badge-gold badge-mono">Peso {p.weight}</span>
                </div>
                <div className="pillar-card-row">
                  <span className="pillar-card-label">Aplicabilidade:</span> {p.when}
                </div>
                <div className="pillar-card-row pillar-card-formula">
                  <span className="pillar-card-label">Cálculo:</span> {p.formula}
                </div>
              </div>
            ))}
          </div>

          <div className="config-grid">
            <div className="config-item">
              <div className="config-item-label">Limiar Ativo Doação</div>
              <div className="config-item-val">
                {formatPct(config.limiar_ativo_doacao_pct * 100, 0)} da meta ({formatInt(limiarMin)}–
                {formatInt(limiarMax)} / sem)
                {latestWeekMeta && (
                  <div style={{ fontSize: '0.72rem' }}>
                    {formatWeekLabel(latestWeekMeta.weekIso)}: ≥{' '}
                    {formatInt(latestWeekMeta.donationActiveThresholdWeek)}
                  </div>
                )}
              </div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Meta Doações Semanal</div>
              <div className="config-item-val">
                {formatInt(config.meta_doacoes_min)}–{formatInt(config.meta_doacoes_max)} ({fatorTxt}×)
                {latestWeekMeta && (
                  <div style={{ fontSize: '0.72rem' }}>
                    {formatWeekLabel(latestWeekMeta.weekIso)}: {formatInt(latestWeekMeta.donationGoalWeek)}
                  </div>
                )}
              </div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Meta Ataques Capital</div>
              <div className="config-item-val">{config.meta_ataques_capital} atq</div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Meta Ouro Capital</div>
              <div className="config-item-val">{formatInt(config.meta_ouro_capital)}</div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Janela Consistência</div>
              <div className="config-item-val">{config.janelas_consistencia_semanas} sem</div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Mín. Dias Consolidada</div>
              <div className="config-item-val">{config.min_dias_semana_consolidada} dias</div>
            </div>
          </div>

          <p style={{ margin: 0, fontSize: '0.78rem' }}>
            Semanas com menos de{' '}
            <strong className="mono">{config.min_dias_semana_consolidada}</strong> dias coletados
            são tratadas como parciais e não penalizam o Health Score atual nem aumentam a sequência
            de inatividade na Lista de Atenção.
          </p>
        </div>
      </div>
    </div>
  );
}
