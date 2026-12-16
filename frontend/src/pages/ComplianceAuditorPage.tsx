import { useCallback, useEffect, useState } from 'react'
import { Download, Lock, Search, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import type { AlertSlaReport, AuditChainVerification, AuditEventRecord } from '../types'
import { formatDate } from '../utils/format'

const AUDIT_PAGE_SIZE = 50

export function ComplianceAuditorPage({
  onError,
}: {
  onError: (message: string) => void
}) {
  const [chain, setChain] = useState<AuditChainVerification | null>(null)
  const [sla, setSla] = useState<AlertSlaReport | null>(null)
  const [events, setEvents] = useState<AuditEventRecord[]>([])
  const [actionFilter, setActionFilter] = useState('')
  const [actorFilter, setActorFilter] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(false)

  const loadLedger = useCallback(async () => {
    setLoading(true)
    try {
      const [chainRes, slaRes, auditRes] = await Promise.all([
        api.verifyAuditChain(),
        api.alertSlaReport(),
        api.auditEvents({
          limit: AUDIT_PAGE_SIZE,
          offset,
          action: actionFilter.trim() || undefined,
          actor: actorFilter.trim() || undefined,
        }),
      ])
      setChain(chainRes)
      setSla(slaRes)
      setEvents(auditRes)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not load audit ledger')
    } finally {
      setLoading(false)
    }
  }, [actionFilter, actorFilter, offset, onError])

  useEffect(() => {
    void loadLedger()
  }, [loadLedger])

  function handleExportJson() {
    const payload = {
      exported_at: new Date().toISOString(),
      chain_verification: chain,
      alert_sla: sla,
      audit_events: events,
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `forgesight-compliance-audit-${Date.now()}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="role-kicker">
            <Lock size={16} /> Compliance Auditor · Strictly Read-Only Evidence & SLA Ledger
          </span>
          <h2>Cryptographic SHA-256 Audit Chain & Alert-to-Stop SLA</h2>
          <p className="muted-copy">
            Verify append-only evidence chain hashes, inspect operator acknowledgement latencies, and
            export signed compliance packages locally. All mutation controls are strictly disabled.
          </p>
        </div>
        <button type="button" className="button primary" onClick={handleExportJson}>
          <Download size={16} /> Export Audit Bundle (JSON)
        </button>
      </div>

      <div className="kpi-grid-four">
        <div className="kpi-tile fs-card">
          <span className="kpi-label">SHA-256 Chain Status</span>
          <strong className="kpi-value">
            {chain ? (chain.chain_valid ? 'VERIFIED INTACT' : 'CHAIN MISMATCH') : 'Checking…'}
          </strong>
          <span className="muted-copy">
            {chain ? `${chain.chained_events}/${chain.total_events} sequential events verified` : '—'}
          </span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Alert Queue Posture</span>
          <strong className="kpi-value">{sla ? sla.open_alerts : '—'}</strong>
          <span className="muted-copy">{sla ? `${sla.total_alerts} total alerts (${sla.resolved_alerts} resolved)` : '—'}</span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Acknowledged Alerts</span>
          <strong className="kpi-value">{sla ? sla.acknowledged_alerts : '—'}</strong>
          <span className="muted-copy">Human-in-the-loop stop confirmations</span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Mean Ack / Resolve Latency</span>
          <strong className="kpi-value">
            {sla ? `${sla.avg_ack_seconds.toFixed(1)}s` : 'N/A'}
          </strong>
          <span className="muted-copy">
            {sla ? `Avg resolution: ${sla.avg_resolve_seconds.toFixed(1)}s` : 'No acks yet'}
          </span>
        </div>
      </div>

      <div className="panel fs-card">
        <div className="panel-head">
          <h3><ShieldCheck size={18} /> Immutable Audit Event Ledger ({events.length})</h3>
          <div className="inline-actions">
            <input
              value={actionFilter}
              onChange={e => {
                setActionFilter(e.target.value)
                setOffset(0)
              }}
              placeholder="Filter action (e.g. alert.acknowledge)"
            />
            <input
              value={actorFilter}
              onChange={e => {
                setActorFilter(e.target.value)
                setOffset(0)
              }}
              placeholder="Filter actor (JWT sub / username)"
            />
            <button type="button" className="button outline" onClick={() => void loadLedger()} disabled={loading}>
              <Search size={15} /> Refresh
            </button>
          </div>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Timestamp</th>
                <th>Actor (OIDC Identity)</th>
                <th>Action</th>
                <th>Target Resource</th>
              </tr>
            </thead>
            <tbody>
              {events.length === 0 ? (
                <tr>
                  <td colSpan={4} className="muted-copy">No audit events matched current filters.</td>
                </tr>
              ) : (
                events.map(ev => (
                  <tr key={ev.id}>
                    <td>{formatDate(ev.created_at)}</td>
                    <td><strong>{ev.actor}</strong></td>
                    <td><span className="pill-badge">{ev.action}</span></td>
                    <td><code>{ev.target_id}</code></td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <div className="pagination-controls">
          <span>
            Page {Math.floor(offset / AUDIT_PAGE_SIZE) + 1} • Showing {events.length} record(s)
          </span>
          <div className="inline-actions">
            <button
              type="button"
              className="button outline"
              disabled={offset === 0 || loading}
              onClick={() => setOffset(prev => Math.max(0, prev - AUDIT_PAGE_SIZE))}
            >
              Previous
            </button>
            <button
              type="button"
              className="button outline"
              disabled={events.length < AUDIT_PAGE_SIZE || loading}
              onClick={() => setOffset(prev => prev + AUDIT_PAGE_SIZE)}
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </section>
  )
}
