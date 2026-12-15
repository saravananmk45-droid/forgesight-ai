import { useEffect, useState, type FormEvent } from 'react'
import { Activity, AlertCircle, ArrowLeft, ArrowUpRight, HelpCircle, MailCheck, RefreshCw } from 'lucide-react'
import type { OtpChallengeStartResponse } from '../types'

function formatCountdown(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds))
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

export function VerifyOtpPage({
  challenge,
  onVerifyOtp,
  onResendOtp,
  onBackToSignIn,
  onOpenHelp,
}: {
  challenge: OtpChallengeStartResponse
  onVerifyOtp: (challengeId: string, otpCode: string) => Promise<void>
  onResendOtp: (challengeId: string) => Promise<OtpChallengeStartResponse>
  onBackToSignIn: () => void
  onOpenHelp: () => void
}) {
  const [activeChallenge, setActiveChallenge] = useState<OtpChallengeStartResponse>(challenge)
  const [otpCode, setOtpCode] = useState('')
  const [expiryRemaining, setExpiryRemaining] = useState(challenge.expires_in_seconds)
  const [cooldownRemaining, setCooldownRemaining] = useState(challenge.resend_cooldown_seconds)
  const [notice, setNotice] = useState(
    `A 6-digit verification code was sent to ${challenge.masked_email}.`,
  )
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setActiveChallenge(challenge)
    setExpiryRemaining(challenge.expires_in_seconds)
    setCooldownRemaining(challenge.resend_cooldown_seconds)
    setOtpCode('')
    setNotice(`A 6-digit verification code was sent to ${challenge.masked_email}.`)
    setError('')
  }, [challenge])

  useEffect(() => {
    const timer = window.setInterval(() => {
      setExpiryRemaining(prev => (prev > 0 ? prev - 1 : 0))
      setCooldownRemaining(prev => (prev > 0 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [activeChallenge.challenge_id])

  async function submitOtp(event: FormEvent) {
    event.preventDefault()
    if (expiryRemaining === 0) {
      setError('Verification code has expired. Request a new OTP code or sign in again.')
      return
    }
    setError('')
    setNotice('')
    setBusy(true)
    try {
      await onVerifyOtp(activeChallenge.challenge_id, otpCode.trim())
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'OTP verification failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleResend() {
    if (cooldownRemaining > 0) return
    setError('')
    setNotice('')
    setBusy(true)
    try {
      const updated = await onResendOtp(activeChallenge.challenge_id)
      setActiveChallenge(updated)
      setExpiryRemaining(updated.expires_in_seconds)
      setCooldownRemaining(updated.resend_cooldown_seconds)
      setOtpCode('')
      setNotice(`A new 6-digit verification code was sent to ${updated.masked_email}.`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not resend verification code')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login-shell">
      <div className="login-visual">
        <div className="brand-lockup">
          <span className="brand-mark">
            <Activity size={22} />
          </span>
          <span>
            ForgeSight<span className="brand-ai"> AI</span>
          </span>
        </div>
        <div className="login-message">
          <span className="eyebrow">EMAIL ONE-TIME VERIFICATION</span>
          <h1>
            Verify your
            <br />
            <em>registered email</em>.
          </h1>
          <p>
            Authentication requires a single-use code sent to your Keycloak-verified address before accessing your role
            workspace.
          </p>
        </div>
        <div className="login-bottom">
          <span className="status-dot" /> Expires in {formatCountdown(expiryRemaining)}{' '}
          <span className="login-separator">•</span> Max attempts: {activeChallenge.max_attempts}
        </div>
      </div>
      <section className="login-panel">
        <div className="login-card">
          <div className="login-icon">
            <MailCheck size={22} />
          </div>
          <span className="eyebrow">STEP 2 OF 2 · EMAIL OTP VERIFICATION</span>
          <h2>Enter verification code</h2>
          <p className="muted">
            Code sent to <strong>{activeChallenge.masked_email}</strong>. Remaining time:{' '}
            <strong>{formatCountdown(expiryRemaining)}</strong>.
          </p>
          <form onSubmit={submitOtp} className="stack-form">
            <label htmlFor="login-otp">6-digit Email OTP</label>
            <input
              id="login-otp"
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={otpCode}
              onChange={event => setOtpCode(event.target.value.replace(/\D+/g, '').slice(0, 6))}
              placeholder="Enter 6-digit code"
              required
            />
            <button type="submit" className="button primary full" disabled={busy || otpCode.length !== 6 || expiryRemaining === 0}>
              {busy ? 'Verifying OTP…' : 'Verify OTP'}
              <ArrowUpRight size={16} />
            </button>
            <div style={{ display: 'flex', gap: '8px', marginTop: '4px' }}>
              <button
                type="button"
                className="button outline"
                style={{ flex: 1 }}
                disabled={busy || cooldownRemaining > 0}
                onClick={() => void handleResend()}
              >
                <RefreshCw size={15} />
                {cooldownRemaining > 0 ? `Resend in ${cooldownRemaining}s` : 'Resend OTP'}
              </button>
              <button type="button" className="button outline" disabled={busy} onClick={onBackToSignIn}>
                <ArrowLeft size={15} />
                Back to Sign In
              </button>
            </div>
          </form>
          {notice && (
            <div className="login-help" role="status" style={{ marginTop: 12 }}>
              <MailCheck size={16} />
              <span>{notice}</span>
            </div>
          )}
          {error && (
            <div className="inline-error" role="alert">
              <AlertCircle size={16} />
              {error}
            </div>
          )}
          <div className="login-help" style={{ marginTop: 14 }}>
            <HelpCircle size={16} />
            <span>
              Trouble receiving your code?{' '}
              <button
                type="button"
                className="text-button"
                style={{ padding: 0, textDecoration: 'underline', fontWeight: 600 }}
                onClick={onOpenHelp}
              >
                How to Sign In?
              </button>
            </span>
          </div>
        </div>
      </section>
    </main>
  )
}
