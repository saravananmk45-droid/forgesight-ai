import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, Clock, Lock, ShieldCheck, Unlock } from 'lucide-react'
import { api } from '../api'
import type { OtpLockoutRecord, OtpPolicyBundle } from '../types'
import { formatDate } from '../utils/format'
import { EmptyState } from '../components/Common'

const EXPIRY_PRESETS = [
  { label: '3 minutes', value: 180 },
  { label: '4 minutes', value: 240 },
  { label: '5 minutes (Default)', value: 300 },
  { label: '10 minutes', value: 600 },
  { label: '15 minutes', value: 900 },
]

const COOLDOWN_PRESETS = [
  { label: '30 seconds', value: 30 },
  { label: '1 minute (Default)', value: 60 },
  { label: '2 minutes', value: 120 },
  { label: '5 minutes', value: 300 },
]

const LOCKOUT_PRESETS = [
  { label: '10 minutes (Default)', value: 600 },
  { label: '1 day', value: 86400 },
  { label: '2 days', value: 172800 },
]

export function OtpConfigView({
  onNotice,
  onError,
}: {
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [bundle, setBundle] = useState<OtpPolicyBundle | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [expirySeconds, setExpirySeconds] = useState(300)
  const [cooldownSeconds, setCooldownSeconds] = useState(60)
  const [maxAttempts, setMaxAttempts] = useState(3)
  const [lockoutSeconds, setLockoutSeconds] = useState(600)
  const [autoUnlock, setAutoUnlock] = useState(true)

  const syncForm = (data: OtpPolicyBundle) => {
    setBundle(data)
    setExpirySeconds(data.config.otp_expiry_seconds)
    setCooldownSeconds(data.config.resend_cooldown_seconds)
    setMaxAttempts(data.config.max_verification_attempts)
    setLockoutSeconds(data.config.lockout_duration_seconds)
    setAutoUnlock(data.config.auto_unlock_enabled)
  }

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const data = await api.otpPolicy()
      syncForm(data)
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load OTP configuration')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function submitConfig(event: FormEvent) {
    event.preventDefault()
    onError('')
    setSaving(true)
    try {
      const updated = await api.updateOtpPolicy({
        otp_expiry_seconds: expirySeconds,
        resend_cooldown_seconds: cooldownSeconds,
        max_verification_attempts: maxAttempts,
        lockout_duration_seconds: lockoutSeconds,
        auto_unlock_enabled: autoUnlock,
      })
      syncForm(updated)
      onNotice('Email OTP security policy updated.')
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not save OTP configuration')
    } finally {
      setSaving(false)
    }
  }

  async function unlockAccount(row: OtpLockoutRecord) {
    onError('')
    try {
      await api.unlockOtpAccount(row.email)
      onNotice(`Unlocked OTP authentication for ${row.email}.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not unlock account')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">SUPER ADMIN SECURITY POLICY</span>
          <h1>OTP Configuration</h1>
          <p>
            Configure dynamic Email OTP expiry, resend cooldown, verification attempt limits, and account lockout recovery.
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
          Loading OTP configuration…
        </div>
      ) : (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitConfig}>
            <div className="form-icon">
              <ShieldCheck size={19} />
            </div>
            <h2>Email OTP Policy</h2>
            <p>Applied dynamically on every new login challenge and verification check.</p>

            <label>
              OTP Expiry Preset
              <select
                aria-label="OTP Expiry Preset"
                value={EXPIRY_PRESETS.some(p => p.value === expirySeconds) ? String(expirySeconds) : 'custom'}
                onChange={e => {
                  if (e.target.value !== 'custom') setExpirySeconds(Number(e.target.value))
                }}
              >
                {EXPIRY_PRESETS.map(p => (
                  <option key={p.value} value={String(p.value)}>
                    {p.label}
                  </option>
                ))}
                <option value="custom">Custom duration</option>
              </select>
            </label>
            <label>
              OTP Expiry Duration (seconds, 60–1800)
              <input
                type="number"
                min={60}
                max={1800}
                step={30}
                value={expirySeconds}
                onChange={e => setExpirySeconds(Number(e.target.value))}
                required
              />
            </label>

            <label>
              OTP Resend Cooldown Preset
              <select
                aria-label="OTP Resend Cooldown Preset"
                value={COOLDOWN_PRESETS.some(p => p.value === cooldownSeconds) ? String(cooldownSeconds) : 'custom'}
                onChange={e => {
                  if (e.target.value !== 'custom') setCooldownSeconds(Number(e.target.value))
                }}
              >
                {COOLDOWN_PRESETS.map(p => (
                  <option key={p.value} value={String(p.value)}>
                    {p.label}
                  </option>
                ))}
                <option value="custom">Custom cooldown</option>
              </select>
            </label>
            <label>
              OTP Resend Cooldown (seconds, 15–600)
              <input
                type="number"
                min={15}
                max={600}
                step={5}
                value={cooldownSeconds}
                onChange={e => setCooldownSeconds(Number(e.target.value))}
                required
              />
            </label>

            <label>
              Maximum OTP Verification Attempts (1–10)
              <input
                type="number"
                min={1}
                max={10}
                value={maxAttempts}
                onChange={e => setMaxAttempts(Number(e.target.value))}
                required
              />
            </label>

            <label>
              Account Lockout Duration Preset
              <select
                aria-label="Account Lockout Duration Preset"
                value={LOCKOUT_PRESETS.some(p => p.value === lockoutSeconds) ? String(lockoutSeconds) : 'custom'}
                onChange={e => {
                  if (e.target.value !== 'custom') setLockoutSeconds(Number(e.target.value))
                }}
              >
                {LOCKOUT_PRESETS.map(p => (
                  <option key={p.value} value={String(p.value)}>
                    {p.label}
                  </option>
                ))}
                <option value="custom">Custom lockout duration</option>
              </select>
            </label>
            <label>
              Account Lockout Duration (seconds, 60–604800)
              <input
                type="number"
                min={60}
                max={604800}
                step={60}
                value={lockoutSeconds}
                onChange={e => setLockoutSeconds(Number(e.target.value))}
                required
              />
            </label>

            <label style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
              <input
                type="checkbox"
                checked={autoUnlock}
                onChange={e => setAutoUnlock(e.target.checked)}
                style={{ width: 'auto' }}
              />
              <span>Automatically unlock accounts after lockout duration expires</span>
            </label>

            <button className="button primary full" disabled={saving}>
              <Clock size={16} />
              {saving ? 'Saving policy…' : 'Save OTP Configuration'}
            </button>
            {bundle?.config && (
              <p className="subtle" style={{ marginTop: 10 }}>
                Last updated by <strong>{bundle.config.updated_by}</strong> on {formatDate(bundle.config.updated_at)}
              </p>
            )}
          </form>

          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Active OTP Lockouts</h2>
                <span className="subtle">{bundle?.active_lockouts.length ?? 0} locked account(s)</span>
              </div>
              <Lock size={16} />
            </div>
            {!bundle || bundle.active_lockouts.length === 0 ? (
              <EmptyState
                title="No active OTP lockouts"
                text="Accounts exceeding maximum failed OTP verification attempts appear here until their lockout duration elapses or a Super Admin unlocks them."
                icon={<Lock size={21} />}
              />
            ) : (
              bundle.active_lockouts.map(row => (
                <div className="asset-row" key={row.email}>
                  <div className="asset-copy">
                    <strong>{row.email}</strong>
                    <span>
                      {row.failed_attempts_total} failed attempt(s) · Locked until{' '}
                      {row.locked_until ? formatDate(row.locked_until) : 'manual admin unlock'}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="button outline association-button"
                    onClick={() => void unlockAccount(row)}
                  >
                    <Unlock size={14} />
                    Unlock
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </section>
  )
}
