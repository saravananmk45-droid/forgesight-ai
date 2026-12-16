import { useEffect, useState, type FormEvent } from 'react'
import { BadgeCheck, Building2, Save, ShieldCheck, User, X } from 'lucide-react'
import { api } from '../../api'
import type { SessionInfo } from '../../types'
import { ActionButton } from './ActionButton'
import { StatusBadge } from './StatusBadge'

const ROLE_LABELS: Record<string, string> = {
  platform_super_admin: 'Platform Super Admin',
  plant_admin: 'Plant Admin',
  quality_engineer: 'Quality Engineer',
  machine_operator: 'Machine Operator',
  maintenance_engineer: 'Maintenance Engineer',
  ml_engineer: 'ML Engineer',
  compliance_auditor: 'Compliance Auditor',
}

export function UserProfileDrawer({
  open,
  session,
  onClose,
  onProfileSaved,
  onNotice,
  onError,
}: {
  open: boolean
  session: SessionInfo | null
  onClose: () => void
  onProfileSaved: () => Promise<void>
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [fullName, setFullName] = useState('')
  const [employeeId, setEmployeeId] = useState('')
  const [phoneNumber, setPhoneNumber] = useState('')
  const [department, setDepartment] = useState('')
  const [designation, setDesignation] = useState('')
  const [plantId, setPlantId] = useState('PLANT-01')
  const [shift, setShift] = useState<'day_a' | 'swing_b' | 'night_c'>('day_a')
  const [busy, setBusy] = useState(false)
  const [localError, setLocalError] = useState('')

  useEffect(() => {
    if (!open || !session) return
    setFullName(session.full_name || session.actor || '')
    setEmployeeId(session.employee_id || '')
    setPhoneNumber(session.phone_number || '')
    setDepartment(session.department || '')
    setDesignation(session.designation || '')
    setPlantId(session.plant_id || 'PLANT-01')
    const rawShift = session.shift
    setShift(rawShift === 'swing_b' || rawShift === 'night_c' ? rawShift : 'day_a')
    setLocalError('')
  }, [open, session])

  useEffect(() => {
    if (!open) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !busy) onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy, onClose, open])

  if (!open || !session) return null

  const primaryRole = session.roles[0] || 'machine_operator'
  const roleLabel = ROLE_LABELS[primaryRole] || primaryRole

  async function handleSave(event: FormEvent) {
    event.preventDefault()
    if (fullName.trim().length < 2 || employeeId.trim().length < 2) {
      setLocalError('Full Name and Employee / Badge ID must each be at least 2 characters.')
      return
    }
    setBusy(true)
    setLocalError('')
    try {
      await api.updateMyProfile({
        full_name: fullName.trim(),
        employee_id: employeeId.trim(),
        phone_number: phoneNumber.trim(),
        department: department.trim(),
        designation: designation.trim(),
        plant_id: plantId.trim() || 'PLANT-01',
        shift,
      })
      await onProfileSaved()
      onNotice('Your profile details were updated in the database.')
      onClose()
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : 'Could not update user profile'
      setLocalError(msg)
      onError(msg)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="fs-drawer-backdrop" role="presentation">
      <aside
        className="fs-drawer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="user-profile-drawer-title"
      >
        <div className="panel-head">
          <div className="inline-actions">
            <User size={20} />
            <h2 id="user-profile-drawer-title" style={{ margin: 0 }}>
              Account Profile
            </h2>
          </div>
          <ActionButton variant="ghost" aria-label="Close profile drawer" disabled={busy} onClick={onClose}>
            <X size={18} />
          </ActionButton>
        </div>

        <div className="fs-interactive-card" style={{ display: 'grid', gap: '10px' }}>
          <div className="inline-actions" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
            <StatusBadge tone="brand" icon={<ShieldCheck size={16} />}>
              {roleLabel}
            </StatusBadge>
            <StatusBadge tone={session.profile_completed ? 'success' : 'warning'} icon={<BadgeCheck size={16} />}>
              {session.profile_completed ? 'Profile Verified' : 'Onboarding Pending'}
            </StatusBadge>
          </div>
          <p className="muted-copy" style={{ margin: 0 }}>
            <strong>Email:</strong> {session.email || session.actor}
          </p>
          <p className="muted-copy" style={{ margin: 0 }}>
            <Building2 size={15} style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />
            <strong>Tenant:</strong> {session.tenant_id} &bull; <strong>Zones:</strong>{' '}
            {session.zone_ids?.length ? session.zone_ids.join(', ') : 'All authorized zones'}
          </p>
        </div>

        {localError && (
          <div className="inline-error" role="alert">
            {localError}
          </div>
        )}

        <form className="stack-form" onSubmit={handleSave}>
          <label className="field-label" htmlFor="drawer-full-name">
            <span>Full Name</span>
            <input
              id="drawer-full-name"
              value={fullName}
              onChange={event => setFullName(event.target.value)}
              minLength={2}
              required
            />
          </label>
          <label className="field-label" htmlFor="drawer-employee-id">
            <span>Employee / Badge ID</span>
            <input
              id="drawer-employee-id"
              value={employeeId}
              onChange={event => setEmployeeId(event.target.value)}
              placeholder="e.g. FS-ENG-104"
              minLength={2}
              required
            />
          </label>
          <label className="field-label" htmlFor="drawer-phone">
            <span>Phone Number</span>
            <input
              id="drawer-phone"
              type="tel"
              value={phoneNumber}
              onChange={event => setPhoneNumber(event.target.value)}
              placeholder="+91 98765 43210"
            />
          </label>
          <div className="form-grid-two">
            <label className="field-label" htmlFor="drawer-department">
              <span>Department</span>
              <input
                id="drawer-department"
                value={department}
                onChange={event => setDepartment(event.target.value)}
              />
            </label>
            <label className="field-label" htmlFor="drawer-designation">
              <span>Designation</span>
              <input
                id="drawer-designation"
                value={designation}
                onChange={event => setDesignation(event.target.value)}
              />
            </label>
          </div>
          <div className="form-grid-two">
            <label className="field-label" htmlFor="drawer-plant">
              <span>Assigned Plant ID</span>
              <input
                id="drawer-plant"
                value={plantId}
                onChange={event => setPlantId(event.target.value)}
              />
            </label>
            <label className="field-label" htmlFor="drawer-shift">
              <span>Shift</span>
              <select
                id="drawer-shift"
                value={shift}
                onChange={event => setShift(event.target.value as 'day_a' | 'swing_b' | 'night_c')}
              >
                <option value="day_a">Day Shift A</option>
                <option value="swing_b">Swing Shift B</option>
                <option value="night_c">Night Shift C</option>
              </select>
            </label>
          </div>
          <div className="inline-actions" style={{ justifyContent: 'flex-end', marginTop: '8px' }}>
            <ActionButton variant="secondary" disabled={busy} onClick={onClose}>
              Cancel
            </ActionButton>
            <ActionButton type="submit" variant="primary" disabled={busy}>
              <Save size={17} />
              {busy ? 'Saving Changes…' : 'Save Changes'}
            </ActionButton>
          </div>
        </form>
      </aside>
    </div>
  )
}
