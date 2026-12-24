import { X } from 'lucide-react';
import { useEffect } from 'react';
import type { HealthScoreConfig, WeekMeta } from '../types/dashboard';
import { formatDecimal, formatInt, formatPct, formatWeekLabel } from '../utils/format';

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
  const limiarPctNum = config.limiar_ativo_doacao_pct * 100;
  const limiarPctTxt = Number.isInteger(limiarPctNum)
    ? formatPct(limiarPctNum, 0)
    : formatPct(limiarPctNum, 1);
  const fatorTxt = String(config.meta_doacoes_fator).replace('.', ',');

  const hasDonationSample =
    latestWeekMeta != null &&
    latestWeekMeta.activeDonorsWeek > 0 &&
    latestWeekMeta.totalDonationsReceivedWeek > 0;
  const rawGoalSample = hasDonationSample
    ? config.meta_doacoes_fator *
      (latestWeekMeta.totalDonationsReceivedWeek / latestWeekMeta.activeDonorsWeek)
    : null;
  let sampleResultLabel = latestWeekMeta
    ? `meta ${formatInt(latestWeekMeta.donationGoalWeek)}`
    : '';
  if (latestWeekMeta && rawGoalSample !== null) {
    if (
      rawGoalSample > config.meta_doacoes_max &&
      latestWeekMeta.donationGoalWeek === config.meta_doacoes_max
    ) {
      sampleResultLabel = `limitada ao teto de ${formatInt(latestWeekMeta.donationGoalWeek)}`;
    } else if (
      rawGoalSample < config.meta_doacoes_min &&
      latestWeekMeta.donationGoalWeek === config.meta_doacoes_min
    ) {
      sampleResultLabel = `ajustada ao piso de ${formatInt(latestWeekMeta.donationGoalWeek)}`;
    }
  }

  const pillars = [
    {
      name: 'Doações',
      weight: config.peso_doacoes,
      when: 'Sempre aplicável',
      formula: 'até 100 pontos: (doações na semana ÷ meta dinâmica da semana) × 100',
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

          <div className="donation-goal-box">
            <div className="donation-goal-head">
              <strong className="donation-goal-title">Como a meta dinâmica de doações é calculada</strong>
              <span className="badge badge-gold badge-mono">Recalculada por semana</span>
            </div>

            <div className="donation-goal-formula">
              <strong>Meta da semana</strong> = {fatorTxt} × (tropas recebidas pelo clã ÷ doadores da semana)
            </div>

            <ul className="donation-goal-rules">
              <li>
                <strong>Limites:</strong> mínimo de <strong className="mono">{formatInt(config.meta_doacoes_min)}</strong> e
                máximo de <strong className="mono">{formatInt(config.meta_doacoes_max)}</strong> doações (usa{' '}
                <strong className="mono">{formatInt(config.meta_doacoes_min)}</strong> se não houver doadores ou recebidas na
                semana).
              </li>
              <li>
                <strong>Doadores da semana:</strong> membros com pelo menos 1 doação na semana (
                <span className="mono">doações &gt; 0</span>).
              </li>
              <li>
                <strong>Limiar de ativo em doação:</strong> <strong className="mono">{limiarPctTxt}</strong> da meta da
                semana (<strong className="mono">{formatInt(limiarMin)}–{formatInt(limiarMax)}</strong> doações).
              </li>
            </ul>

            {latestWeekMeta && (
              <div className="donation-goal-example">
                {hasDonationSample && rawGoalSample !== null ? (
                  <>
                    <strong>Exemplo ({formatWeekLabel(latestWeekMeta.weekIso)}):</strong>{' '}
                    <span className="mono">
                      {fatorTxt} × ({formatInt(latestWeekMeta.totalDonationsReceivedWeek)} recebidas ÷{' '}
                      {formatInt(latestWeekMeta.activeDonorsWeek)} doadores) = {formatDecimal(rawGoalSample, 1)}
                    </span>{' '}
                    → <strong className="mono text-gold">{sampleResultLabel}</strong>{' '}
                    <span className="mono">(ativo ≥ {formatInt(latestWeekMeta.donationActiveThresholdWeek)})</span>
                  </>
                ) : (
                  <>
                    <strong>Exemplo ({formatWeekLabel(latestWeekMeta.weekIso)}):</strong> sem doações ou recebidas na semana
                    → <strong className="mono text-gold">piso de {formatInt(latestWeekMeta.donationGoalWeek)}</strong>{' '}
                    <span className="mono">(ativo ≥ {formatInt(latestWeekMeta.donationActiveThresholdWeek)})</span>
                  </>
                )}
              </div>
            )}
          </div>

          <div className="config-grid">
            <div className="config-item">
              <div className="config-item-label">
                {latestWeekMeta
                  ? `Meta Doações (${formatWeekLabel(latestWeekMeta.weekIso)})`
                  : 'Meta Doações Semanal'}
              </div>
              <div className="config-item-val">
                {latestWeekMeta
                  ? formatInt(latestWeekMeta.donationGoalWeek)
                  : `${formatInt(config.meta_doacoes_min)}–${formatInt(config.meta_doacoes_max)}`}
              </div>
              <div className="config-item-sub">
                Faixa {formatInt(config.meta_doacoes_min)}–{formatInt(config.meta_doacoes_max)} ({fatorTxt}×)
              </div>
            </div>
            <div className="config-item">
              <div className="config-item-label">
                {latestWeekMeta
                  ? `Limiar Ativo (${formatWeekLabel(latestWeekMeta.weekIso)})`
                  : 'Limiar Ativo Doação'}
              </div>
              <div className="config-item-val">
                {latestWeekMeta
                  ? `≥ ${formatInt(latestWeekMeta.donationActiveThresholdWeek)}`
                  : `${limiarPctTxt} da meta`}
              </div>
              <div className="config-item-sub">
                {limiarPctTxt} da meta ({formatInt(limiarMin)}–{formatInt(limiarMax)})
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
