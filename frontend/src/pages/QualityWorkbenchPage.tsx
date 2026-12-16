import { useCallback, useEffect, useMemo, useState } from 'react'
import { CheckCircle2, Mail, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import { GeminiReasoningCard } from '../components/GeminiReasoningCard'
import { FilterBar } from '../components/ui'
import type { AlertEventRecord, GeminiAnalysisRecord, Inspection } from '../types'
import { formatDate } from '../utils/format'

export function QualityWorkbenchPage({
  inspections,
  onSelectInspection,
  onRefreshWorkspace,
}: {
  inspections: Inspection[]
  onSelectInspection: (row: Inspection) => void
  onRefreshWorkspace: () => Promise<void>
}) {
  const [alerts, setAlerts] = useState<AlertEventRecord[]>([])
  const [selectedAlert, setSelectedAlert] = useState<AlertEventRecord | null>(null)
  const [gemini, setGemini] = useState<GeminiAnalysisRecord | null>(null)
  const [disposition, setDisposition] = useState<
    'confirmed_defect' | 'false_positive' | 'inconclusive' | 'escalation_requested'
  >('confirmed_defect')
  const [note, setNote] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [severityFilter, setSeverityFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const filteredAlerts = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    return alerts.filter(item => {
      if (severityFilter && item.severity !== severityFilter) return false
      if (statusFilter && item.status !== statusFilter) return false
      if (
        q &&
        !`${item.machine_external_id} ${item.defect_category} ${item.zone_external_id || ''}`
          .toLowerCase()
          .includes(q)
      ) {
        return false
      }
      return true
    })
  }, [alerts, searchQuery, severityFilter, statusFilter])

  const loadAlerts = useCallback(async () => {
    try {
      const rows = await api.alerts()
      setAlerts(rows)
      if (!selectedAlert && rows.length > 0) {
        setSelectedAlert(rows[0])
      }
    } catch {
      /* handled by parent */
    }
  }, [selectedAlert])

  useEffect(() => {
    void loadAlerts()
  }, [loadAlerts])

  useEffect(() => {
    if (!selectedAlert) {
      setGemini(null)
      return
    }
    api
      .geminiAnalysis(selectedAlert.inspection_id)
      .then(setGemini)
      .catch(() => setGemini(null))
  }, [selectedAlert])

  async function handleResolveAlert() {
    if (!selectedAlert) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const updated = await api.resolveAlert(
        selectedAlert.id,
        disposition,
        note.trim() || `Quality disposition: ${disposition}`,
      )
      setSelectedAlert(updated)
      setNote('')
      setNotice(`Alert resolved as ${disposition.replaceAll('_', ' ')}.`)
      await Promise.all([loadAlerts(), onRefreshWorkspace()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Resolution failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="eyebrow">QUALITY ENGINEER WORKBENCH</span>
          <h2>Incident Triage, Gemini Diagnostics &amp; Human Disposition</h2>
          <p className="muted">
            Review sub-2s defect alerts, inspect Gemini multimodal evidence &amp; correlated sensor telemetry,
            and record authoritative human dispositions.
          </p>
        </div>
        <span className="severity-pill sev-info">
          <ShieldCheck size={16} />
          SoD Authority: Final Disposition &amp; Model Approval
        </span>
      </div>

      {notice && <div className="inline-notice">{notice}</div>}
      {error && (
        <div className="inline-error" role="alert">
          {error}
        </div>
      )}

      <div className="split-grid-2">
        <div className="fs-card">
          <h3>Alert &amp; Containment Queue ({filteredAlerts.length})</h3>
          <FilterBar
            searchValue={searchQuery}
            onSearchChange={setSearchQuery}
            searchLabel="Search Alerts"
            searchPlaceholder="Search machine or defect…"
            selects={[
              {
                id: 'qw-sev',
                label: 'Severity',
                value: severityFilter,
                onChange: setSeverityFilter,
                options: [
                  { value: '', label: 'All Severities' },
                  { value: 'CRITICAL_STOP', label: 'CRITICAL_STOP' },
                  { value: 'WARNING', label: 'WARNING' },
                  { value: 'INFO', label: 'INFO' },
                ],
              },
              {
                id: 'qw-stat',
                label: 'Status',
                value: statusFilter,
                onChange: setStatusFilter,
                options: [
                  { value: '', label: 'All Statuses' },
                  { value: 'open', label: 'Open' },
                  { value: 'acknowledged', label: 'Acknowledged' },
                  { value: 'resolved', label: 'Resolved' },
                ],
              },
            ]}
            onReset={() => {
              setSearchQuery('')
              setSeverityFilter('')
              setStatusFilter('')
            }}
          />
          {filteredAlerts.length === 0 ? (
            <p className="muted">No safety or quality alerts matched the active filters.</p>
          ) : (
            <div className="alert-stack">
              {filteredAlerts.map(item => (
                <button
                  key={item.id}
                  type="button"
                  className={`alert-queue-item ${selectedAlert?.id === item.id ? 'selected' : ''}`}
                  onClick={() => setSelectedAlert(item)}
                >
                  <div className="card-header-row">
                    <strong>
                      {item.machine_external_id} • {item.defect_category.replaceAll('_', ' ')}
                    </strong>
                    <span className={`severity-pill sev-${item.severity.toLowerCase()}`}>
                      {item.severity}
                    </span>
                  </div>
                  <div className="meta-label">
                    Status: {item.status.toUpperCase()} • Detected {formatDate(item.detected_at)}
                  </div>
                  <div className="chip-row">
                    {item.deliveries.map(d => (
                      <span key={d.id} className="meta-chip">
                        <Mail size={14} />
                        {d.channel}: {d.status} ({d.latency_ms.toFixed(0)}ms)
                      </span>
                    ))}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="workspace-stack">
          <GeminiReasoningCard analysis={gemini} />

          {selectedAlert && (
            <div className="fs-card stack-form">
              <h3>Final Human Disposition &amp; Alert Closure</h3>
              <p className="meta-label">
                Alert ID: {selectedAlert.id.slice(0, 8)} • Machine: {selectedAlert.machine_external_id} •
                Operator Ack: {selectedAlert.acknowledged_by || 'Pending'}
              </p>

              <div className="disposition-grid">
                {(
                  [
                    ['confirmed_defect', 'Confirmed Defect'],
                    ['false_positive', 'False Positive'],
                    ['inconclusive', 'Inconclusive'],
                    ['escalation_requested', 'Escalate'],
                  ] as const
                ).map(([value, label]) => (
                  <button
                    key={value}
                    type="button"
                    className={`tab-pill ${disposition === value ? 'active' : ''}`}
                    onClick={() => setDisposition(value)}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <label htmlFor="qe-resolve-note">Engineering Rationale</label>
              <textarea
                id="qe-resolve-note"
                rows={3}
                value={note}
                onChange={e => setNote(e.target.value)}
                placeholder="Document physical inspection verification and corrective disposition..."
              />

              <button
                type="button"
                className="button primary large"
                disabled={busy || selectedAlert.status === 'resolved'}
                onClick={() => void handleResolveAlert()}
              >
                <CheckCircle2 size={18} />
                {selectedAlert.status === 'resolved'
                  ? `Resolved by ${selectedAlert.resolved_by}`
                  : busy
                    ? 'Saving Disposition…'
                    : 'Record Disposition & Close Alert'}
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="fs-card">
        <h3>Recent Multimodal Inspections ({inspections.length})</h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Source ID</th>
                <th>Machine</th>
                <th>Product</th>
                <th>Status</th>
                <th>Score</th>
                <th>Created</th>
              </tr>
            </thead>
            <tbody>
              {inspections.map(row => (
                <tr key={row.id} onClick={() => onSelectInspection(row)} className="clickable-row">
                  <td>{row.source_id}</td>
                  <td>{row.asset_external_id}</td>
                  <td>{row.product_code}</td>
                  <td>{row.status}</td>
                  <td>{row.prediction?.score != null ? row.prediction.score.toFixed(3) : '—'}</td>
                  <td>{formatDate(row.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  )
}
