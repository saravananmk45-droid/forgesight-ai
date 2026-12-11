import type { OidcPublicConfig } from '../types'

const PKCE_TX_STORAGE_KEY = 'forgesight_pkce_tx'

export type OidcDiscoveryMetadata = {
  authorization_endpoint: string
  token_endpoint: string
  end_session_endpoint?: string
}

type PendingPkceTransaction = {
  state: string
  nonce: string
  codeVerifier: string
  redirectUri: string
  tokenEndpoint: string
  endSessionEndpoint?: string
  clientId: string
}

export function base64UrlEncode(bytes: Uint8Array): string {
  let binary = ''
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i] ?? 0)
  }
  return btoa(binary).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
}

export function generateRandomToken(byteLength = 32): string {
  const bytes = new Uint8Array(byteLength)
  crypto.getRandomValues(bytes)
  return base64UrlEncode(bytes)
}

export function generateCodeVerifier(): string {
  return generateRandomToken(48)
}

export async function deriveCodeChallenge(verifier: string): Promise<string> {
  const encoded = new TextEncoder().encode(verifier)
  const digest = await crypto.subtle.digest('SHA-256', encoded)
  return base64UrlEncode(new Uint8Array(digest))
}

export function decodeJwtPayload(token: string): Record<string, unknown> {
  const parts = token.split('.')
  if (parts.length !== 3 || !parts[1]) {
    throw new Error('Invalid JWT format')
  }
  const normalized = parts[1].replaceAll('-', '+').replaceAll('_', '/')
  const padded = normalized + '='.repeat((4 - (normalized.length % 4)) % 4)
  const jsonText = atob(padded)
  const parsed: unknown = JSON.parse(jsonText)
  if (!parsed || typeof parsed !== 'object') {
    throw new Error('Invalid JWT payload')
  }
  return parsed as Record<string, unknown>
}

export function hasOidcCallbackParams(search: string): boolean {
  const params = new URLSearchParams(search)
  return params.has('code') || params.has('error')
}

export function buildAuthorizationUrl(params: {
  authorizationEndpoint: string
  clientId: string
  redirectUri: string
  codeChallenge: string
  state: string
  nonce: string
}): string {
  const url = new URL(params.authorizationEndpoint)
  url.searchParams.set('response_type', 'code')
  url.searchParams.set('client_id', params.clientId)
  url.searchParams.set('redirect_uri', params.redirectUri)
  url.searchParams.set('scope', 'openid email profile')
  url.searchParams.set('code_challenge', params.codeChallenge)
  url.searchParams.set('code_challenge_method', 'S256')
  url.searchParams.set('state', params.state)
  url.searchParams.set('nonce', params.nonce)
  return url.toString()
}

export function buildEndSessionUrl(params: {
  endSessionEndpoint: string
  postLogoutRedirectUri: string
  clientId: string
  idTokenHint?: string
}): string {
  const url = new URL(params.endSessionEndpoint)
  url.searchParams.set('post_logout_redirect_uri', params.postLogoutRedirectUri)
  url.searchParams.set('client_id', params.clientId)
  if (params.idTokenHint) {
    url.searchParams.set('id_token_hint', params.idTokenHint)
  }
  return url.toString()
}

export async function discoverOidcMetadata(issuerUrl: string): Promise<OidcDiscoveryMetadata> {
  const cleanIssuer = issuerUrl.replace(/\/+$/, '')
  const response = await fetch(`${cleanIssuer}/.well-known/openid-configuration`)
  if (!response.ok) {
    throw new Error(`Keycloak OIDC discovery failed (${response.status})`)
  }
  const metadata = (await response.json()) as Partial<OidcDiscoveryMetadata>
  if (!metadata.authorization_endpoint || !metadata.token_endpoint) {
    throw new Error('Keycloak OIDC discovery metadata is incomplete')
  }
  return {
    authorization_endpoint: metadata.authorization_endpoint,
    token_endpoint: metadata.token_endpoint,
    end_session_endpoint: metadata.end_session_endpoint,
  }
}

