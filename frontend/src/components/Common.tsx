import type { ReactNode } from 'react'
import { AlertCircle, ArrowUpRight, Check, FileImage, Search } from 'lucide-react'
import type { Inspection } from '../types'
import { formatDate, statusLabel } from '../utils/format'

export function Metric({
  label,
  value,
  icon,
  accent,
  foot,
}: {
  label: string
  value: string | number
  icon: ReactNode
  accent: string
  foot: string
}) {
  return (
    <article className="metric-card">
      <div className="metric-top">
        <span className={`metric-icon ${accent}`}>{icon}</span>
        <span className="metric-kicker">{label}</span>
        <ArrowUpRight size={15} className="metric-arrow" />
      </div>
      <div className="metric-value">{value}</div>
      <div className="metric-foot">{foot}</div>
    </article>
  )
}

export function ReadinessRow({
  icon,
  label,
  status,
  good,
}: {
  icon: ReactNode
  label: string
  status: string
  good: boolean
}) {
  return (
    <div className="readiness-row">
      <span className="readiness-icon">{icon}</span>
      <span className="readiness-label">{label}</span>
      <span className={good ? 'readiness-state good' : 'readiness-state'}>
        {good && <Check size={13} />}
        {status}
      </span>
    </div>
  )
}

export function EmptyState({ title, text, icon }: { title: string; text: string; icon: ReactNode }) {
  return (
    <div className="empty-state">
      <div className="empty-icon">{icon}</div>
      <strong>{title}</strong>
      <p>{text}</p>
    </div>
  )
}

export function StatusBadge({ status }: { status: string }) {
  const tone =
    status === 'normal_pattern_review'
      ? 'neutral'
      : status === 'anomaly_review' || status === 'escalated' || status === 'pending'
        ? 'warning'
        : 'muted'
  return (
    <span className={`status-badge ${tone}`}>
      <span />
      {statusLabel(status)}
    </span>
  )
}

export function InspectionTable({
  rows,
  selectedId,
  onSelect,
  compact = false,
  error = '',
}: {
  rows: Inspection[]
  selectedId?: string
  onSelect: (row: Inspection) => void
  compact?: boolean
  error?: string
}) {
  if (!rows.length && error) {
    return (
      <EmptyState
        title="Inspection records unavailable"
        text={error}
        icon={<AlertCircle size={20} />}
      />
    )
  }
  if (!rows.length) {
    return (
      <EmptyState
        title="No matching inspections"
        text="Try a different search, or add new evidence."
        icon={<Search size={20} />}
      />
    )
  }
  return (
    <div className="table-wrap">
      <table className={compact ? 'data-table compact' : 'data-table'}>
        <thead>
          <tr>
            <th>OBSERVATION</th>
            <th>WORKSTATION</th>
            <th>PRODUCT / BATCH</th>
            <th>RESULT STATUS</th>
            <th>RECEIVED</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map(row => (
            <tr
              key={row.id}
              className={selectedId === row.id ? 'selected-row' : ''}
              onClick={() => onSelect(row)}
              tabIndex={0}
              onKeyDown={event => {
                if (event.key === 'Enter') onSelect(row)
              }}
            >
              <td>
                <div className="record-cell">
                  <span className="record-thumb">
                    <FileImage size={16} />
                  </span>
                  <span>
                    <strong>{row.source_id}</strong>
                    <small>#{row.id.slice(0, 8)}</small>
                  </span>
                </div>
              </td>
              <td>{row.asset_external_id}</td>
              <td>
                <strong>{row.product_code}</strong>
                <small className="cell-sub">{row.batch_id}</small>
              </td>
              <td>
                <StatusBadge status={row.status} />
              </td>
              <td className="date-cell">{formatDate(row.created_at)}</td>
              <td>
                <ArrowUpRight size={15} className="row-arrow" />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
