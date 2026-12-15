import { useState, type FormEvent } from 'react'
import { Activity, AlertCircle, ArrowUpRight, KeyRound, ShieldCheck, UserPlus } from 'lucide-react'
import { redirectToKeycloakSso } from '../auth/keycloakAuth'
import type { CanonicalRole, ServiceHealth } from '../types'

const DEMO_ROLES: Array<{ role: CanonicalRole; label: string; email: string }> = [
  { role: 'machine_operator', label: 'Machine Operator', email: 'operator@forgesight.local' },
  { role: 'quality_engineer', label: 'Quality Engineer', email: 'qe@forgesight.local' },
  { role: 'maintenance_engineer', label: 'Maintenance Eng.', email: 'maint@forgesight.local' },
  { role: 'plant_admin', label: 'Plant Admin', email: 'plantadmin@forgesight.local' },
  { role: 'ml_engineer', label: 'ML Engineer', email: 'ml@forgesight.local' },
  { role: 'compliance_auditor', label: 'Compliance Auditor', email: 'auditor@forgesight.local' },
  { role: 'platform_super_admin', label: 'Super Admin', email: 'superadmin@forgesight.local' },
]

export function SignInPage({
  health,
  oidcConfig,
  initialError = '',
  onLocalCredentialLogin,
  onStartOtp,
  onQuickRoleLogin,
  onOpenRegister,
}: {
  health: ServiceHealth | null
  oidcConfig: { auth_mode: string; oidc_enabled: boolean; issuer_url: string | null; client_id: string | null } | null
  initialError?: string
  onLocalCredentialLogin: (username: string, password: string) => Promise<void>
  onStartOtp: (email: string, password: string) => Promise<void>
  onQuickRoleLogin: (role: CanonicalRole) => Promise<void>
  onOpenRegister: () => void
}) {
  const [identifier, setIdentifier] = useState('')
  const [password, setPassword] = useState('')
  const [authMethod, setAuthMethod] = useState<'local' | 'otp'>('local')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const displayError = error || initialError

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (authMethod === 'otp') {
        await onStartOtp(identifier.trim(), password)
      } else {
        await onLocalCredentialLogin(identifier.trim(), password)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sign-in failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleQuickSwitch(role: CanonicalRole) {
    setError('')
    setBusy(true)
    try {
      await onQuickRoleLogin(role)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Quick local role login failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login-shell">
      <div className="login-visual">
        <div className="brand-lockup">
          <span className="brand-mark">
            <Activity size={24} />
          </span>
          <span>
            ForgeSight<span className="brand-ai"> AI</span>
          </span>
        </div>
        <div className="login-message">
          <span className="eyebrow">INDUSTRIAL QUALITY &amp; BREAKDOWN PREVENTION</span>
          <h1>
            See the crack.
            <br />
            <em>Stop the failure</em> in under 2 seconds.
          </h1>
          <p>
            Dual multimodal live RTSP &amp; video intelligence powered by Google Gemini, Keycloak 7-Role RBAC,
            and human-gated shop-floor containment.
          </p>
        </div>
        <div className="login-bottom">
          <span className={`status-dot ${health ? 'online' : 'offline'}`} />
          API: {health ? `${health.status.toUpperCase()} (${health.environment})` : 'Checking local API…'}
          <span className="login-separator">•</span>
          Realm: forgesight-prod
        </div>
      </div>

      <section className="login-panel">
        <div className="login-card">
          <div className="login-icon">
            <ShieldCheck size={24} />
          </div>
          <span className="eyebrow">KEYCLOAK OIDC &amp; LOCAL WORKSPACE ACCESS</span>
          <h2>Sign in to ForgeSight AI</h2>

          <button
            type="button"
            className="button primary full sso-button"
            onClick={() =>
              void redirectToKeycloakSso(
                oidcConfig?.issuer_url ?? undefined,
                oidcConfig?.client_id ?? undefined,
              )
            }
          >
            <KeyRound size={18} />
            Sign In with Keycloak SSO (forgesight-prod)
          </button>

          <div className="auth-divider">
            <span>or sign in with local credentials</span>
          </div>

          <div className="auth-mode-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={authMethod === 'local'}
              className={`tab-pill ${authMethod === 'local' ? 'active' : ''}`}
              onClick={() => setAuthMethod('local')}
            >
              Local Account
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={authMethod === 'otp'}
              className={`tab-pill ${authMethod === 'otp' ? 'active' : ''}`}
              onClick={() => setAuthMethod('otp')}
            >
              Keycloak Email OTP
            </button>
          </div>

          <form onSubmit={handleSubmit} className="stack-form">
            <label htmlFor="signin-id">
              {authMethod === 'otp' ? 'Work Email Address' : 'Employee ID / Username'}
            </label>
            <input
              id="signin-id"
              type={authMethod === 'otp' ? 'email' : 'text'}
              value={identifier}
              onChange={e => setIdentifier(e.target.value)}
              placeholder={authMethod === 'otp' ? 'qe@forgesight.local' : 'op.weld'}
              required
            />
            <label htmlFor="signin-pw">Password</label>
            <input
              id="signin-pw"
              type="password"
              value={password}
              onChange={e => setPassword(e.target.value)}
              placeholder="Enter your password"
              required
            />
            <button type="submit" className="button secondary full" disabled={busy}>
              {busy ? 'Authenticating…' : authMethod === 'otp' ? 'Send Verification OTP' : 'Sign In Locally'}
              <ArrowUpRight size={18} />
            </button>
          </form>

          <div className="quick-role-box">
            <span className="meta-label">Local E2E Role Quick-Switcher (Dev Mode)</span>
            <div className="quick-role-grid">
              {DEMO_ROLES.map(item => (
                <button
                  key={item.role}
                  type="button"
                  className="role-chip-btn"
                  disabled={busy}
                  onClick={() => void handleQuickSwitch(item.role)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          </div>

          <div className="auth-footer-link">
            <button type="button" className="button ghost full" onClick={onOpenRegister}>
              <UserPlus size={18} />
              New Personnel? Create Account / Request Plant Access
            </button>
          </div>

          {displayError && (
            <div className="inline-error" role="alert">
              <AlertCircle size={18} />
              <span>{displayError}</span>
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
