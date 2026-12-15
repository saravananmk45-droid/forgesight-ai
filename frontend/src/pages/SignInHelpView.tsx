import { Activity, ArrowLeft, KeyRound, MailCheck, ShieldAlert, ShieldCheck, Users } from 'lucide-react'

export function SignInHelpView({ onBackToSignIn }: { onBackToSignIn: () => void }) {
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
          <span className="eyebrow">GLOBAL ACCESS GUIDE</span>
          <h1>
            How to sign in
            <br />
            <em>safely & securely</em>.
          </h1>
          <p>
            Understand credential verification, email OTP confirmation, dynamic role routing, and account access
            policies across ForgeSight AI.
          </p>
        </div>
        <div className="login-bottom">
          <span className="status-dot" /> Keycloak Identity & Role Access <span className="login-separator">•</span>{' '}
          Public Sign-In Guide
        </div>
      </div>
      <section className="login-panel" style={{ overflowY: 'auto' }}>
        <div className="login-card" style={{ maxWidth: 560 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <span className="eyebrow">SIGN-IN & ACCESS GUIDE</span>
            <button type="button" className="button outline" onClick={onBackToSignIn}>
              <ArrowLeft size={15} />
              Back to Sign In
            </button>
          </div>
          <h2>How to Sign In to ForgeSight AI</h2>
          <p className="muted" style={{ marginBottom: 16 }}>
            ForgeSight AI uses central Keycloak identity management paired with mandatory Email OTP verification.
          </p>

          <div className="surface" style={{ padding: 14, marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>1. Credential Entry at /admin</strong>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  Opening the application routes to <code>/admin</code>. Enter your Keycloak-registered email address and
                  password, then click <strong>Sign In</strong>.
                </p>
              </div>
            </div>
          </div>

          <div className="surface" style={{ padding: 14, marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <MailCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>2. Email OTP Verification</strong>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  After your password is verified, ForgeSight sends a time-limited 6-digit code to your verified email
                  address and opens the verification page. Enter the code before the countdown expires. You can use{' '}
                  <strong>Resend OTP</strong> once the cooldown timer finishes.
                </p>
              </div>
            </div>
          </div>

          <div className="surface" style={{ padding: 14, marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <Users size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>3. Dynamic Role-Based Dashboards & /admin Access</strong>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  Once verified, ForgeSight retrieves your assigned Keycloak roles and tenant context, then routes you
                  directly to your authorized workspace (for example Overview, Inspections, AI Governance, or Reports). The
                  post-login <code>/admin</code> Global Platform Dashboard and OTP policy controls are restricted strictly
                  to Super Admin accounts.
                </p>
              </div>
            </div>
          </div>

          <div className="surface" style={{ padding: 14, marginBottom: 12 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <KeyRound size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>4. Account & Password Requirements</strong>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  Your account must be enabled, hold a verified email address in Keycloak, satisfy the realm password
                  policy, and have at least one assigned application role.
                </p>
              </div>
            </div>
          </div>

          <div className="surface" style={{ padding: 14 }}>
            <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
              <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>
                <strong>5. Cannot Access Your Account?</strong>
                <p className="muted" style={{ margin: '4px 0 0' }}>
                  If you exceed the maximum failed OTP attempts or password retries, access locks temporarily and
                  automatically restores after the configured lockout window. Contact your Keycloak Administrator or
                  Platform Super Admin to unlock an account early, verify your email, or confirm your assigned role.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  )
}
