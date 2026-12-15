import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Building2, GlobeLock, Server, ShieldAlert, UserPlus } from 'lucide-react'
import { api } from '../api'
import { ActionButton } from '../components/ui'
import type {
  PlatformOverviewRecord,
  ServiceHealth,
  TenantDrilldownRecord,
  TenantRecord,
} from '../types'
import { formatDate } from '../utils/format'

export function SuperAdminControlPlanePage({
  onOpenUserProvisioning,
  onNotice,
  onError,
}: {
  onOpenUserProvisioning?: () => void
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [overview, setOverview] = useState<PlatformOverviewRecord | null>(null)
  const [tenants, setTenants] = useState<TenantRecord[]>([])
  const [health, setHealth] = useState<ServiceHealth | null>(null)
  const [oidcState, setOidcState] = useState<{ auth_mode: string; oidc_enabled: boolean; issuer_url: string | null } | null>(null)
  const [drilldown, setDrilldown] = useState<TenantDrilldownRecord | null>(null)

  const [newTenantId, setNewTenantId] = useState('')
  const [newTenantName, setNewTenantName] = useState('')
  const [busy, setBusy] = useState(false)

  const loadControlPlane = useCallback(async () => {
    try {
      const [ovRes, tRes, hRes, oidcRes] = await Promise.all([
        api.adminOverview(),
        api.tenants(),
        api.health(),
        api.oidcConfig().catch(() => null),
      ])
      setOverview(ovRes)
      setTenants(tRes)
      setHealth(hRes)
      setOidcState(oidcRes)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Failed to load control plane telemetry')
    }
  }, [onError])

  useEffect(() => {
    void loadControlPlane()
  }, [loadControlPlane])

  async function handleProvisionTenant(e: FormEvent) {
    e.preventDefault()
    if (!newTenantId.trim() || !newTenantName.trim()) return
    setBusy(true)
    try {
      const created = await api.createTenant(newTenantId.trim().toLowerCase(), newTenantName.trim())
      setNewTenantId('')
      setNewTenantName('')
      onNotice(`Provisioned tenant workspace "${created.name}" (${created.id}).`)
      await loadControlPlane()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Tenant provisioning failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleInspectTenant(tenantId: string) {
    try {
      const detail = await api.adminTenantSummary(tenantId)
      setDrilldown(detail)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Failed to load tenant summary')
    }
  }

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="role-kicker">
            <GlobeLock size={16} /> Platform Super Admin · Multi-Tenant Control Plane
          </span>
          <h2>Keycloak Realm Sync, Tenant Provisioning & Local Service Health</h2>
          <p className="muted-copy">
            Provision isolated tenant workspaces, monitor local Docker Compose dependencies
            (Keycloak, PostgreSQL/SQLite, Redis, Mailpit SMTP, Gemini), and audit cross-tenant posture.
          </p>
        </div>
        <div className="inline-actions">
          {onOpenUserProvisioning && (
            <ActionButton variant="primary" onClick={onOpenUserProvisioning}>
              <UserPlus size={18} />
              Create User &amp; Assign Role
            </ActionButton>
          )}
          <div className="sod-warning-pill">
            <ShieldAlert size={16} />
            <span>SoD Guard: Super Admin barred from quality disposition &amp; AI approval</span>
          </div>
        </div>
      </div>

      <div className="kpi-grid-four">
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Active Tenants</span>
          <strong className="kpi-value">{overview ? `${overview.active_tenants} / ${overview.total_tenants}` : '—'}</strong>
          <span className="muted-copy">Isolated row-level scopes</span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Provisioned Users</span>
          <strong className="kpi-value">{overview ? overview.total_users : '—'}</strong>
          <span className="muted-copy">{overview ? `${overview.active_users} active` : '—'}</span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Database & API Engine</span>
          <strong className="kpi-value">{health ? health.status.toUpperCase() : '—'}</strong>
          <span className="muted-copy">{health ? `Service: ${health.service} (${health.environment})` : '—'}</span>
        </div>
        <div className="kpi-tile fs-card">
          <span className="kpi-label">Keycloak OIDC Realm</span>
          <strong className="kpi-value">{oidcState?.oidc_enabled ? 'KEYCLOAK LIVE' : 'LOCAL HYBRID'}</strong>
          <span className="muted-copy">{oidcState?.issuer_url || 'Mode: local signed cookie + PKCE ready'}</span>
        </div>
      </div>

      <div className="workspace-two-col">
        <div className="panel fs-card">
          <div className="panel-head">
            <h3><Building2 size={18} /> Provision Plant Tenant</h3>
          </div>
          <form className="stack-form" onSubmit={handleProvisionTenant}>
            <div className="form-grid-two">
              <label className="field-label">
                <span>Tenant Slug ID</span>
                <input
                  value={newTenantId}
                  onChange={e => setNewTenantId(e.target.value)}
                  placeholder="plant-beta"
                  required
                />
              </label>
              <label className="field-label">
                <span>Organization / Plant Name</span>
                <input
                  value={newTenantName}
                  onChange={e => setNewTenantName(e.target.value)}
                  placeholder="Chennai Stamping Plant Beta"
                  required
                />
              </label>
            </div>
            <button type="submit" className="button primary" disabled={busy}>
              Provision Tenant Workspace
            </button>
          </form>

          <div className="record-list" style={{ marginTop: '16px' }}>
            {tenants.map(t => (
              <div key={t.id} className="record-item">
                <div>
                  <strong>{t.name}</strong> (<code>{t.id}</code>)
                  <div className="muted-copy">Status: {t.status} · Created {formatDate(t.created_at)}</div>
                </div>
                <button
                  type="button"
                  className="button outline"
                  onClick={() => void handleInspectTenant(t.id)}
                >
                  Inspect Tenant
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="panel fs-card">
          <div className="panel-head">
            <h3><Server size={18} /> Local Service Matrix & Tenant Drilldown</h3>
          </div>
          <div className="record-list">
            <div className="record-item">
              <div><strong>ForgeSight API &amp; Persistence</strong></div>
              <span className="pill-badge">{health?.status === 'ok' ? 'connected' : 'checking'}</span>
            </div>
            <div className="record-item">
              <div><strong>Google Gemini AI Studio Pipeline</strong></div>
              <span className="pill-badge">Structured JSON Ready</span>
            </div>
            <div className="record-item">
              <div><strong>Mailpit SMTP + Zone WebSocket PA</strong></div>
              <span className="pill-badge">Active Local Loop</span>
            </div>
          </div>

          {drilldown && (
            <div className="subpanel-note" style={{ marginTop: '16px' }}>
              <strong>{drilldown.summary.tenant_name}</strong> · {drilldown.summary.user_count} users ·{' '}
              {drilldown.summary.asset_count} assets · {drilldown.summary.inspection_count} inspections ·{' '}
              Anomaly rate {drilldown.summary.anomaly_rate}%
            </div>
          )}
        </div>
      </div>
    </section>
  )
}
