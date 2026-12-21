import { X } from 'lucide-react';
import { useEffect } from 'react';
import type { HealthScoreConfig } from '../types/dashboard';
import { formatInt } from '../utils/format';

interface HealthFormulaModalProps {
  open: boolean;
  config: HealthScoreConfig;
  onClose: () => void;
}

export function HealthFormulaModal({ open, config, onClose }: HealthFormulaModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const pillars = [
    {
      name: 'Doações',
      weight: config.peso_doacoes,
      when: 'Sempre aplicável',
      formula: `min(100, (doações_semana / ${formatInt(config.meta_doacoes_semanal)}) × 100)`,
    },
    {
      name: 'Guerra Regular',
      weight: config.peso_guerra,
      when: 'Quando escalado (exclui dia em preparation)',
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
      formula: `% de semanas com Ativo Geral = 1 nas últimas até ${config.janelas_consistencia_semanas} semanas`,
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
            O score semanal mede o engajamento real de cada jogador usando os pesos configurados em{' '}
            <code className="mono">clan_summary.health_score_config</code> (soma base:{' '}
            <strong className="mono text-gold">{totalWeights}</strong>). Quando um pilar não se
            aplica na semana (ex.: sem CWL, não escalado em guerra ou guerra em{' '}
            <code className="mono">preparation</code>), seu peso é redistribuído proporcionalmente
            entre os pilares aplicáveis.
          </p>

          <div className="formula-box">
            SCORE_SEMANAL = soma(peso_p × sub_score_p) / soma(pesos_dos_pilares_aplicáveis)
            <br />
            SCORE_ATUAL = média ponderada das últimas até 4 semanas consolidadas (40% • 30% • 20% • 10%)
          </div>

          <div className="table-scroll">
            <table className="pillar-table">
              <thead>
                <tr>
                  <th>Pilar</th>
                  <th>Peso</th>
                  <th>Aplicabilidade</th>
                  <th>Cálculo do sub-score (0–100)</th>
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
                    <td className="mono" style={{ fontSize: '0.74rem' }}>
                      {p.formula}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="config-grid">
            <div className="config-item">
              <div className="config-item-label">Limiar Ativo Doação</div>
              <div className="config-item-val">
                ≥ {formatInt(config.limiar_ativo_doacao_semanal)} / sem
              </div>
            </div>
            <div className="config-item">
              <div className="config-item-label">Meta Doações Semanal</div>
              <div className="config-item-val">{formatInt(config.meta_doacoes_semanal)}</div>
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
