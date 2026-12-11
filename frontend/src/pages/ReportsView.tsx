import { useCallback, useEffect, useState } from 'react'
import { AlertCircle, Download, FileSpreadsheet, ShieldCheck } from 'lucide-react'
import { api } from '../api'
import type { AuditEventRecord, InspectionReport } from '../types'
import { formatDate, statusLabel } from '../utils/format'
import { EmptyState, Metric } from '../components/Common'

export function ReportsView({
  canReadReports,
  canReadAudit,
}: {
  canReadReports: boolean
  canReadAudit: boolean
}) {
  const [report, setReport] = useState<InspectionReport | null>(null)
  const [audits, setAudits] = useState<AuditEventRecord[]>([])
  const [actionFilter, setActionFilter] = useState('')
  const [actorFilter, setActorFilter] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [rptData, auditData] = await Promise.all([
        canReadReports ? api.inspectionReport() : Promise.resolve(null),
        canReadAudit
          ? api.auditEvents({ action: actionFilter || undefined, actor: actorFilter || undefined, limit: 150 })
          : Promise.resolve([]),
      ])
      setReport(rptData)
      setAudits(auditData)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load reports or audit logs')
    } finally {
      setLoading(false)
    }
  }, [actionFilter, actorFilter, canReadAudit, canReadReports])

  useEffect(() => {
    void refresh()
  }, [refresh])

  function downloadJsonReport() {
    if (!report) return
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `forgesight-inspection-report-${report.tenant_id}.json`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">TRACEABILITY & EXPORTS</span>
          <h1>Reports & Audit Trail</h1>
          <p>Reconciled inspection metrics and immutable append-only audit event logs.</p>
        </div>
        {report && (
          <button className="button primary" onClick={downloadJsonReport}>
            <Download size={16} />
            Export JSON report
          </button>
        )}
      </div>

      {error && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {error}
        </div>
      )}

      {loading ? (
        <div className="screen-loading">
          <span className="spinner" />
          Loading report telemetry…
        </div>
      ) : (
        <>
          {report && (
            <>
              <div className="metric-grid">
                <Metric label="TOTAL INSPECTIONS" value={report.total_inspections} icon={<FileSpreadsheet size={18} />} accent="teal" foot={`Tenant ${report.tenant_id}`} />
                <Metric label="TOTAL REVIEWS" value={report.total_reviews} icon={<ShieldCheck size={18} />} accent="green" foot="Recorded human dispositions" />
                <Metric label="UNRESOLVED" value={report.unresolved_inspections} icon={<AlertCircle size={18} />} accent="amber" foot="Awaiting closing disposition" />
                <Metric label="OPEN WORKFLOWS" value={report.open_investigations} icon={<FileSpreadsheet size={18} />} accent="blue" foot="Open / escalated investigations" />
              </div>
              <div className="surface asset-list" style={{ marginBottom: 16 }}>
                <div className="section-heading">
                  <div>
                    <h2>Status & disposition breakdown</h2>
                    <span className="subtle">Exact database reconciliation</span>
                  </div>
                </div>
                {Object.entries(report.by_status).map(([st, count]) => (
                  <div className="detail-value" key={`st-${st}`}>
                    <span>Inspection status · {statusLabel(st)}</span>
                    <strong>{count}</strong>
                  </div>
                ))}
                {Object.entries(report.reviews_by_disposition).map(([disp, count]) => (
                  <div className="detail-value" key={`rev-${disp}`}>
                    <span>Review disposition · {statusLabel(disp)}</span>
                    <strong>{count}</strong>
                  </div>
                ))}
              </div>
            </>
          )}

          {canReadAudit && (
            <div className="surface asset-list">
              <div className="section-heading">
                <div>
                  <h2>Immutable audit events</h2>
                  <span className="subtle">{audits.length} matching records</span>
                </div>
                <div className="inline-subform">
                  <input
                    aria-label="Filter audit action"
                    value={actionFilter}
                    onChange={e => setActionFilter(e.target.value)}
                    placeholder="Filter action (e.g. approval.approved)"
                  />
                  <input
                    aria-label="Filter audit actor"
                    value={actorFilter}
                    onChange={e => setActorFilter(e.target.value)}
                    placeholder="Filter actor"
                  />
                </div>
              </div>
              {audits.length === 0 ? (
                <EmptyState title="No audit events match" text="Adjust action or actor filters to inspect trace history." icon={<ShieldCheck size={21} />} />
              ) : (
                <div className="table-wrap" style={{ marginTop: 12 }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>ACTION</th>
                        <th>ACTOR</th>
                        <th>TARGET ID</th>
                        <th>TIMESTAMP</th>
                      </tr>
                    </thead>
                    <tbody>
                      {audits.map(evt => (
                        <tr key={evt.id}>
                          <td>
                            <strong>{evt.action}</strong>
                          </td>
                          <td>{evt.actor}</td>
                          <td className="mono">{evt.target_id}</td>
                          <td className="date-cell">{formatDate(evt.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </section>
  )
}
