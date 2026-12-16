import type { ReactNode } from 'react'

export type StatusTone = 'brand' | 'success' | 'warning' | 'danger' | 'neutral'

export function StatusBadge({
  tone = 'neutral',
  icon,
  children,
}: {
  tone?: StatusTone
  icon?: ReactNode
  children: ReactNode
}) {
  return (
    <span className={`fs-status-badge tone-${tone}`}>
      {icon}
      {children}
    </span>
  )
}
