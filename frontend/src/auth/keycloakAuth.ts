/**
 * Pure Web Crypto OIDC Authorization Code + PKCE S256 helper for Keycloak (forgesight-prod).
 */

const PKCE_VERIFIER_KEY = 'forgesight_pkce_verifier'

function base64UrlEncode(bytes: Uint8Array): string {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i])
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

async function createPkceChallenge(verifier: string): Promise<string> {
  const data = new TextEncoder().encode(verifier)
  const digest = await crypto.subtle.digest('SHA-256', data)
  return base64UrlEncode(new Uint8Array(digest))
}

export function getKeycloakSettings() {
  const baseUrl = import.meta.env.VITE_KEYCLOAK_URL || 'http://127.0.0.1:8180'
  const realm = import.meta.env.VITE_KEYCLOAK_REALM || 'forgesight-prod'
  const clientId = import.meta.env.VITE_KEYCLOAK_CLIENT_ID || 'forgesight-web'
  return {
    issuerUrl: `${baseUrl.replace(/\/+$/, '')}/realms/${realm}`,
    clientId,
  }
}

export async function redirectToKeycloakSso(issuerUrl?: string, clientId?: string): Promise<void> {
  const defaults = getKeycloakSettings()
  const resolvedIssuer = (issuerUrl || defaults.issuerUrl).replace(/\/+$/, '')
  const resolvedClient = clientId || defaults.clientId

  const randomBytes = new Uint8Array(32)
  crypto.getRandomValues(randomBytes)
  const verifier = base64UrlEncode(randomBytes)
  sessionStorage.setItem(PKCE_VERIFIER_KEY, verifier)

  const challenge = await createPkceChallenge(verifier)
  const redirectUri = `${window.location.origin}/auth/callback`
  const params = new URLSearchParams({
    client_id: resolvedClient,
    redirect_uri: redirectUri,
    response_type: 'code',
    scope: 'openid profile email',
    code_challenge: challenge,
    code_challenge_method: 'S256',
  })
  window.location.assign(`${resolvedIssuer}/protocol/openid-connect/auth?${params.toString()}`)
}

export async function completeKeycloakCallback(
  code: string,
  issuerUrl?: string,
  clientId?: string,
): Promise<string> {
  const defaults = getKeycloakSettings()
  const resolvedIssuer = (issuerUrl || defaults.issuerUrl).replace(/\/+$/, '')
  const resolvedClient = clientId || defaults.clientId
  const verifier = sessionStorage.getItem(PKCE_VERIFIER_KEY) || ''
  sessionStorage.removeItem(PKCE_VERIFIER_KEY)
  const redirectUri = `${window.location.origin}/auth/callback`

  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    client_id: resolvedClient,
    code,
    redirect_uri: redirectUri,
    code_verifier: verifier,
  })
  const resp = await fetch(`${resolvedIssuer}/protocol/openid-connect/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
  if (!resp.ok) {
    throw new Error(`Keycloak token exchange failed (${resp.status})`)
  }
  const tokenJson = (await resp.json()) as { access_token?: string }
  if (!tokenJson.access_token) {
    throw new Error('Keycloak did not return an access token')
  }
  return tokenJson.access_token
}
