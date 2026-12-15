import type { ReactNode } from 'react'

export function SurfaceCard({
  children,
  className = '',
}: {
  children: ReactNode
  className?: string
}) {
  return <section className={`fs-interactive-card ${className}`.trim()}>{children}</section>
}
