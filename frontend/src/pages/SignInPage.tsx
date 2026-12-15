import { useEffect, useState, type FormEvent } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  Eye,
  EyeOff,
  KeyRound,
  Lock,
  Mail,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react'
import { OtpCodeInput } from '../components/auth/OtpCodeInput'
import { ActionButton, SurfaceCard } from '../components/ui'
import type { OtpChallengeStartResponse, ServiceHealth } from '../types'

export function SignInPage({
  health,
  initialError = '',
  onRequestOtp,
  onVerifyOtp,
  onResendOtp,
}: {
  health: ServiceHealth | null
  initialError?: string
  onRequestOtp: (email: string, password: string) => Promise<OtpChallengeStartResponse>
  onVerifyOtp: (challengeId: string, otpCode: string, email: string) => Promise<void>
  onResendOtp: (challengeId: string) => Promise<OtpChallengeStartResponse>
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [challenge, setChallenge] = useState<OtpChallengeStartResponse | null>(null)
  const [digits, setDigits] = useState<string[]>(['', '', '', '', '', ''])
  const [expiryLeft, setExpiryLeft] = useState(0)
  const [resendLeft, setResendLeft] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [statusNote, setStatusNote] = useState('')

  useEffect(() => {
    if (!challenge) return
    const timer = window.setInterval(() => {
      setExpiryLeft(prev => (prev > 0 ? prev - 1 : 0))
      setResendLeft(prev => (prev > 0 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [challenge])

  const displayError = error || initialError

  async function handleRequestSubmit(event: FormEvent) {
    event.preventDefault()
    if (!email.trim() || !password) return
    setError('')
    setStatusNote('')
    setBusy(true)
    try {
      const normalizedEmail = email.trim().toLowerCase()
      const res = await onRequestOtp(normalizedEmail, password)
      setChallenge(res)
      setDigits(['', '', '', '', '', ''])
      setExpiryLeft(res.expires_in_seconds)
      setResendLeft(res.resend_cooldown_seconds)
      setStatusNote(`Verification code sent to ${res.masked_email}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Invalid email or password')
    } finally {
      setBusy(false)
    }
  }

  async function submitOtpCode(code: string) {
    if (!challenge || code.length !== 6 || busy) return
    setError('')
    setBusy(true)
    try {
      await onVerifyOtp(challenge.challenge_id, code, email.trim().toLowerCase())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Verification failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleVerifySubmit(event: FormEvent) {
    event.preventDefault()
    await submitOtpCode(digits.join(''))
  }

  async function handleResend() {
    if (!challenge || resendLeft > 0 || busy) return
    setError('')
    setBusy(true)
    try {
      const updated = await onResendOtp(challenge.challenge_id)
      setChallenge(updated)
      setDigits(['', '', '', '', '', ''])
      setExpiryLeft(updated.expires_in_seconds)
      setResendLeft(updated.resend_cooldown_seconds)
      setStatusNote(`A fresh 6-digit verification code was sent to ${updated.masked_email}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not resend verification code')
    } finally {
      setBusy(false)
    }
  }

  function formatTimer(seconds: number): string {
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins}:${String(secs).padStart(2, '0')}`
  }

  return (
    <main className="fs-auth-shell">
      <section className="fs-auth-hero">
        <div className="brand-lockup">
          <span className="brand-mark">
            <Activity size={24} />
          </span>
          <span>
            ForgeSight<span className="brand-ai"> AI</span>
          </span>
        </div>

        <div className="login-message">
          <span className="eyebrow" style={{ color: '#93c5fd' }}>
            INDUSTRIAL QUALITY &amp; PREDICTIVE CONTAINMENT
          </span>
          <h1 style={{ fontSize: 'clamp(34px, 4.4vw, 54px)', margin: '16px 0' }}>
            Verify identity.
            <br />
            <em>Protect every zone.</em>
          </h1>
          <p style={{ fontSize: '17px', lineHeight: 1.65, color: '#cbd5e1', maxWidth: '460px' }}>
            Email + Password verification with 6-digit numeric OTP backed by Keycloak RBAC, Google
            Gemini multimodal vision, and human-gated shop-floor containment.
          </p>
        </div>

        <div className="login-bottom" style={{ fontSize: '14px', color: '#cbd5e1' }}>
          <span className={`status-dot ${health?.status === 'ok' ? 'online' : 'offline'}`} />
          API: {health ? `${health.status.toUpperCase()} (${health.environment})` : 'Checking local API…'}
          <span className="login-separator">&bull;</span>
          Realm: forgesight-prod
        </div>
      </section>

      <section className="fs-auth-panel">
        <SurfaceCard className="fs-auth-card">
          <div className="login-icon" style={{ background: '#eff6ff', color: '#0f62fe' }}>
            <ShieldCheck size={24} />
          </div>
          <span className="role-kicker">ENTERPRISE TWO-FACTOR SIGN-IN</span>
          <h2 style={{ margin: '8px 0 8px' }}>
            {challenge ? 'Enter 6-Digit Verification Code' : 'Sign in to ForgeSight AI'}
          </h2>
          <p className="muted-copy" style={{ marginBottom: '20px' }}>
            {challenge
              ? `Enter the single-use 6-digit numeric code dispatched to ${challenge.masked_email}.`
              : 'Verify your work email and password to receive a 6-digit verification code.'}
          </p>

          {!challenge ? (
            <form onSubmit={handleRequestSubmit} className="stack-form">
              <label className="field-label" htmlFor="signin-email">
                <span>Work Email Address</span>
                <input
                  id="signin-email"
                  type="email"
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  placeholder="Enter your email address"
                  autoComplete="email"
                  required
                />
              </label>

              <label className="field-label" htmlFor="signin-password">
                <span>Password</span>
                <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                  <input
                    id="signin-password"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={e => setPassword(e.target.value)}
                    placeholder="Enter your password"
                    autoComplete="current-password"
                    style={{ paddingRight: '46px' }}
                    required
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    onClick={() => setShowPassword(prev => !prev)}
                    style={{
                      position: 'absolute',
                      right: '8px',
                      background: 'transparent',
                      border: 0,
                      padding: '6px',
                      display: 'inline-flex',
                      alignItems: 'center',
                      color: '#475569',
                      cursor: 'pointer',
                    }}
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </label>

              <ActionButton
                type="submit"
                variant="primary"
                disabled={busy}
                style={{ width: '100%', marginTop: '12px' }}
              >
                <Lock size={18} />
                {busy ? 'Verifying Credentials…' : 'Verify Credentials & Send OTP'}
              </ActionButton>
            </form>
          ) : (
            <form onSubmit={handleVerifySubmit} className="stack-form">
              <OtpCodeInput
                digits={digits}
                disabled={busy}
                onChangeDigits={setDigits}
                onComplete={code => void submitOtpCode(code)}
              />

              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  fontSize: '14px',
                  color: '#475569',
                  marginBottom: '10px',
                }}
              >
                <span>Expires in: <strong>{formatTimer(expiryLeft)}</strong></span>
                <button
                  type="button"
                  className="text-button"
                  style={{ fontSize: '14px' }}
                  onClick={() => {
                    setChallenge(null)
                    setError('')
                    setStatusNote('')
                  }}
                >
                  <ArrowLeft size={15} /> Change Email
                </button>
              </div>

              <ActionButton
                type="submit"
                variant="primary"
                disabled={busy || digits.join('').length !== 6}
                style={{ width: '100%' }}
              >
                <KeyRound size={18} />
                {busy ? 'Verifying Code…' : 'Verify & Sign In'}
              </ActionButton>

              <ActionButton
                variant="secondary"
                disabled={busy || resendLeft > 0}
                onClick={() => void handleResend()}
                style={{ width: '100%' }}
              >
                <RefreshCw size={17} />
                {resendLeft > 0 ? `Resend Code in ${resendLeft}s` : 'Resend Code'}
              </ActionButton>
            </form>
          )}

          {statusNote && (
            <div className="subpanel-note" style={{ marginTop: '16px' }} role="status">
              <Mail size={15} style={{ verticalAlign: 'text-bottom', marginRight: '6px' }} />
              {statusNote}
            </div>
          )}

          {displayError && (
            <div className="inline-error" role="alert" style={{ marginTop: '16px', fontSize: '14px' }}>
              <AlertCircle size={18} />
              <span>{displayError}</span>
            </div>
          )}
        </SurfaceCard>
      </section>
    </main>
  )
}
