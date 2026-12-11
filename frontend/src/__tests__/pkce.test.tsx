import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  buildAuthorizationUrl,
  deriveCodeChallenge,
  validateAndConsumeCallbackState,
  validateIdTokenNonce,
} from '../auth/pkce'
import { Login } from '../components/Login'

function encodeJwtPayload(payload: Record<string, unknown>): string {
  const b64 = (obj: unknown) =>
    btoa(JSON.stringify(obj)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
  return `${b64({ alg: 'RS256', typ: 'JWT' })}.${b64(payload)}.signature`
}

describe('OIDC PKCE S256 and Keycloak Login UI', () => {
  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
  })

  it('derives deterministic RFC 7636 S256 challenge and builds PKCE authorize URL', async () => {
    const verifier = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'
    const challenge = await deriveCodeChallenge(verifier)
    expect(challenge).toBe('E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM')

    const authUrl = new URL(
      buildAuthorizationUrl({
        authorizationEndpoint: 'http://127.0.0.1:8180/realms/forgesight/protocol/openid-connect/auth',
        clientId: 'forgesight-frontend',
        redirectUri: 'http://127.0.0.1:5173/',
        codeChallenge: challenge,
        state: 'state-123',
        nonce: 'nonce-456',
      }),
    )
    expect(authUrl.searchParams.get('response_type')).toBe('code')
    expect(authUrl.searchParams.get('code_challenge_method')).toBe('S256')
    expect(authUrl.searchParams.get('code_challenge')).toBe(challenge)
    expect(authUrl.searchParams.get('state')).toBe('state-123')
    expect(authUrl.searchParams.get('nonce')).toBe('nonce-456')
  })

  it('validates PKCE state and nonce and clears transient transaction without touching localStorage', () => {
    sessionStorage.setItem(
      'forgesight_pkce_tx',
      JSON.stringify({
        state: 'expected-state',
        nonce: 'expected-nonce',
        codeVerifier: 'verifier-abc',
        redirectUri: 'http://127.0.0.1:5173/',
        tokenEndpoint: 'http://127.0.0.1:8180/realms/forgesight/protocol/openid-connect/token',
        clientId: 'forgesight-frontend',
      }),
    )

    const { code, transaction } = validateAndConsumeCallbackState('?code=auth-code-1&state=expected-state')
    expect(code).toBe('auth-code-1')
    expect(transaction.codeVerifier).toBe('verifier-abc')
    expect(sessionStorage.getItem('forgesight_pkce_tx')).toBeNull()
    expect(localStorage.length).toBe(0)

    sessionStorage.setItem(
      'forgesight_pkce_tx',
      JSON.stringify({
        state: 'expected-state',
        nonce: 'expected-nonce',
        codeVerifier: 'verifier-abc',
        redirectUri: 'http://127.0.0.1:5173/',
        tokenEndpoint: 'http://127.0.0.1:8180/realms/forgesight/protocol/openid-connect/token',
        clientId: 'forgesight-frontend',
      }),
    )
    expect(() => validateAndConsumeCallbackState('?code=auth-code-1&state=wrong-state')).toThrow(
      'OIDC state verification failed',
    )

    const validJwt = encodeJwtPayload({ sub: 'u1', nonce: 'expected-nonce' })
    expect(() => validateIdTokenNonce(validJwt, 'expected-nonce')).not.toThrow()

    const badJwt = encodeJwtPayload({ sub: 'u1', nonce: 'tampered-nonce' })
    expect(() => validateIdTokenNonce(badJwt, 'expected-nonce')).toThrow(
      'OIDC nonce verification failed',
    )
  })

  it('renders Keycloak SSO button in hybrid and keycloak modes without breaking local compatibility', () => {
    const onLoginKeycloak = vi.fn().mockResolvedValue(undefined)
    const { unmount } = render(
      <Login
        onLoginKey={vi.fn().mockResolvedValue(undefined)}
        onLoginUser={vi.fn().mockResolvedValue(undefined)}
        onLoginKeycloak={onLoginKeycloak}
        oidcConfig={{
          auth_mode: 'hybrid',
          oidc_enabled: true,
          issuer_url: 'http://127.0.0.1:8180/realms/forgesight',
          client_id: 'forgesight-frontend',
        }}
      />,
    )

    const ssoBtn = screen.getByRole('button', { name: /Sign in with Keycloak \(SSO\)/i })
    expect(ssoBtn).toBeInTheDocument()
    expect(screen.getByLabelText('Workspace API key')).toBeInTheDocument()
    fireEvent.click(ssoBtn)
    expect(onLoginKeycloak).toHaveBeenCalledTimes(1)
    unmount()

    render(
      <Login
        onLoginKey={vi.fn().mockResolvedValue(undefined)}
        onLoginUser={vi.fn().mockResolvedValue(undefined)}
        onLoginKeycloak={onLoginKeycloak}
        oidcConfig={{
          auth_mode: 'keycloak',
          oidc_enabled: true,
          issuer_url: 'http://127.0.0.1:8180/realms/forgesight',
          client_id: 'forgesight-frontend',
        }}
      />,
    )
    expect(screen.getByRole('button', { name: /Sign in with Keycloak \(SSO\)/i })).toBeInTheDocument()
    expect(screen.queryByLabelText('Workspace API key')).not.toBeInTheDocument()
  })
})
