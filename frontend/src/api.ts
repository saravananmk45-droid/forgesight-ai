import type {
  Asset,
  Inspection,
  ModelStatus,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
} from './types'

const API = import.meta.env.VITE_API_BASE_URL || '/api/v1'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, { ...init, credentials: 'include' })
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string }
      if (body.detail) message = body.detail
    } catch { /* keep the status message */ }
    throw new Error(message)
  }
  return response.json() as Promise<T>
}

export const api = {
  session: () => request<{ status: string }>('/auth/session'),
  login: (apiKey: string) => request<{ status: string }>('/auth/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ api_key: apiKey }),
  }),
  logout: () => request<{ status: string }>('/auth/logout', { method: 'POST' }),
  assets: () => request<Asset[]>('/assets'),
  createAsset: (body: { external_id: string; name: string; asset_type: string }) => request<Asset>('/assets', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  inspections: () => request<Inspection[]>('/inspections?limit=100'),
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