export async function startKeycloakLogin(config: OidcPublicConfig): Promise<void> {
  if (!config.oidc_enabled || !config.issuer_url || !config.client_id) {
    throw new Error('Keycloak SSO is not enabled on this server')
  }
  const discovery = await discoverOidcMetadata(config.issuer_url)
  const codeVerifier = generateCodeVerifier()
  const codeChallenge = await deriveCodeChallenge(codeVerifier)
  const state = generateRandomToken(24)
  const nonce = generateRandomToken(24)
  const redirectUri = `${window.location.origin}/`

  const tx: PendingPkceTransaction = {
    state,
    nonce,
    codeVerifier,
    redirectUri,
    tokenEndpoint: discovery.token_endpoint,
    endSessionEndpoint: discovery.end_session_endpoint,
    clientId: config.client_id,
  }
  sessionStorage.setItem(PKCE_TX_STORAGE_KEY, JSON.stringify(tx))

  const authorizeUrl = buildAuthorizationUrl({
    authorizationEndpoint: discovery.authorization_endpoint,
    clientId: config.client_id,
    redirectUri,
    codeChallenge,
    state,
    nonce,
  })
  window.location.assign(authorizeUrl)
}

export function validateAndConsumeCallbackState(
  search: string,
): { code: string; transaction: PendingPkceTransaction } {
  const params = new URLSearchParams(search)
  const rawTx = sessionStorage.getItem(PKCE_TX_STORAGE_KEY)
  sessionStorage.removeItem(PKCE_TX_STORAGE_KEY)

  const oidcError = params.get('error')
  if (oidcError) {
    const desc = params.get('error_description')
    throw new Error(desc ? `${oidcError}: ${desc}` : `Keycloak authentication error: ${oidcError}`)
  }

  const code = params.get('code')
  const returnedState = params.get('state')
  if (!code || !returnedState) {
    throw new Error('Missing authorization code or state in Keycloak callback')
  }
  if (!rawTx) {
    throw new Error('Missing PKCE transaction state; retry Keycloak sign-in')
  }

  const transaction = JSON.parse(rawTx) as PendingPkceTransaction
  if (!transaction.state || transaction.state !== returnedState) {
    throw new Error('OIDC state verification failed')
  }
  return { code, transaction }
}

export function validateIdTokenNonce(idToken: string | undefined, expectedNonce: string): void {
  if (!idToken) return
  const payload = decodeJwtPayload(idToken)
  if (payload.nonce !== expectedNonce) {
    throw new Error('OIDC nonce verification failed')
  }
}

export async function completeKeycloakCallback(search: string): Promise<{
  accessToken: string
  idToken?: string
  endSessionEndpoint?: string
  clientId: string
}> {
  const { code, transaction } = validateAndConsumeCallbackState(search)

  const form = new URLSearchParams()
  form.set('grant_type', 'authorization_code')
  form.set('client_id', transaction.clientId)
  form.set('code', code)
  form.set('redirect_uri', transaction.redirectUri)
  form.set('code_verifier', transaction.codeVerifier)

  const response = await fetch(transaction.tokenEndpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form.toString(),
  })
  const tokenBody = (await response.json()) as {
    access_token?: string
    id_token?: string
    error?: string
    error_description?: string
  }
  if (!response.ok || !tokenBody.access_token) {
    throw new Error(
      tokenBody.error_description || tokenBody.error || `Keycloak token exchange failed (${response.status})`,
    )
  }

  validateIdTokenNonce(tokenBody.id_token, transaction.nonce)

  return {
    accessToken: tokenBody.access_token,
    idToken: tokenBody.id_token,
    endSessionEndpoint: transaction.endSessionEndpoint,
    clientId: transaction.clientId,
  }
}
