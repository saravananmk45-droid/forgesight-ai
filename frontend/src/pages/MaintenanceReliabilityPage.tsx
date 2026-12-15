import { useEffect, useState, type FormEvent } from 'react'
import { Sliders, Wrench } from 'lucide-react'
import { api } from '../api'
import type { AlertEventRecord, Asset, MaintenanceRecord, SimulationRunRecord } from '../types'
import { formatDate } from '../utils/format'

export function MaintenanceReliabilityPage({ assets }: { assets: Asset[] }) {
  const [alerts, setAlerts] = useState<AlertEventRecord[]>([])
  const [selectedAsset, setSelectedAsset] = useState('')
  const [maintRecords, setMaintRecords] = useState<MaintenanceRecord[]>([])
  const [simulations, setSimulations] = useState<SimulationRunRecord[]>([])
  const [category, setCategory] = useState('calibration')
  const [summary, setSummary] = useState('')
  const [simParam, setSimParam] = useState('press_force_kn')
  const [simVal, setSimVal] = useState('120')
  const [productCode, setProductCode] = useState('STAMP-BODY-A')
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const machines = assets.filter(a => a.asset_type === 'machine' || a.asset_type === 'workstation')

  useEffect(() => {
    if (!selectedAsset && machines.length > 0) {
      setSelectedAsset(machines[0].external_id)
    }
  }, [machines, selectedAsset])

  useEffect(() => {
    api.alerts().then(setAlerts).catch(() => setAlerts([]))
    api.simulations().then(setSimulations).catch(() => setSimulations([]))
  }, [])

  useEffect(() => {
    if (!selectedAsset) return
    api
      .maintenanceRecords(selectedAsset)
      .then(setMaintRecords)
      .catch(() => setMaintRecords([]))
  }, [selectedAsset])

  async function handleLogMaintenance(e: FormEvent) {
    e.preventDefault()
    if (!selectedAsset || !summary.trim()) return
    setError('')
    setNotice('')
    try {
      const rec = await api.createMaintenanceRecord(selectedAsset, {
        source_system: 'forgesight-hmi',
        source_id: `MAINT-${Date.now()}`,
        category,
        summary: summary.trim(),
        occurred_at: new Date().toISOString(),
      })
      setMaintRecords(prev => [rec, ...prev])
      setSummary('')
      setNotice(`Logged ${rec.category} maintenance record for ${selectedAsset}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not log maintenance event')
    }
  }

  async function handleSimulate(e: FormEvent) {
    e.preventDefault()
    if (!selectedAsset) return
    setError('')
    setNotice('')
    try {
      const run = await api.runSimulation({
        asset_external_id: selectedAsset,
        product_code: productCode,
        scenario_name: `What-If ${simParam}=${simVal}`,
        proposed_parameters: { [simParam]: Number(simVal) },
      })
      setSimulations(prev => [run, ...prev])
      setNotice('Simulation completed within observed operating bounds.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Simulation rejected (check empirical bounds)')
    }
  }

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="eyebrow">MAINTENANCE &amp; RELIABILITY WORKSPACE</span>
          <h2>Pre-Breakdown Drift, Calibration Logbook &amp; What-If Simulator</h2>
          <p className="muted">
            Monitor equipment degradation alerts, record calibration/repair history, and simulate parameter
            changes bounded strictly by observed empirical limits.
          </p>
        </div>
      </div>

      {notice && <div className="inline-notice">{notice}</div>}
      {error && (
        <div className="inline-error" role="alert">
          {error}
        </div>
      )}

      <div className="split-grid-2">
        <form onSubmit={handleLogMaintenance} className="fs-card stack-form">
          <div className="card-title-group">
            <Wrench size={20} />
            <h3>Machine Maintenance &amp; Calibration Logbook</h3>
          </div>
          <label htmlFor="m-asset">Machine</label>
          <select id="m-asset" value={selectedAsset} onChange={e => setSelectedAsset(e.target.value)}>
            {machines.map(m => (
              <option key={m.id} value={m.external_id}>
                {m.external_id} — {m.name}
              </option>
            ))}
          </select>
          <label htmlFor="m-cat">Category</label>
          <select id="m-cat" value={category} onChange={e => setCategory(e.target.value)}>
            <option value="calibration">Calibration</option>
            <option value="tool_change">Tool / Die Change</option>
            <option value="preventive_repair">Preventive Repair</option>
            <option value="sensor_check">Sensor Check</option>
          </select>
          <label htmlFor="m-sum">Intervention Summary</label>
          <textarea
            id="m-sum"
            rows={3}
            value={summary}
            onChange={e => setSummary(e.target.value)}
            placeholder="Describe bearing lubrication, spindle alignment, or die polishing..."
            required
          />
          <button type="submit" className="button primary">
            Record Maintenance Event
          </button>
        </form>

        <form onSubmit={handleSimulate} className="fs-card stack-form">
          <div className="card-title-group">
            <Sliders size={20} />
            <h3>What-If Production Simulator (422 OOD Guarded)</h3>
          </div>
          <label htmlFor="sim-prod">Product Code</label>
          <input id="sim-prod" value={productCode} onChange={e => setProductCode(e.target.value)} required />
          <div className="form-row-2">
            <div>
              <label htmlFor="sim-param">Parameter Name</label>
              <input id="sim-param" value={simParam} onChange={e => setSimParam(e.target.value)} required />
            </div>
            <div>
              <label htmlFor="sim-val">Proposed Numeric Value</label>
              <input
                id="sim-val"
                type="number"
                step="any"
                value={simVal}
                onChange={e => setSimVal(e.target.value)}
                required
              />
            </div>
          </div>
          <button type="submit" className="button secondary">
            Run Empirical Bounds Simulation
          </button>

          {simulations.slice(0, 3).map(s => (
            <div key={s.id} className="sim-result-box">
              <strong>{s.scenario_name}</strong>
              <p className="meta-label">
                Estimated Score: {String(s.outputs.estimated_deviation_score ?? '—')} • {s.uncertainty_notice}
              </p>
            </div>
          ))}
        </form>
      </div>

      <div className="split-grid-2">
        <div className="fs-card">
          <h3>Pre-Breakdown Equipment Alerts ({alerts.length})</h3>
          {alerts.slice(0, 6).map(a => (
            <div key={a.id} className="alert-row-card">
              <div>
                <strong>
                  {a.machine_external_id} — {a.defect_category}
                </strong>
                <div className="meta-label">
                  {a.severity} • {a.status} • {formatDate(a.detected_at)}
                </div>
              </div>
            </div>
          ))}
        </div>

        <div className="fs-card">
          <h3>Recent Maintenance History ({maintRecords.length})</h3>
          {maintRecords.slice(0, 6).map(r => (
            <div key={r.id} className="alert-row-card">
              <div>
                <strong>
                  {r.category} • {r.source_id}
                </strong>
                <p>{r.summary}</p>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
