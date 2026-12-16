import { useCallback, useEffect, useState, type FormEvent } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Building2,
  FileImage,
  Layers,
  Plus,
  ShieldCheck,
  Users,
  X,
} from 'lucide-react'
import { api } from '../api'
import type {
  PlatformOverviewRecord,
  TenantDrilldownRecord,
  UserAccountRecord,
} from '../types'
import { formatDate, statusLabel } from '../utils/format'
import { EmptyState, Metric, StatusBadge } from '../components/Common'

export function AdminView({
  isSuperAdmin,
  canManageUsers,
  canManageTenants,
  onNotice,
  onError,
}: {
  isSuperAdmin: boolean
  canManageUsers: boolean
  canManageTenants: boolean
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [overview, setOverview] = useState<PlatformOverviewRecord | null>(null)
  const [users, setUsers] = useState<UserAccountRecord[]>([])
  const [selectedTenant, setSelectedTenant] = useState<TenantDrilldownRecord | null>(null)
  const [drilldownLoading, setDrilldownLoading] = useState(false)
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [tenantId, setTenantId] = useState('')
  const [tenantName, setTenantName] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      if (isSuperAdmin) {
        const [platformData, allUsers] = await Promise.all([
          api.adminOverview(),
          api.adminUsers(),
        ])
        setOverview(platformData)
        setUsers(allUsers)
      } else if (canManageUsers) {
        const tenantUsers = await api.users()
        setOverview(null)
        setUsers(tenantUsers)
      } else {
        setOverview(null)
        setUsers([])
      }
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load administration data')
    } finally {
      setLoading(false)
    }
  }, [isSuperAdmin, canManageUsers])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function inspectTenant(targetTenantId: string) {
    onError('')
    setDrilldownLoading(true)
    try {
      const detail = await api.adminTenantSummary(targetTenantId)
      setSelectedTenant(detail)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not load account summary')
    } finally {
      setDrilldownLoading(false)
    }
  }

  async function toggleUserStatus(user: UserAccountRecord) {
    onError('')
    const nextStatus = user.status === 'active' ? 'disabled' : 'active'
    try {
      await api.updateUserStatus(
        user.id,
        nextStatus,
        nextStatus === 'disabled'
          ? 'Disabled by workspace administrator'
          : 'Re-enabled by administrator',
      )
      onNotice(`Account ${user.username} marked ${nextStatus}.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not update account status')
    }
  }

  async function submitTenant(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createTenant(tenantId.trim(), tenantName.trim())
      setTenantId('')
      setTenantName('')
      onNotice('Tenant workspace created.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create tenant')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">
            {isSuperAdmin ? 'SUPER ADMIN GLOBAL PLATFORM OVERVIEW' : 'WORKSPACE USER DIRECTORY'}
          </span>
          <h1>{isSuperAdmin ? 'Global Platform Dashboard' : 'Workspace Users'}</h1>
          <p>
            {isSuperAdmin
              ? 'Authorized cross-tenant platform summary, role distribution, account performance, and audited drill-down.'
              : 'Synced Keycloak accounts within your tenant. User identities and role assignments are managed centrally in Keycloak.'}
          </p>
        </div>
      </div>

      {loadError && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {loadError}
        </div>
      )}

      {loading ? (
        <div className="screen-loading">
          <span className="spinner" />
          Loading platform metrics…
        </div>
      ) : (
        <>
          {isSuperAdmin && overview && (
            <>
              <div className="metric-grid" style={{ marginBottom: 18 }}>
                <Metric
                  label="TENANTS & ACCOUNTS"
                  value={overview.total_tenants}
                  icon={<Building2 size={18} />}
                  accent="teal"
                  foot={`${overview.active_tenants} active workspaces`}
                />
                <Metric
                  label="PLATFORM USERS"
                  value={overview.total_users}
                  icon={<Users size={18} />}
                  accent="blue"
                  foot={`${overview.active_users} active · ${overview.disabled_users} inactive`}
                />
                <Metric
                  label="PLATFORM INSPECTIONS"
                  value={overview.total_inspections}
                  icon={<FileImage size={18} />}
                  accent="amber"
                  foot={`${overview.unresolved_inspections} unresolved · ${overview.total_reviews} reviews`}
                />
                <Metric
                  label="MODELS & WORKFLOWS"
                  value={overview.open_workflows}
                  icon={<Layers size={18} />}
                  accent="green"
                  foot={`${overview.total_models} models · ${overview.total_quality_memory_entries} memory entries`}
                />
              </div>

              <div className="surface asset-list" style={{ marginBottom: 18 }}>
                <div className="section-heading">
                  <div>
                    <h2>Role-wise User Summary</h2>
                    <span className="subtle">Keycloak-synchronized RBAC role distribution</span>
                  </div>
                  <ShieldCheck size={16} />
                </div>
                <div className="table-wrap" style={{ marginTop: 8 }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>ROLE</th>
                        <th>DESCRIPTION</th>
                        <th>TOTAL USERS</th>
                        <th>ACTIVE</th>
                        <th>TENANTS</th>
                      </tr>
                    </thead>
                    <tbody>
                      {overview.role_summaries.map(r => (
                        <tr key={r.role_name}>
                          <td>
                            <strong>{r.role_name}</strong>
                          </td>
                          <td>{r.description}</td>
                          <td>{r.user_count}</td>
                          <td>{r.active_user_count}</td>
                          <td>{r.tenant_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="surface asset-list" style={{ marginBottom: 18 }}>
                <div className="section-heading">
                  <div>
                    <h2>Account & Tenant Performance Summary</h2>
                    <span className="subtle">Click Inspect Account for authorized tenant-level drill-down</span>
                  </div>
                  <Activity size={16} />
                </div>
                {overview.tenant_summaries.length === 0 ? (
                  <EmptyState
                    title="No tenants provisioned"
                    text="Create a tenant workspace below to register account boundaries."
                    icon={<Building2 size={21} />}
                  />
                ) : (
                  <div className="table-wrap" style={{ marginTop: 8 }}>
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>ACCOUNT / TENANT</th>
                          <th>STATUS</th>
                          <th>USERS</th>
                          <th>ASSETS</th>
                          <th>INSPECTIONS</th>
                          <th>ANOMALY RATE</th>
                          <th>OPEN WORKFLOWS</th>
                          <th>ACTION</th>
                        </tr>
                      </thead>
                      <tbody>
                        {overview.tenant_summaries.map(t => (
                          <tr key={t.tenant_id}>
                            <td>
                              <strong>{t.tenant_name}</strong>
                              <div className="subtle">{t.tenant_id}</div>
                            </td>
                            <td>
                              <StatusBadge status={t.status} />
                            </td>
                            <td>
                              {t.active_user_count} / {t.user_count}
                            </td>
                            <td>{t.asset_count}</td>
                            <td>
                              {t.inspection_count} ({t.unresolved_inspections} open)
                            </td>
                            <td>{t.anomaly_rate}%</td>
                            <td>{t.open_workflows}</td>
                            <td>
                              <button
                                type="button"
                                className="button outline association-button"
                                disabled={drilldownLoading}
                                onClick={() => void inspectTenant(t.tenant_id)}
                              >
                                Inspect Account
                                <ArrowRight size={14} />
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              {selectedTenant && (
                <div className="surface asset-list" style={{ marginBottom: 18 }}>
                  <div className="section-heading">
                    <div>
                      <span className="eyebrow">AUDITED ACCOUNT DRILL-DOWN</span>
                      <h2>
                        {selectedTenant.summary.tenant_name} ({selectedTenant.summary.tenant_id})
                      </h2>
                    </div>
                    <button
                      type="button"
                      className="icon-button"
                      aria-label="Close tenant summary"
                      onClick={() => setSelectedTenant(null)}
                    >
                      <X size={16} />
                    </button>
                  </div>
                  <div className="metric-grid" style={{ marginTop: 10, marginBottom: 14 }}>
                    <Metric
                      label="USERS"
                      value={selectedTenant.summary.user_count}
                      icon={<Users size={16} />}
                      accent="blue"
                      foot={`${selectedTenant.summary.active_user_count} active`}
                    />
                    <Metric
                      label="INSPECTIONS"
                      value={selectedTenant.summary.inspection_count}
                      icon={<FileImage size={16} />}
                      accent="teal"
                      foot={`${selectedTenant.summary.anomaly_rate}% anomaly rate`}
                    />
                    <Metric
                      label="REVIEWS"
                      value={selectedTenant.summary.review_count}
                      icon={<ShieldCheck size={16} />}
                      accent="green"
                      foot={`${selectedTenant.summary.unresolved_inspections} unresolved`}
                    />
                    <Metric
                      label="LEARNING & MODELS"
                      value={selectedTenant.summary.model_count}
                      icon={<Layers size={16} />}
                      accent="amber"
                      foot={`${selectedTenant.summary.dataset_count} datasets · ${selectedTenant.summary.quality_memory_count} memory`}
                    />
                  </div>
                  <div className="overview-grid">
                    <div>
                      <h3 style={{ margin: '0 0 8px', fontSize: 'var(--text-base)' }}>Assigned Accounts &amp; Roles</h3>
                      {selectedTenant.users.length === 0 ? (
                        <p className="muted">No synced users in this tenant yet.</p>
                      ) : (
                        selectedTenant.users.map(u => (
                          <div className="asset-row" key={u.id}>
                            <div className="asset-copy">
                              <strong>{u.display_name}</strong>
                              <span>
                                {u.email} · {u.roles.join(', ') || 'No role'}
                              </span>
                            </div>
                            <StatusBadge status={u.status} />
                          </div>
                        ))
                      )}
                    </div>
                    <div>
                      <h3 style={{ margin: '0 0 8px', fontSize: 'var(--text-base)' }}>Inspection &amp; Review Breakdown</h3>
                      {Object.entries(selectedTenant.by_inspection_status).map(([st, count]) => (
                        <div className="detail-value" key={`td-st-${st}`}>
                          <span>{statusLabel(st)}</span>
                          <strong>{count}</strong>
                        </div>
                      ))}
                      {Object.entries(selectedTenant.reviews_by_disposition).map(([disp, count]) => (
                        <div className="detail-value" key={`td-rev-${disp}`}>
                          <span>Review · {statusLabel(disp)}</span>
                          <strong>{count}</strong>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}

          <div className="assets-layout" style={{ marginBottom: 18 }}>
            {canManageTenants && (
              <form className="surface asset-form" onSubmit={submitTenant}>
                <div className="form-icon">
                  <Building2 size={19} />
                </div>
                <h2>Provision Tenant Account</h2>
                <p>Register an isolated tenant workspace boundary before assigning its tenant ID in Keycloak.</p>
                <label>
                  Tenant ID
                  <input
                    value={tenantId}
                    onChange={e => setTenantId(e.target.value)}
                    required
                    minLength={2}
                    placeholder="plant-gamma"
                  />
                </label>
                <label>
                  Tenant name
                  <input
                    value={tenantName}
                    onChange={e => setTenantName(e.target.value)}
                    required
                    minLength={2}
                    placeholder="Plant Gamma"
                  />
                </label>
                <button className="button primary full">
                  <Plus size={16} />
                  Create tenant
                </button>
              </form>
            )}

            <div className="surface asset-list">
              <div className="section-heading">
                <div>
                  <h2>{isSuperAdmin ? 'Platform Accounts Directory' : 'Tenant Accounts Directory'}</h2>
                  <span className="subtle">
                    {users.length} Keycloak-synced accounts (provisioned & role-managed in Keycloak)
                  </span>
                </div>
                <Users size={16} />
              </div>
              {users.length === 0 ? (
                <EmptyState
                  title="No synced user accounts"
                  text="Users appear automatically after signing in with verified Keycloak credentials and Email OTP."
                  icon={<Users size={21} />}
                />
              ) : (
                users.map(u => (
                  <div className="asset-row" key={u.id}>
                    <div className="asset-copy">
                      <strong>
                        {u.display_name} ({u.username})
                      </strong>
                      <span>
                        {u.email} · {u.tenant_id} · {u.roles.join(', ')}
                      </span>
                    </div>
                    <StatusBadge status={u.status} />
                    {!isSuperAdmin && canManageUsers && (
                      <button
                        type="button"
                        className="button outline association-button"
                        onClick={() => void toggleUserStatus(u)}
                      >
                        {u.status === 'active' ? 'Disable' : 'Enable'}
                      </button>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>

          {isSuperAdmin && overview && (
            <div className="surface asset-list">
              <div className="section-heading">
                <div>
                  <h2>Recent Platform Activity & Privileged Access Audit</h2>
                  <span className="subtle">{overview.recent_activity.length} latest events across tenants</span>
                </div>
              </div>
              <div className="table-wrap" style={{ marginTop: 8 }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>TENANT</th>
                      <th>ACTION</th>
                      <th>ACTOR</th>
                      <th>TARGET</th>
                      <th>TIMESTAMP</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.recent_activity.map(evt => (
                      <tr key={evt.id}>
                        <td>{evt.tenant_id}</td>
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
            </div>
          )}
        </>
      )}
    </section>
  )
}
