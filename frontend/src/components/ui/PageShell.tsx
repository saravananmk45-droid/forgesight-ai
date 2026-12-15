import type { ReactNode } from 'react'

export function PageShell({
  kicker,
  title,
  subtitle,
  actions,
  children,
}: {
  kicker: string
  title: string
  subtitle: string
  actions?: ReactNode
  children: ReactNode
}) {
  return (
    <div className="workspace-stack">
      <header className="fs-interactive-card workspace-hero">
        <div>
          <span className="role-kicker">{kicker}</span>
          <h1>{title}</h1>
          <p className="muted-copy">{subtitle}</p>
        </div>
        {actions && <div className="inline-actions">{actions}</div>}
      </header>
      {children}
    </div>
  )
}
