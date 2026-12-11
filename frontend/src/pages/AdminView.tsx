import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, Building2, Plus, UserPlus, Users } from 'lucide-react'
import { api } from '../api'
import type { RoleRecord, TenantRecord, UserAccountRecord } from '../types'
import { formatDate } from '../utils/format'
import { EmptyState, StatusBadge } from '../components/Common'

export function AdminView({
  canManageUsers,
  canManageTenants,
  onNotice,
  onError,
}: {
  canManageUsers: boolean
  canManageTenants: boolean
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [users, setUsers] = useState<UserAccountRecord[]>([])
  const [roles, setRoles] = useState<RoleRecord[]>([])
  const [tenants, setTenants] = useState<TenantRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [selectedRole, setSelectedRole] = useState('operator')

  const [tenantId, setTenantId] = useState('')
  const [tenantName, setTenantName] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const [uRows, rRows, tRows] = await Promise.all([
        canManageUsers ? api.users() : Promise.resolve([]),
        canManageUsers ? api.roles() : Promise.resolve([]),
        canManageTenants ? api.tenants() : Promise.resolve([]),
      ])
      setUsers(uRows)
      setRoles(rRows)
      setTenants(tRows)
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load administration catalog')
    } finally {
      setLoading(false)
    }
  }, [canManageTenants, canManageUsers])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function submitUser(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createUser({
        username,
        email,
        display_name: displayName,
        password,
        roles: [selectedRole],
      })
      setUsername('')
      setEmail('')
      setDisplayName('')
      setPassword('')
      onNotice(`User account '${username}' created.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create user')
    }
  }

  async function toggleUserStatus(user: UserAccountRecord) {
    onError('')
    const nextStatus = user.status === 'active' ? 'disabled' : 'active'
    try {
      await api.updateUserStatus(
        user.id,
        nextStatus,
        nextStatus === 'disabled' ? 'Disabled by workspace administrator' : 'Re-enabled by administrator',
      )
      onNotice(`User ${user.username} marked ${nextStatus}.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not update user status')
    }
  }

  async function submitTenant(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createTenant(tenantId, tenantName)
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
          <span className="eyebrow">ACCESS CONTROL & WORKSPACES</span>
          <h1>Administration</h1>
          <p>Provision local user accounts, assign RBAC roles, and inspect tenant boundaries.</p>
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
          Loading users & roles…
        </div>
      ) : (
        <>
          {canManageUsers && (
            <div className="assets-layout" style={{ marginBottom: 18 }}>
              <form className="surface asset-form" onSubmit={submitUser}>
                <div className="form-icon">
                  <UserPlus size={19} />
                </div>
                <h2>Create user account</h2>
                <p>Passwords are stored with salted scrypt; sessions reject disabled users immediately.</p>
                <label>
                  Username
                  <input value={username} onChange={e => setUsername(e.target.value)} required minLength={3} placeholder="qe.dana" />
                </label>
                <label>
                  Email
                  <input value={email} onChange={e => setEmail(e.target.value)} required type="email" placeholder="dana@plant.local" />
                </label>
                <label>
                  Display name
                  <input value={displayName} onChange={e => setDisplayName(e.target.value)} required minLength={2} placeholder="Dana QE" />
                </label>
                <label>
                  Password (min 12 chars)
                  <input value={password} onChange={e => setPassword(e.target.value)} required minLength={12} type="password" />
                </label>
                <label>
                  Primary role
                  <select value={selectedRole} onChange={e => setSelectedRole(e.target.value)}>
                    {(roles.length ? roles.filter(r => r.name !== 'platform_super_admin') : [{ id: 'op', name: 'operator', description: '' }]).map(role => (
                      <option key={role.id} value={role.name}>
                        {role.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="button primary full">
                  <Plus size={16} />
                  Create user
                </button>
              </form>

              <div className="surface asset-list">
                <div className="section-heading">
                  <div>
                    <h2>Workspace users</h2>
                    <span className="subtle">{users.length} local accounts</span>
                  </div>
                  <Users size={16} />
                </div>
                {users.length === 0 ? (
                  <EmptyState title="No local user accounts" text="Create role-scoped user accounts to enforce segregation of duties." icon={<Users size={21} />} />
                ) : (
                  users.map(u => (
                    <div className="asset-row" key={u.id}>
                      <div className="asset-copy">
                        <strong>
                          {u.display_name} ({u.username})
                        </strong>
                        <span>
                          {u.email} · {u.roles.join(', ')}
                        </span>
                      </div>
                      <StatusBadge status={u.status} />
                      <button className="button outline association-button" onClick={() => void toggleUserStatus(u)}>
                        {u.status === 'active' ? 'Disable' : 'Enable'}
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {canManageTenants && (
            <div className="assets-layout">
              <form className="surface asset-form" onSubmit={submitTenant}>
                <div className="form-icon">
                  <Building2 size={19} />
                </div>
                <h2>Provision tenant</h2>
                <p>Strictly isolates plant workspaces inside the same deployment.</p>
                <label>
                  Tenant ID
                  <input value={tenantId} onChange={e => setTenantId(e.target.value)} required minLength={2} placeholder="plant-gamma" />
                </label>
                <label>
                  Tenant name
                  <input value={tenantName} onChange={e => setTenantName(e.target.value)} required minLength={2} placeholder="Plant Gamma" />
                </label>
                <button className="button primary full">
                  <Plus size={16} />
                  Create tenant
                </button>
              </form>
              <div className="surface asset-list">
                <div className="section-heading">
                  <div>
                    <h2>Registered tenants</h2>
                    <span className="subtle">{tenants.length} tenants</span>
                  </div>
                </div>
                {tenants.map(t => (
                  <div className="asset-row" key={t.id}>
                    <div className="asset-copy">
                      <strong>{t.name}</strong>
                      <span>
                        {t.id} · Created {formatDate(t.created_at)}
                      </span>
                    </div>
                    <StatusBadge status={t.status} />
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  )
}
