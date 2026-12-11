import { useEffect, useState, type FormEvent } from 'react'
import { Activity, AlertCircle, ArrowUpRight, CircleHelp, KeyRound, ShieldCheck } from 'lucide-react'
import type { OidcPublicConfig } from '../types'

export function Login({
  onLoginKey,
  onLoginUser,
  onLoginKeycloak,
  oidcConfig,
  initialError = '',
}: {
  onLoginKey: (key: string) => Promise<void>
  onLoginUser: (username: string, password: string) => Promise<void>
  onLoginKeycloak?: () => Promise<void>
  oidcConfig?: OidcPublicConfig | null
  initialError?: string
}) {
  const [mode, setMode] = useState<'key' | 'user'>('key')
  const [key, setKey] = useState('')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState(initialError)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    setError(initialError)
  }, [initialError])

  const oidcEnabled = Boolean(oidcConfig?.oidc_enabled && onLoginKeycloak)
  const showLocalForms = oidcConfig?.auth_mode !== 'keycloak'

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (mode === 'key') {
        await onLoginKey(key)
      } else {
        await onLoginUser(username, password)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Sign in failed')
    } finally {
      setBusy(false)
    }
  }

  async function submitKeycloak() {
    if (!onLoginKeycloak) return
    setError('')
    setBusy(true)
    try {
      await onLoginKeycloak()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Keycloak sign-in failed')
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
          <span className="status-dot" /> Configured API environment <span className="login-separator">•</span> Advisory mode
        </div>
      </div>
      <section className="login-panel">
        <div className="login-card">
          <div className="login-icon">
            <ShieldCheck size={22} />
          </div>
          <span className="eyebrow">WELCOME BACK</span>
          <h2>Sign in to your workspace</h2>
          <p className="muted">
            {oidcEnabled && !showLocalForms
              ? 'Authenticate through your configured Keycloak identity provider.'
              : oidcEnabled
                ? 'Sign in with Keycloak SSO or use your local workspace credentials.'
                : 'Use your configured local workspace key or operator account credentials.'}
          </p>
          {oidcEnabled && (
            <div className="stack-form" style={{ marginBottom: showLocalForms ? '1rem' : 0 }}>
              <button
                type="button"
                className="button primary full"
                disabled={busy}
                onClick={submitKeycloak}
              >
                <KeyRound size={16} />
                {busy ? 'Redirecting to Keycloak…' : 'Sign in with Keycloak (SSO)'}
              </button>
            </div>
          )}
          {showLocalForms && (
            <>
              <div className="auth-mode-tabs" role="tablist" aria-label="Authentication method">
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'key'}
                  className={mode === 'key' ? 'tab-pill active' : 'tab-pill'}
                  onClick={() => {
                    setMode('key')
                    setError('')
                  }}
                >
                  API key
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={mode === 'user'}
                  className={mode === 'user' ? 'tab-pill active' : 'tab-pill'}
                  onClick={() => {
                    setMode('user')
                    setError('')
                  }}
                >
                  User account
                </button>
              </div>
              <form onSubmit={submit} className="stack-form">
                {mode === 'key' ? (
                  <>
                    <label htmlFor="api-key">Workspace API key</label>
                    <input
                      id="api-key"
                      type="password"
                      autoComplete="current-password"
                      value={key}
                      onChange={event => setKey(event.target.value)}
                      placeholder="Enter your configured key"
                      required
                      minLength={32}
                    />
                  </>
                ) : (
                  <>
                    <label htmlFor="login-username">Username</label>
                    <input
                      id="login-username"
                      type="text"
                      autoComplete="username"
                      value={username}
                      onChange={event => setUsername(event.target.value)}
                      placeholder="e.g. qe.carol"
                      required
                      minLength={2}
                    />
                    <label htmlFor="login-password">Password</label>
                    <input
                      id="login-password"
                      type="password"
                      autoComplete="current-password"
                      value={password}
                      onChange={event => setPassword(event.target.value)}
                      placeholder="Enter password"
                      required
                      minLength={8}
                    />
                  </>
                )}
                <button className="button primary full" disabled={busy}>
                  {busy ? 'Signing in…' : 'Sign in'}
                  <ArrowUpRight size={16} />
                </button>
              </form>
            </>
          )}
          {error && (
            <div className="inline-error" role="alert">
              <AlertCircle size={16} />
              {error}
            </div>
          )}
          <div className="login-help">
            <CircleHelp size={16} />
            <span>
              Need setup help? See <code>docs/consolidated/08_User_Guide_and_Project_Explanation.md</code>.
            </span>
          </div>
        </div>
      </section>
    </main>
  )
}
