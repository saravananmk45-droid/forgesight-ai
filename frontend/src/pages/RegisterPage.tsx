import { useState, type FormEvent } from 'react'
import { AlertCircle, ArrowLeft, CheckCircle2, UserPlus } from 'lucide-react'
import { api } from '../api'
import type { CanonicalRole } from '../types'

const ROLE_OPTIONS: Array<{ value: Exclude<CanonicalRole, 'platform_super_admin'>; label: string }> = [
  { value: 'machine_operator', label: 'Machine Operator (Zone HMI)' },
  { value: 'quality_engineer', label: 'Quality Engineer (Investigations & Approvals)' },
  { value: 'maintenance_engineer', label: 'Maintenance Engineer (Telemetry & Simulator)' },
  { value: 'plant_admin', label: 'Plant Admin (Assets, Streams & Terminals)' },
  { value: 'ml_engineer', label: 'AI / ML Engineer (Datasets & Models)' },
  { value: 'compliance_auditor', label: 'Compliance Auditor (Read-Only Ledger)' },
]

export function RegisterPage({ onBackToSignIn }: { onBackToSignIn: () => void }) {
  const [fullName, setFullName] = useState('')
  const [email, setEmail] = useState('')
  const [employeeId, setEmployeeId] = useState('')
  const [password, setPassword] = useState('')
  const [requestedRole, setRequestedRole] =
    useState<Exclude<CanonicalRole, 'platform_super_admin'>>('machine_operator')
  const [plantId, setPlantId] = useState('PLANT-01')
  const [zonesText, setZonesText] = useState('ZONE-STAMP-01, ZONE-WELD-02')
  const [shift, setShift] = useState<'day_a' | 'swing_b' | 'night_c'>('day_a')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [createdUsername, setCreatedUsername] = useState('')

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const created = await api.registerAccount({
        full_name: fullName.trim(),
        email: email.trim(),
        employee_id: employeeId.trim(),
        password,
        requested_role: requestedRole,
        plant_id: plantId.trim() || 'PLANT-01',
        zone_ids: zonesText
          .split(',')
          .map(z => z.trim())
          .filter(Boolean),
        shift,
      })
      setCreatedUsername(created.username)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Account registration failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="register-shell">
      <div className="register-card fs-card">
        <div className="card-header-row">
          <div className="card-title-group">
            <UserPlus size={24} />
            <div>
              <span className="eyebrow">FORGESIGHT PERSONNEL ONBOARDING</span>
              <h1>Create Workspace Account</h1>
            </div>
          </div>
          <button type="button" className="button ghost" onClick={onBackToSignIn}>
            <ArrowLeft size={18} />
            Back to Sign In
          </button>
        </div>

        {createdUsername ? (
          <div className="register-success" role="status">
            <CheckCircle2 size={24} />
            <div>
              <h3>Account Provisioned Successfully</h3>
              <p>
                Username <strong>{createdUsername}</strong> has been registered with role{' '}
                <strong>{requestedRole}</strong>. You can now sign in on the login page.
              </p>
              <button type="button" className="button primary" onClick={onBackToSignIn}>
                Proceed to Sign In
              </button>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="register-grid-form">
            <div>
              <label htmlFor="reg-name">Full Name</label>
              <input
                id="reg-name"
                value={fullName}
                onChange={e => setFullName(e.target.value)}
                placeholder="e.g. Priya Sharma"
                required
              />
            </div>
            <div>
              <label htmlFor="reg-email">Work Email</label>
              <input
                id="reg-email"
                type="email"
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="priya@plant.local"
                required
              />
            </div>
            <div>
              <label htmlFor="reg-emp">Employee ID (Username)</label>
              <input
                id="reg-emp"
                value={employeeId}
                onChange={e => setEmployeeId(e.target.value)}
                placeholder="emp.priya"
                required
              />
            </div>
            <div>
              <label htmlFor="reg-pw">Password (min 12 chars)</label>
              <input
                id="reg-pw"
                type="password"
                minLength={12}
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder="At least 12 characters"
                required
              />
            </div>
            <div>
              <label htmlFor="reg-role">Requested Industry Role</label>
              <select
                id="reg-role"
                value={requestedRole}
                onChange={e =>
                  setRequestedRole(e.target.value as Exclude<CanonicalRole, 'platform_super_admin'>)
                }
              >
                {ROLE_OPTIONS.map(opt => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="reg-shift">Shift Assignment</label>
              <select
                id="reg-shift"
                value={shift}
                onChange={e => setShift(e.target.value as 'day_a' | 'swing_b' | 'night_c')}
              >
                <option value="day_a">Day Shift A (06:00–14:00)</option>
                <option value="swing_b">Swing Shift B (14:00–22:00)</option>
                <option value="night_c">Night Shift C (22:00–06:00)</option>
              </select>
            </div>
            <div>
              <label htmlFor="reg-plant">Plant ID</label>
              <input
                id="reg-plant"
                value={plantId}
                onChange={e => setPlantId(e.target.value)}
                placeholder="PLANT-01"
              />
            </div>
            <div>
              <label htmlFor="reg-zones">Authorized Zone IDs (comma-separated)</label>
              <input
                id="reg-zones"
                value={zonesText}
                onChange={e => setZonesText(e.target.value)}
                placeholder="ZONE-STAMP-01, ZONE-WELD-02"
              />
            </div>

            {error && (
              <div className="inline-error full-span" role="alert">
                <AlertCircle size={18} />
                <span>{error}</span>
              </div>
            )}

            <div className="full-span">
              <button type="submit" className="button primary large" disabled={busy}>
                {busy ? 'Registering Account…' : 'Register Account'}
              </button>
            </div>
          </form>
        )}
      </div>
    </main>
  )
}
