import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { CheckCircle2, Eye, EyeOff, KeyRound, RefreshCw, ShieldCheck, UserPlus, Users } from 'lucide-react'
import { api } from '../api'
import { ActionButton, FilterBar, KpiCard, PageShell, SurfaceCard } from '../components/ui'
import type { CanonicalRole, UserAccountRecord } from '../types'
import { formatDate } from '../utils/format'

const ROLE_CARDS: Array<{
  role: CanonicalRole
  title: string
  permissionsSummary: string
}> = [
  {
    role: 'platform_super_admin',
    title: 'Platform Super Admin',
    permissionsSummary: 'Provision users/tenants, sync Keycloak realm, monitor global health',
  },
  {
    role: 'plant_admin',
    title: 'Plant Admin',
    permissionsSummary: 'Plant -> Line -> Zone -> Machine hierarchy, streams & PA terminals',
  },
  {
    role: 'quality_engineer',
    title: 'Quality Engineer',
    permissionsSummary: 'Dispositions, root-cause investigations, Fingerprints & SoD approvals',
  },
  {
    role: 'machine_operator',
    title: 'Machine Operator',
    permissionsSummary: 'Live Zone HMI, TTS stop containment ack, media upload & sensor linking',
  },
  {
    role: 'maintenance_engineer',
    title: 'Maintenance Engineer',
    permissionsSummary: 'Pre-breakdown drift alerts, calibration logs & What-If simulator',
  },
  {
    role: 'ml_engineer',
    title: 'ML Engineer',
    permissionsSummary: 'Dataset curation, model evaluation, drift monitor & SoD submission',
  },
  {
    role: 'compliance_auditor',
    title: 'Compliance Auditor',
    permissionsSummary: 'Strictly read-only SHA-256 ledger, SLA metrics & compliance exports',
  },
]

