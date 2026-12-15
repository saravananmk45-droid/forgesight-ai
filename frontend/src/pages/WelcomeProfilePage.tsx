import { useState, type FormEvent } from 'react'
import { ArrowRight, BadgeCheck, Building2, CheckCircle2, Sparkles } from 'lucide-react'
import { api } from '../api'
import { ActionButton, SurfaceCard } from '../components/ui'
import type { SessionInfo, UserProfilePayload } from '../types'

const ROLE_DISPLAY: Record<string, string> = {
  platform_super_admin: 'Platform Super Admin',
  plant_admin: 'Factory / Plant Manager',
  quality_engineer: 'Quality Engineer',
  machine_operator: 'Shop-Floor Machine Operator',
  maintenance_engineer: 'Reliability / Maintenance Engineer',
  ml_engineer: 'Industrial AI / ML Engineer',
  compliance_auditor: 'Compliance Auditor',
}

export function WelcomeProfilePage({
  session,
  onSkipForNow,
  onProfileCompleted,
}: {
  session: SessionInfo
  onSkipForNow: () => void
  onProfileCompleted: (redirectTo: string) => Promise<void>
}) {
  const [fullName, setFullName] = useState(session.full_name || '')
  const [employeeId, setEmployeeId] = useState(session.employee_id || '')
  const [phoneNumber, setPhoneNumber] = useState(session.phone_number || '')
  const [department, setDepartment] = useState(session.department || '')
  const [designation, setDesignation] = useState(session.designation || '')
  const [plantId, setPlantId] = useState(session.plant_id || 'PLANT-01')
  const [shift, setShift] = useState<UserProfilePayload['shift']>(
    (session.shift as UserProfilePayload['shift']) || 'day_a',
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const primaryRole = session.roles[0] || 'machine_operator'
  const roleLabel = ROLE_DISPLAY[primaryRole] || primaryRole.replaceAll('_', ' ')

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      const res = await api.updateMyProfile({
        full_name: fullName.trim(),
        employee_id: employeeId.trim(),
        phone_number: phoneNumber.trim(),
        department: department.trim(),
        designation: designation.trim(),
        plant_id: plantId.trim() || 'PLANT-01',
        shift,
      })
      await onProfileCompleted(res.redirect_to)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save profile')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="fs-welcome-shell">
      <SurfaceCard className="fs-welcome-card">
        <div className="panel-head" style={{ marginBottom: '18px' }}>
          <div>
            <span className="role-kicker">
              <Sparkles size={16} /> WELCOME TO FORGESIGHT AI
            </span>
            <h1 style={{ margin: '6px 0 4px' }}>Welcome, {session.email || session.actor}</h1>
            <p className="muted-copy">
              Complete your industrial operator profile so zone alerts, shift escalations, and audit
              attribution carry accurate personnel metadata.
            </p>
          </div>
          <span className="fs-role-badge">
            <BadgeCheck size={17} />
            {roleLabel}
          </span>
        </div>

        <form className="register-grid-form" onSubmit={handleSubmit}>
          <div>
            <label htmlFor="prof-name">Full Name</label>
            <input
              id="prof-name"
              value={fullName}
              onChange={e => setFullName(e.target.value)}
              placeholder="e.g. Saravanan M K"
              required
            />
          </div>
          <div>
            <label htmlFor="prof-emp">Employee / Badge ID</label>
            <input
              id="prof-emp"
              value={employeeId}
              onChange={e => setEmployeeId(e.target.value)}
              placeholder="e.g. FS-ROOT-001"
              required
            />
          </div>
          <div>
            <label htmlFor="prof-phone">Phone / Mobile Number</label>
            <input
              id="prof-phone"
              type="tel"
              value={phoneNumber}
              onChange={e => setPhoneNumber(e.target.value)}
              placeholder="+91 98765 43210"
            />
          </div>
          <div>
            <label htmlFor="prof-dept">Department</label>
            <input
              id="prof-dept"
              value={department}
              onChange={e => setDepartment(e.target.value)}
              placeholder="e.g. Stamping & BIW Quality"
            />
          </div>
          <div>
            <label htmlFor="prof-desig">Designation</label>
            <input
              id="prof-desig"
              value={designation}
              onChange={e => setDesignation(e.target.value)}
              placeholder="e.g. Lead Quality Engineer"
            />
          </div>
          <div>
            <label htmlFor="prof-plant">Assigned Plant</label>
            <input
              id="prof-plant"
              value={plantId}
              onChange={e => setPlantId(e.target.value)}
              placeholder="PLANT-01"
              required
            />
          </div>
          <div className="full-span">
            <label htmlFor="prof-shift">Shift Preference</label>
            <select
              id="prof-shift"
              value={shift}
              onChange={e => setShift(e.target.value as UserProfilePayload['shift'])}
            >
              <option value="day_a">Day Shift A (06:00–14:00)</option>
              <option value="swing_b">Swing Shift B (14:00–22:00)</option>
              <option value="night_c">Night Shift C (22:00–06:00)</option>
            </select>
          </div>

          {error && (
            <div className="inline-error full-span" role="alert">
              {error}
            </div>
          )}

          <div
            className="full-span"
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '12px',
              marginTop: '10px',
              flexWrap: 'wrap',
            }}
          >
            <div className="muted-copy" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Building2 size={16} />
              Tenant: <strong>{session.tenant_id}</strong>
            </div>
            <div className="inline-actions">
              <ActionButton
                variant="secondary"
                disabled={busy}
                onClick={onSkipForNow}
              >
                Skip for Now
                <ArrowRight size={17} />
              </ActionButton>
              <ActionButton type="submit" variant="primary" disabled={busy}>
                <CheckCircle2 size={17} />
                {busy ? 'Saving Profile…' : 'Complete Profile'}
              </ActionButton>
            </div>
          </div>
        </form>
      </SurfaceCard>
    </main>
  )
}
