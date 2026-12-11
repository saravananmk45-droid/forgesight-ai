import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, BookMarked, Cpu, Fingerprint, LineChart, SearchCheck, Sliders, TrendingUp } from 'lucide-react'
import { api } from '../api'
import type {
  AdaptivePlanRecord,
  Asset,
  Inspection,
  InvestigationPacketRecord,
  ProcessFingerprintRecord,
  QualityForecastRecord,
  QualityMemoryRecord,
  SimulationRunRecord,
} from '../types'
import { formatDate, statusLabel } from '../utils/format'
import { EmptyState, StatusBadge } from '../components/Common'

export function IntelligenceView({
  assets,
  inspections,
  permissions,
  onNotice,
  onError,
}: {
  assets: Asset[]
  inspections: Inspection[]
  permissions: string[]
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [tab, setTab] = useState<'fingerprint' | 'forecast' | 'investigator' | 'adaptive' | 'memory' | 'simulator'>(
    'fingerprint',
  )
  const [fingerprints, setFingerprints] = useState<ProcessFingerprintRecord[]>([])
  const [forecasts, setForecasts] = useState<QualityForecastRecord[]>([])
  const [investigations, setInvestigations] = useState<InvestigationPacketRecord[]>([])
  const [plans, setPlans] = useState<AdaptivePlanRecord[]>([])
  const [memory, setMemory] = useState<QualityMemoryRecord[]>([])
  const [simulations, setSimulations] = useState<SimulationRunRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [assetId, setAssetId] = useState(assets[0]?.external_id ?? '')
  const [productCode, setProductCode] = useState('PART-A')
  const [fpVersion, setFpVersion] = useState('1.0.0')
  const [horizon, setHorizon] = useState(20)
  const [selectedInspId, setSelectedInspId] = useState(inspections[0]?.id ?? '')
  const [floor, setFloor] = useState(0.25)

  const [simName, setSimName] = useState('Temperature sensitivity check')
  const [simParam, setSimParam] = useState('cure_temp')
  const [simValue, setSimValue] = useState('185')

  const canWrite = permissions.includes('intelligence:write')
  const canDecide = permissions.includes('approvals:decide')
  const canSimulate = permissions.includes('simulations:run')

  useEffect(() => {
    if (!assetId && assets[0]) setAssetId(assets[0].external_id)
  }, [assets, assetId])

  useEffect(() => {
    if (!selectedInspId && inspections[0]) setSelectedInspId(inspections[0].id)
  }, [inspections, selectedInspId])

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const [fp, fc, inv, pl, mem, sim] = await Promise.all([
        api.fingerprints(),
        api.forecasts(),
        api.investigations(),
        api.adaptivePlans(),
        api.qualityMemory(),
        api.simulations(),
      ])
      setFingerprints(fp)
      setForecasts(fc)
      setInvestigations(inv)
      setPlans(pl)
      setMemory(mem)
      setSimulations(sim)
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load intelligence engines')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function runFingerprint(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createFingerprint({ asset_external_id: assetId, product_code: productCode, version: fpVersion })
      onNotice('Visual process fingerprint draft generated.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not generate process fingerprint')
    }
  }

  async function runForecast(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      const created = await api.createForecast({
        asset_external_id: assetId,
        product_code: productCode,
        horizon_inspections: horizon,
      })
      onNotice(
        created.status === 'insufficient_data'
          ? 'Insufficient evaluated data (<5): forecast suppressed honestly.'
          : 'Advisory degradation forecast computed.',
      )
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not compute forecast')
    }
  }

  async function runInvestigator(event: FormEvent) {
    event.preventDefault()
    if (!selectedInspId) return
    onError('')
    try {
      await api.createInvestigation(selectedInspId)
      onNotice('Explainable candidate-factor investigation packet generated.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not generate investigation packet')
    }
  }

  async function runAdaptivePlan(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createAdaptivePlan({
        asset_external_id: assetId,
        product_code: productCode,
        mandatory_floor: floor,
      })
      onNotice('Adaptive cadence proposal submitted for human approval.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not propose adaptive plan')
    }
  }

  async function approvePlan(planId: string) {
    onError('')
    try {
      await api.approveAdaptivePlan(planId, 'approved', 'Verified floor constraint and cadence rationale')
      onNotice('Adaptive plan approved.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not approve plan')
    }
  }

  async function adjudicateEntry(entryId: string, nextStatus: string) {
    onError('')
    try {
      await api.adjudicateQualityMemory(entryId, nextStatus, `Reviewed in Quality Memory workspace (${nextStatus})`)
      onNotice(`Memory entry marked ${nextStatus}. No autonomous retraining occurs.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not adjudicate memory entry')
    }
  }

  async function runSim(event: FormEvent) {
    event.preventDefault()
    onError('')
    const parsed = Number(simValue)
    if (!Number.isFinite(parsed)) {
      onError('Proposed parameter value must be a finite number')
      return
    }
    try {
      await api.runSimulation({
        asset_external_id: assetId,
        product_code: productCode,
        scenario_name: simName,
        proposed_parameters: { [simParam]: parsed },
      })
      onNotice('Advisory within-domain what-if simulation completed.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Simulation blocked or failed')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">DIFFERENTIATING CAPABILITIES</span>
          <h1>Platform Intelligence</h1>
          <p>Evidence-backed envelopes, drift forecasts, candidate factors, and bounded simulations under human authority.</p>
        </div>
      </div>

      <div className="subnav-tabs" role="tablist" aria-label="Platform intelligence pillars">
        <button type="button" role="tab" aria-selected={tab === 'fingerprint'} className={tab === 'fingerprint' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('fingerprint')}>
          Process Fingerprint
        </button>
        <button type="button" role="tab" aria-selected={tab === 'forecast'} className={tab === 'forecast' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('forecast')}>
          Degradation Forecast
        </button>
        <button type="button" role="tab" aria-selected={tab === 'investigator'} className={tab === 'investigator' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('investigator')}>
          Root-Cause Investigator
        </button>
        <button type="button" role="tab" aria-selected={tab === 'adaptive'} className={tab === 'adaptive' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('adaptive')}>
          Adaptive Cadence
        </button>
        <button type="button" role="tab" aria-selected={tab === 'memory'} className={tab === 'memory' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('memory')}>
          Quality Memory
        </button>
        <button type="button" role="tab" aria-selected={tab === 'simulator'} className={tab === 'simulator' ? 'tab-pill active' : 'tab-pill'} onClick={() => setTab('simulator')}>
          What-If Simulator
        </button>
      </div>

      {loadError && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {loadError}
        </div>
      )}

      {loading && <div className="screen-loading"><span className="spinner" />Loading intelligence workspaces…</div>}

      {!loading && tab === 'fingerprint' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={runFingerprint}>
            <div className="form-icon"><Fingerprint size={19} /></div>
            <h2>Build process fingerprint</h2>
            <p>Summarize nominal telemetry bounds per parameter; mixed units are never blended.</p>
            <label>Asset<select value={assetId} onChange={e => setAssetId(e.target.value)} required><option value="">Select asset</option>{assets.map(a => <option key={a.id} value={a.external_id}>{a.external_id}</option>)}</select></label>
            <label>Product code<input value={productCode} onChange={e => setProductCode(e.target.value)} required /></label>
            <label>Version<input value={fpVersion} onChange={e => setFpVersion(e.target.value)} required /></label>
            <button className="button primary full" disabled={!canWrite || !assetId}>Compute envelope</button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading"><div><h2>Process fingerprints</h2><span className="subtle">{fingerprints.length} stored</span></div><span className="local-tag">UNIT SAFE</span></div>
            {fingerprints.length === 0 ? <EmptyState title="No process fingerprints" text="Compute a telemetry envelope once numeric readings exist." icon={<Fingerprint size={21} />} /> : fingerprints.map(fp => (
              <article className="association-record" key={fp.id}>
                <div><strong>{fp.asset_external_id} · {fp.product_code} (v{fp.version})</strong><StatusBadge status={fp.status} /></div>
                <p>{fp.sample_count} readings analyzed · SHA-256 <code>{fp.artifact_sha256.slice(0, 12)}…</code></p>
                <p>{fp.envelope.epistemic_notice}</p>
                {canDecide && fp.status === 'draft' && (
                  <div className="inline-actions"><button className="button outline association-button" onClick={() => void api.approveFingerprint(fp.id).then(() => refresh()).catch(c => onError(c instanceof Error ? c.message : 'Approval error'))}>Approve envelope</button></div>
                )}
              </article>
            ))}
          </div>
        </div>
      )}

      {!loading && tab === 'forecast' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={runForecast}>
            <div className="form-icon"><TrendingUp size={19} /></div>
            <h2>Generate degradation forecast</h2>
            <p>Requires at least 5 evaluated observations; sparse series are suppressed cleanly.</p>
            <label>Asset<select value={assetId} onChange={e => setAssetId(e.target.value)} required><option value="">Select asset</option>{assets.map(a => <option key={a.id} value={a.external_id}>{a.external_id}</option>)}</select></label>
            <label>Product code<input value={productCode} onChange={e => setProductCode(e.target.value)} required /></label>
            <label>Horizon (inspections)<input type="number" min={5} max={200} value={horizon} onChange={e => setHorizon(Number(e.target.value))} /></label>
            <button className="button primary full" disabled={!canWrite || !assetId}>Compute forecast</button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading"><div><h2>Degradation forecasts</h2><span className="subtle">{forecasts.length} runs</span></div><span className="local-tag">SPARSE SAFE</span></div>
            {forecasts.length === 0 ? <EmptyState title="No forecasts computed" text="Generate a forecast to assess trend risk and confidence bounds." icon={<LineChart size={21} />} /> : forecasts.map(fc => (
              <article className="association-record" key={fc.id}>
                <div><strong>{fc.asset_external_id} · {fc.product_code} ({fc.horizon_inspections} runs ahead)</strong><StatusBadge status={fc.status === 'insufficient_data' ? 'pending' : fc.risk_band} /></div>
                <p>Samples: {fc.sample_count} · {fc.projected_score !== null ? `Projected score ${(fc.projected_score * 100).toFixed(1)}%` : 'Trend suppressed'}</p>
                <p>{fc.epistemic_notice}</p>
              </article>
            ))}
          </div>
        </div>
      )}

      {!loading && tab === 'investigator' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={runInvestigator}>
            <div className="form-icon"><SearchCheck size={19} /></div>
            <h2>Explainable investigator</h2>
            <p>Ranks temporal and telemetry co-occurrence; never makes unsupported causal assertions.</p>
            <label>Inspection<select value={selectedInspId} onChange={e => setSelectedInspId(e.target.value)} required><option value="">Select inspection</option>{inspections.map(i => <option key={i.id} value={i.id}>{i.source_id} ({statusLabel(i.status)})</option>)}</select></label>
            <button className="button primary full" disabled={!canWrite || !selectedInspId}>Assemble packet</button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading"><div><h2>Investigation packets</h2><span className="subtle">{investigations.length} packets</span></div><span className="local-tag">CORRELATION ONLY</span></div>
            {investigations.length === 0 ? <EmptyState title="No investigation packets" text="Assemble a packet on an inspection to inspect candidate factors." icon={<SearchCheck size={21} />} /> : investigations.map(pkt => (
              <article className="association-record" key={pkt.id}>
                <div><strong>Inspection #{pkt.inspection_id.slice(0, 8)}</strong><span className="association-state">{pkt.candidate_factors.length} candidate factors</span></div>
                <p>{pkt.epistemic_notice}</p>
                {pkt.candidate_factors.map((cf, idx) => (
                  <p key={`${pkt.id}-${idx}`}>Candidate ({cf.confidence}): <strong>{cf.title}</strong> — {cf.evidence}</p>
                ))}
              </article>
            ))}
          </div>
        </div>
      )}

      {!loading && tab === 'adaptive' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={runAdaptivePlan}>
            <div className="form-icon"><Sliders size={19} /></div>
            <h2>Propose sampling cadence</h2>
            <p>Mandatory floor (&gt;= 10%) cannot be breached; human approval required to activate.</p>
            <label>Asset<select value={assetId} onChange={e => setAssetId(e.target.value)} required><option value="">Select asset</option>{assets.map(a => <option key={a.id} value={a.external_id}>{a.external_id}</option>)}</select></label>
            <label>Product code<input value={productCode} onChange={e => setProductCode(e.target.value)} required /></label>
            <label>Mandatory sampling floor (0.10–1.0)<input type="number" step="0.05" min={0.1} max={1} value={floor} onChange={e => setFloor(Number(e.target.value))} /></label>
            <button className="button primary full" disabled={!canWrite || !assetId}>Propose plan</button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading"><div><h2>Adaptive inspection plans</h2><span className="subtle">{plans.length} plans</span></div><span className="local-tag">FLOOR GUARDED</span></div>
            {plans.length === 0 ? <EmptyState title="No adaptive cadence plans" text="Propose a sampling recommendation with mandatory safety floor." icon={<Sliders size={21} />} /> : plans.map(pl => (
              <article className="association-record" key={pl.id}>
                <div><strong>{pl.asset_external_id} · {(pl.recommended_rate * 100).toFixed(0)}% sampling (floor {(pl.mandatory_floor * 100).toFixed(0)}%)</strong><StatusBadge status={pl.status} /></div>
                <p>{pl.rationale}</p>
                {canDecide && pl.status === 'proposed' && (
                  <div className="inline-actions"><button className="button primary association-button" onClick={() => void approvePlan(pl.id)}>Approve plan</button></div>
                )}
              </article>
            ))}
          </div>
        </div>
      )}

      {!loading && tab === 'memory' && (
        <div className="surface asset-list">
          <div className="section-heading"><div><h2>Quality memory & learning loop</h2><span className="subtle">Curated human cases; zero autonomous retraining</span></div><span className="local-tag">HUMAN CURATED</span></div>
          {memory.length === 0 ? <EmptyState title="No quality memory cases" text="Adjudicated defect reviews and dataset promotion links appear here." icon={<BookMarked size={21} />} /> : memory.map(entry => (
            <article className="association-record" key={entry.id}>
              <div><strong>{entry.defect_category} (Inspection #{entry.inspection_id.slice(0, 8)})</strong><StatusBadge status={entry.adjudication_status} /></div>
              <p>{entry.notes || 'No notes'} · Recorded {formatDate(entry.created_at)}</p>
              {canWrite && entry.adjudication_status === 'pending' && (
                <div className="inline-actions"><button className="button outline association-button" onClick={() => void adjudicateEntry(entry.id, 'adjudicated')}>Mark adjudicated</button></div>
              )}
            </article>
          ))}
        </div>
      )}

      {!loading && tab === 'simulator' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={runSim}>
            <div className="form-icon"><Cpu size={19} /></div>
            <h2>Advisory what-if scenario</h2>
            <p>Validates against observed historical bounds; out-of-domain extrapolations are rejected.</p>
            <label>Asset<select value={assetId} onChange={e => setAssetId(e.target.value)} required><option value="">Select asset</option>{assets.map(a => <option key={a.id} value={a.external_id}>{a.external_id}</option>)}</select></label>
            <label>Product code<input value={productCode} onChange={e => setProductCode(e.target.value)} required /></label>
            <label>Scenario name<input value={simName} onChange={e => setSimName(e.target.value)} required minLength={3} /></label>
            <label>Parameter key<input value={simParam} onChange={e => setSimParam(e.target.value)} required /></label>
            <label>Proposed value<input value={simValue} onChange={e => setSimValue(e.target.value)} required /></label>
            <button className="button primary full" disabled={!canSimulate || !assetId}>Run simulation</button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading"><div><h2>Simulation runs</h2><span className="subtle">{simulations.length} bounded runs</span></div><span className="local-tag">OOD PROTECTED</span></div>
            {simulations.length === 0 ? <EmptyState title="No what-if simulations" text="Run a within-domain sensitivity comparison against logged measurements." icon={<Cpu size={21} />} /> : simulations.map(sim => (
              <article className="association-record" key={sim.id}>
                <div><strong>{sim.scenario_name}</strong><span className="association-state">Est. {(sim.outputs.estimated_deviation_score * 100).toFixed(1)}%</span></div>
                <p>{sim.uncertainty_notice}</p>
              </article>
            ))}
          </div>
        </div>
      )}
    </section>
  )
}