export function CreateRoleUserPage({
  onNotice,
  onError,
}: {
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [users, setUsers] = useState<UserAccountRecord[]>([])
  const [email, setEmail] = useState('')
  const [fullName, setFullName] = useState('')
  const [initialPassword, setInitialPassword] = useState('')
  const [showInitialPassword, setShowInitialPassword] = useState(false)
  const [selectedRole, setSelectedRole] = useState<CanonicalRole>('quality_engineer')
  const [plantId, setPlantId] = useState('PLANT-01')
  const [zonesText, setZonesText] = useState('ZONE-STAMP-01, ZONE-WELD-02')
  const [department, setDepartment] = useState('Manufacturing Quality')
  const [shift, setShift] = useState<'day_a' | 'swing_b' | 'night_c'>('day_a')
  const [userSearch, setUserSearch] = useState('')
  const [roleFilter, setRoleFilter] = useState('')
  const [syncFilter, setSyncFilter] = useState('')
  const [userPage, setUserPage] = useState(0)
  const [busy, setBusy] = useState(false)

  const filteredUsers = useMemo(() => {
    const q = userSearch.trim().toLowerCase()
    return users.filter(u => {
      if (roleFilter && !u.roles.includes(roleFilter)) return false
      const syncState = u.keycloak_sync_status || 'pending'
      if (syncFilter && syncState !== syncFilter) return false
      if (q && !`${u.email} ${u.display_name} ${u.plant_id || ''}`.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [roleFilter, syncFilter, userSearch, users])

  const usersPageSize = 10
  const pagedUsers = filteredUsers.slice(userPage * usersPageSize, (userPage + 1) * usersPageSize)

  const loadUsers = useCallback(async () => {
    try {
      const rows = await api.adminUsers()
      setUsers(rows)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not load provisioned users')
    }
  }, [onError])

  useEffect(() => {
    void loadUsers()
  }, [loadUsers])

  async function handleProvision(event: FormEvent) {
    event.preventDefault()
    if (!email.trim() || !fullName.trim() || initialPassword.length < 8) return
    setBusy(true)
    try {
      const created = await api.provisionAdminUser({
        email: email.trim().toLowerCase(),
        full_name: fullName.trim(),
        password: initialPassword,
        role: selectedRole,
        plant_id: plantId.trim() || 'PLANT-01',
        zone_ids: zonesText
          .split(',')
          .map(z => z.trim())
          .filter(Boolean),
        department: department.trim() || 'Shop Floor Operations',
        shift,
      })
      setEmail('')
      setFullName('')
      setInitialPassword('')
      const syncState = created.keycloak_sync_status ?? 'pending'
      const syncDetail = created.keycloak_sync_detail ? ` (${created.keycloak_sync_detail})` : ''
      if (syncState === 'failed') {
        onError(`User ${created.email} saved in DB, but Keycloak sync failed${syncDetail}.`)
      } else {
        onNotice(
          `Provisioned ${created.email} (${created.roles[0]}) — Keycloak sync: ${syncState.toUpperCase()}${syncDetail}.`,
        )
      }
      await loadUsers()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not provision user')
    } finally {
      setBusy(false)
    }
  }

  async function handleResync(userId: string) {
    setBusy(true)
    try {
      const updated = await api.resyncAdminUserKeycloak(userId)
      const syncState = updated.keycloak_sync_status ?? 'pending'
      const syncDetail = updated.keycloak_sync_detail ? ` — ${updated.keycloak_sync_detail}` : ''
      if (syncState === 'failed') {
        onError(`Keycloak resync failed for ${updated.email}${syncDetail}`)
      } else {
        onNotice(`Keycloak sync for ${updated.email}: ${syncState.toUpperCase()}${syncDetail}`)
      }
      await loadUsers()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Keycloak resync failed')
    } finally {
      setBusy(false)
    }
  }

  const syncedCount = users.filter(u => u.keycloak_sync_status === 'synced').length
  const completedCount = users.filter(u => u.profile_completed).length

  return (
    <PageShell
      kicker="PLATFORM SUPER ADMIN • IAM & KEYCLOAK PROVISIONING"
      title="Create Users & Assign Roles"
      subtitle="Provision personnel with one of the 7 canonical industry roles, store DB RBAC assignments, and synchronize identities to Keycloak (forgesight-prod)."
      actions={
        <ActionButton variant="secondary" onClick={() => void loadUsers()} disabled={busy}>
          <RefreshCw size={17} /> Refresh Directory
        </ActionButton>
      }
    >
      <div className="kpi-grid-four">
        <KpiCard label="Total Provisioned" value={users.length} hint="Active DB RBAC records" icon={<Users size={18} />} />
        <KpiCard label="Keycloak Synced" value={syncedCount} hint={`${users.length - syncedCount} pending local sync`} icon={<KeyRound size={18} />} />
        <KpiCard label="Profiles Completed" value={completedCount} hint="Completed /welcome onboarding" icon={<CheckCircle2 size={18} />} />
        <KpiCard label="Canonical Roles" value={ROLE_CARDS.length} hint="SoD enforced across API" icon={<ShieldCheck size={18} />} />
      </div>

      <SurfaceCard>
        <div className="panel-head" style={{ marginBottom: '14px' }}>
          <h3><UserPlus size={20} /> Provision New User &amp; Assign Role</h3>
        </div>
        <form className="stack-form" onSubmit={handleProvision}>
          <div className="form-grid-two">
            <label className="field-label">
              <span>Work Email Address</span>
              <input
                type="email"
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="engineer@forgesight.local"
                required
              />
            </label>
            <label className="field-label">
              <span>Full Name</span>
              <input
                value={fullName}
                onChange={e => setFullName(e.target.value)}
                placeholder="Priya Nair"
                required
              />
            </label>
            <label className="field-label" htmlFor="prov-password">
              <span>Initial Password (min 8 chars)</span>
              <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                <input
                  id="prov-password"
                  type={showInitialPassword ? 'text' : 'password'}
                  minLength={8}
                  value={initialPassword}
                  onChange={e => setInitialPassword(e.target.value)}
                  placeholder="Set initial password (min 8 chars)"
                  style={{ paddingRight: '44px' }}
                  required
                />
                <button
                  type="button"
                  aria-label={showInitialPassword ? 'Hide initial password' : 'Show initial password'}
                  onClick={() => setShowInitialPassword(p => !p)}
                  style={{
                    position: 'absolute',
                    right: '8px',
                    background: 'transparent',
                    border: 0,
                    padding: '6px',
                    cursor: 'pointer',
                    color: '#475569',
                  }}
                >
                  {showInitialPassword ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </label>
            <label className="field-label">
              <span>Assigned Plant ID</span>
              <input value={plantId} onChange={e => setPlantId(e.target.value)} required />
            </label>
            <label className="field-label">
              <span>Zone IDs (comma-separated)</span>
              <input value={zonesText} onChange={e => setZonesText(e.target.value)} />
            </label>
            <label className="field-label">
              <span>Department</span>
              <input value={department} onChange={e => setDepartment(e.target.value)} />
            </label>
            <label className="field-label">
              <span>Shift</span>
              <select value={shift} onChange={e => setShift(e.target.value as 'day_a' | 'swing_b' | 'night_c')}>
                <option value="day_a">Day Shift A</option>
                <option value="swing_b">Swing Shift B</option>
                <option value="night_c">Night Shift C</option>
              </select>
            </label>
          </div>

          <div style={{ marginTop: '8px' }}>
            <span className="meta-label" style={{ marginBottom: '8px' }}>
              Select Canonical Industry Role ({selectedRole})
            </span>
            <div className="fs-role-grid">
              {ROLE_CARDS.map(card => (
                <button
                  key={card.role}
                  type="button"
                  className={`fs-role-option ${selectedRole === card.role ? 'selected' : ''}`}
                  onClick={() => setSelectedRole(card.role)}
                >
                  <strong>{card.title}</strong>
                  <span className="muted-copy">{card.permissionsSummary}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="inline-actions" style={{ marginTop: '12px' }}>
            <ActionButton type="submit" variant="primary" disabled={busy}>
              <UserPlus size={18} />
              {busy ? 'Provisioning & Syncing…' : 'Create User & Sync to Keycloak'}
            </ActionButton>
          </div>
        </form>
      </SurfaceCard>

      <SurfaceCard>
        <div className="panel-head" style={{ marginBottom: '12px' }}>
          <h3><Users size={20} /> Provisioned Users &amp; Keycloak Sync Directory ({filteredUsers.length})</h3>
        </div>
        <FilterBar
          searchValue={userSearch}
          onSearchChange={v => {
            setUserSearch(v)
            setUserPage(0)
          }}
          searchLabel="Search Directory"
          searchPlaceholder="Search email, name, or plant…"
          selects={[
            {
              id: 'cu-role-filter',
              label: 'Role',
              value: roleFilter,
              onChange: v => {
                setRoleFilter(v)
                setUserPage(0)
              },
              options: [
                { value: '', label: 'All 7 Roles' },
                ...ROLE_CARDS.map(card => ({ value: card.role, label: card.title })),
              ],
            },
            {
              id: 'cu-sync-filter',
              label: 'Keycloak Sync',
              value: syncFilter,
              onChange: v => {
                setSyncFilter(v)
                setUserPage(0)
              },
              options: [
                { value: '', label: 'All Sync States' },
                { value: 'synced', label: 'Synced' },
                { value: 'pending', label: 'Pending' },
                { value: 'failed', label: 'Failed' },
              ],
            },
          ]}
          onReset={() => {
            setUserSearch('')
            setRoleFilter('')
            setSyncFilter('')
            setUserPage(0)
          }}
        />
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Work Email &amp; Name</th>
                <th>Assigned Role</th>
                <th>Plant / Shift</th>
                <th>Keycloak Sync</th>
                <th>Onboarding</th>
                <th>Provisioned</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {pagedUsers.map(u => {
                const syncState = u.keycloak_sync_status || 'pending'
                return (
                  <tr key={u.id}>
                    <td>
                      <strong>{u.email}</strong>
                      <div className="muted-copy">{u.display_name}</div>
                    </td>
                    <td>
                      <span className="fs-role-badge">{u.roles[0] || 'unassigned'}</span>
                    </td>
                    <td>{u.plant_id || 'PLANT-01'} · {u.shift || 'day_a'}</td>
                    <td>
                      <span className={`fs-sync-pill ${syncState}`}>
                        {syncState.toUpperCase()}
                      </span>
                    </td>
                    <td>{u.profile_completed ? 'Profile Completed' : 'Pending /welcome'}</td>
                    <td>{formatDate(u.created_at)}</td>
                    <td>
                      <ActionButton
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void handleResync(u.id)}
                      >
                        <RefreshCw size={15} /> Sync
                      </ActionButton>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <div className="pagination-controls">
          <span>
            Showing {filteredUsers.length ? userPage * usersPageSize + 1 : 0}–
            {Math.min((userPage + 1) * usersPageSize, filteredUsers.length)} of {filteredUsers.length} user(s)
          </span>
          <div className="inline-actions">
            <ActionButton
              variant="secondary"
              disabled={userPage === 0}
              onClick={() => setUserPage(p => Math.max(0, p - 1))}
            >
              Previous
            </ActionButton>
            <ActionButton
              variant="secondary"
              disabled={(userPage + 1) * usersPageSize >= filteredUsers.length}
              onClick={() => setUserPage(p => p + 1)}
            >
              Next
            </ActionButton>
          </div>
        </div>
      </SurfaceCard>
    </PageShell>
  )
}
