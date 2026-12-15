import type { ReactNode } from 'react'

export function StatCard({
  label,
  value,
  hint,
  icon,
  className = '',
}: {
  label: string
  value: string | number
  hint?: string
  icon?: ReactNode
  className?: string
}) {
  return (
    <article className={`fs-interactive-card kpi-tile ${className}`.trim()}>
      <div className="panel-head">
        <span className="kpi-label">{label}</span>
        {icon}
      </div>
      <strong className="kpi-value">{value}</strong>
      {hint && <span className="muted-copy">{hint}</span>}
    </article>
  )
}

export const KpiCard = StatCard
