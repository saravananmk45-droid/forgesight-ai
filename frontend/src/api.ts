import type {
  Asset,
  Inspection,
  InspectionSummary,
  ModelStatus,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  ServiceHealth,
} from './types'

const API = import.meta.env.VITE_API_BASE_URL || '/api/v1'

function responseErrorMessage(body: unknown, status: number) {
  if (body && typeof body === 'object' && 'detail' in body) {
    const { detail } = body as { detail?: unknown }
    if (typeof detail === 'string' && detail.trim()) return detail
    if (Array.isArray(detail)) {
      const messages = detail.flatMap(item =>
        item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string'
          ? [item.msg]
          : [],
      )
      if (messages.length) return messages.join('; ')
    }
  }
  return `Request failed (${status})`
}

async function fetchApi(path: string, init?: RequestInit) {
  let response: Response
  try {
    response = await fetch(`${API}${path}`, { ...init, credentials: 'include' })
  } catch (cause) {
    if (cause instanceof TypeError) {
      throw new Error('Cannot reach the ForgeSight API. Check the connection and retry.')
    }
    throw cause
  }
  if (!response.ok) {
    let body: unknown
    try { body = await response.json() } catch { /* use the HTTP status when no JSON body exists */ }
    throw new Error(responseErrorMessage(body, response.status))
  }
  return response
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase()
  const headers = new Headers(init?.headers)
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && path !== '/auth/login') {
    const csrfCookie = document.cookie.split('; ').find(cookie => cookie.startsWith('forgesight_csrf='))
    headers.set('X-ForgeSight-CSRF', csrfCookie?.slice('forgesight_csrf='.length) || '')
  }
  const response = await fetchApi(path, { ...init, headers })
  return response.json() as Promise<T>
}

async function requestInspections(params: URLSearchParams) {
  const response = await fetchApi(`/inspections?${params.toString()}`)
  return {
    rows: await response.json() as Inspection[],
    total: Number(response.headers.get('X-Total-Count') || 0),
  }
}

export const api = {
  session: () => request<{ status: string; actor: string; tenant_id: string }>('/auth/session'),
  health: () => request<ServiceHealth>('/health'),
  login: (apiKey: string) => request<{ status: string }>('/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ api_key: apiKey }),
  }),
  logout: () => request<{ status: string }>('/auth/logout', { method: 'POST' }),
  assets: () => request<Asset[]>('/assets'),
  createAsset: (body: { external_id: string; name: string; asset_type: string }) => request<Asset>('/assets', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  inspections: (options: {
    search?: string
    status?: string
    assetExternalId?: string
    limit?: number
    offset?: number
    sortBy?: 'created_at' | 'status' | 'source_id'
    sortOrder?: 'asc' | 'desc'
  } = {}) => {
    const params = new URLSearchParams({
      limit: String(options.limit ?? 25),
      offset: String(options.offset ?? 0),
      sort_by: options.sortBy ?? 'created_at',
      sort_order: options.sortOrder ?? 'desc',
    })
    if (options.search?.trim()) params.set('search', options.search.trim())
    if (options.status) params.set('status', options.status)
    if (options.assetExternalId) params.set('asset_external_id', options.assetExternalId)
    return requestInspections(params)
  },
  inspectionSummary: () => request<InspectionSummary>('/inspections/summary'),
  measurements: (assetExternalId: string) => request<ProcessMeasurement[]>(
    `/assets/${encodeURIComponent(assetExternalId)}/measurements?limit=50`,
  ),
  measurementAssociations: (inspectionId: string) => request<ProcessMeasurementAssociation[]>(
    `/inspections/${encodeURIComponent(inspectionId)}/measurement-associations`,
  ),
  linkMeasurement: (inspectionId: string, measurementId: string, reason: string) => request<ProcessMeasurementAssociation>(
    `/inspections/${encodeURIComponent(inspectionId)}/measurement-associations`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ measurement_id: measurementId, reason }) },
  ),
  retractMeasurementLink: (inspectionId: string, associationId: string, reason: string) => request<ProcessMeasurementAssociation>(
    `/inspections/${encodeURIComponent(inspectionId)}/measurement-associations/${encodeURIComponent(associationId)}/retract`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ reason }) },
  ),
  model: () => request<ModelStatus>('/model'),
  createInspection: (body: FormData) => request<Inspection>('/inspections', { method: 'POST', body }),
  review: (id: string, disposition: string, reason: string) => request(`/inspections/${id}/reviews`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ disposition, reason }),
  }),
  imageUrl: (id: string) => `${API}/inspections/${id}/image`,
}
