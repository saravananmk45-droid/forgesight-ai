import { useState, type FormEvent } from 'react'
import { Activity, AlertCircle, ArrowUpRight, HelpCircle, ShieldCheck } from 'lucide-react'

export function Login({
  onStartOtp,
  onOpenHelp,
  initialError = '',
}: {
  onStartOtp: (email: string, password: string) => Promise<void>
  onOpenHelp: () => void
  initialError?: string
}) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const displayError = error || initialError

  async function submitCredentials(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await onStartOtp(email.trim(), password)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sign in failed')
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
          <span className="eyebrow">INDUSTRIAL QUALITY INTELLIGENCE</span>
          <h1>
            See the signal.
            <br />
            <em>Keep people</em> in control.
          </h1>
          <p>Bring inspection evidence, process context, and quality decisions into one traceable workspace.</p>
        </div>
        <div className="login-bottom">
          <span className="status-dot" /> Protected Portal <span className="login-separator">•</span> Email OTP Verified
        </div>
      </div>
      <section className="login-panel">
        <div className="login-card">
          <div className="login-icon">
            <ShieldCheck size={22} />
          </div>
          <span className="eyebrow">KEYCLOAK IDENTITY & ROLE ACCESS</span>
          <h2>Sign in to ForgeSight AI</h2>
          <p className="muted">
            Enter your registered email address and password. A one-time verification code will be sent to your email.
          </p>
          <form onSubmit={submitCredentials} className="stack-form">
            <label htmlFor="login-email">Email Address</label>
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={event => setEmail(event.target.value)}
              placeholder="name@company.com"
              required
            />
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={event => setPassword(event.target.value)}
              placeholder="Enter your password"
              required
            />
            <button type="submit" className="button primary full" disabled={busy}>
              {busy ? 'Verifying credentials…' : 'Sign In'}
              <ArrowUpRight size={16} />
            </button>
          </form>
          <div className="login-help" style={{ marginTop: 16 }}>
            <HelpCircle size={16} />
            <span>
              Need setup help?{' '}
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
          {displayError && (
            <div className="inline-error" role="alert">
              <AlertCircle size={16} />
              {displayError}
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
