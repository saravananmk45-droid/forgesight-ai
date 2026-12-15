import type {
  AIModelRecord,
  AdaptivePlanRecord,
  ApprovalRecord,
  Asset,
  AuditEventRecord,
  ComponentRecord,
  DatasetRecord,
  DatasetVersionRecord,
  Inspection,
  InspectionReport,
  InspectionSummary,
  InvestigationPacketRecord,
  MaintenanceRecord,
  ModelStatus,
  ModelVersionRecord,
  NotificationRecord,
  OtpChallengeStartResponse,
  OtpLockoutRecord,
  OtpPolicyBundle,
  PlatformOverviewRecord,
  ProcessFingerprintRecord,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  Product,
  ProductionBatch,
  QualityForecastRecord,
  QualityMemoryRecord,
  ReviewRecord,
  RoleRecord,
  ServiceHealth,
  SessionInfo,
  SimulationRunRecord,
  TenantDrilldownRecord,
  TenantRecord,
  UserAccountRecord,
  WorkflowDef,
  WorkflowExecutionRecord,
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

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: (() => void) | null) {
  unauthorizedHandler = handler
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
    if (response.status === 401 && !path.startsWith('/auth/')) {
      unauthorizedHandler?.()
    }
    let body: unknown
    try { body = await response.json() } catch { /* use HTTP status when no JSON body exists */ }
    throw new Error(responseErrorMessage(body, response.status))
  }
  return response
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method || 'GET').toUpperCase()
  const headers = new Headers(init?.headers)
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !path.startsWith('/auth/login')) {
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
  session: () => request<SessionInfo>('/auth/session'),
  health: () => request<ServiceHealth>('/health'),
  startEmailOtpLogin: (email: string, password: string, scope: 'workspace' | 'admin' | 'unified' = 'unified') =>
    request<OtpChallengeStartResponse>('/auth/login/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password, scope }),
    }),
  resendEmailOtp: (challengeId: string, scope: 'workspace' | 'admin' | 'unified' = 'unified') =>
    request<OtpChallengeStartResponse>('/auth/login/resend-otp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ challenge_id: challengeId, scope }),
    }),
  verifyEmailOtp: (challengeId: string, otpCode: string, scope: 'workspace' | 'admin' | 'unified' = 'unified') =>
    request<{ status: string; actor: string; tenant_id: string; roles: string[] }>('/auth/login/verify-otp', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ challenge_id: challengeId, otp_code: otpCode, scope }),
    }),
  adminOverview: () => request<PlatformOverviewRecord>('/admin/overview'),
  adminUsers: () => request<UserAccountRecord[]>('/admin/users'),
  adminTenantSummary: (tenantId: string) =>
    request<TenantDrilldownRecord>(`/admin/tenants/${encodeURIComponent(tenantId)}/summary`),
  otpPolicy: () => request<OtpPolicyBundle>('/auth/otp-config'),
  updateOtpPolicy: (body: {
    otp_expiry_seconds: number
    resend_cooldown_seconds: number
    max_verification_attempts: number
    lockout_duration_seconds: number
    auto_unlock_enabled: boolean
  }) =>
    request<OtpPolicyBundle>('/auth/otp-config', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  unlockOtpAccount: (email: string) =>
    request<OtpLockoutRecord>(`/auth/otp-lockouts/${encodeURIComponent(email)}/unlock`, {
      method: 'POST',
    }),
  logout: () => request<{ status: string }>('/auth/logout', { method: 'POST' }),

  roles: () => request<RoleRecord[]>('/roles'),
  users: () => request<UserAccountRecord[]>('/users'),
  createUser: (body: { username: string; email: string; display_name: string; password: string; roles: string[] }) =>
    request<UserAccountRecord>('/users', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  updateUserStatus: (userId: string, status: 'active' | 'disabled' | 'locked', reason: string) =>
    request<UserAccountRecord>(`/users/${encodeURIComponent(userId)}/status`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status, reason }),
    }),
  tenants: () => request<TenantRecord[]>('/tenants'),
  createTenant: (id: string, name: string) =>
    request<TenantRecord>('/tenants', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, name }),
    }),

  assets: () => request<Asset[]>('/assets'),
  createAsset: (body: { external_id: string; name: string; asset_type: string; parent_external_id?: string | null }) =>
    request<Asset>('/assets', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  deleteAsset: (externalId: string) =>
    request<{ status: string; external_id: string }>(`/assets/${encodeURIComponent(externalId)}`, {
      method: 'DELETE',
    }),

  products: () => request<Product[]>('/products'),
  createProduct: (body: { product_code: string; variant_code: string; revision: string; name: string }) =>
    request<Product>('/products', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  components: (productId: string) => request<ComponentRecord[]>(`/products/${encodeURIComponent(productId)}/components`),
  createComponent: (productId: string, body: { component_code: string; name: string; revision: string }) =>
    request<ComponentRecord>(`/products/${encodeURIComponent(productId)}/components`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  batches: () => request<ProductionBatch[]>('/batches'),
  createBatch: (body: { asset_external_id: string; product_id?: string | null; batch_code: string; source_system?: string }) =>
    request<ProductionBatch>('/batches', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  transitionBatch: (batchId: string, status: string) =>
    request<ProductionBatch>(`/batches/${encodeURIComponent(batchId)}/status`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }),
    }),
  maintenanceRecords: (assetExternalId: string) =>
    request<MaintenanceRecord[]>(`/assets/${encodeURIComponent(assetExternalId)}/maintenance-records`),
  createMaintenanceRecord: (
    assetExternalId: string,
    body: { source_system: string; source_id: string; category: string; summary: string; occurred_at: string },
  ) =>
    request<MaintenanceRecord>(`/assets/${encodeURIComponent(assetExternalId)}/maintenance-records`, {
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
  reviews: (inspectionId: string) => request<ReviewRecord[]>(`/inspections/${encodeURIComponent(inspectionId)}/reviews`),
  review: (id: string, disposition: string, reason: string) => request<ReviewRecord>(`/inspections/${id}/reviews`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ disposition, reason }),
  }),
  imageUrl: (id: string) => `${API}/inspections/${id}/image`,

  datasets: () => request<DatasetRecord[]>('/datasets'),
  createDataset: (body: { name: string; domain_stage: string; description: string }) =>
    request<DatasetRecord>('/datasets', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  datasetVersions: (datasetId: string) =>
    request<DatasetVersionRecord[]>(`/datasets/${encodeURIComponent(datasetId)}/versions`),
  createDatasetVersion: (datasetId: string, body: Record<string, unknown>) =>
    request<DatasetVersionRecord>(`/datasets/${encodeURIComponent(datasetId)}/versions`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  models: () => request<AIModelRecord[]>('/models'),
  createModel: (body: { name: string; task_type: string; product_code?: string; description: string }) =>
    request<AIModelRecord>('/models', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  modelVersions: (modelId: string) =>
    request<ModelVersionRecord[]>(`/models/${encodeURIComponent(modelId)}/versions`),
  createModelVersion: (modelId: string, body: Record<string, unknown>) =>
    request<ModelVersionRecord>(`/models/${encodeURIComponent(modelId)}/versions`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  transitionModelVersion: (modelId: string, versionId: string, targetStatus: string, approvalId?: string) =>
    request<ModelVersionRecord>(
      `/models/${encodeURIComponent(modelId)}/versions/${encodeURIComponent(versionId)}/transition`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_status: targetStatus, approval_id: approvalId || null }),
      },
    ),

  approvals: () => request<ApprovalRecord[]>('/approvals'),
  createApproval: (body: Record<string, unknown>) =>
    request<ApprovalRecord>('/approvals', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  decideApproval: (approvalId: string, body: { decision: string; artifact_sha256: string; decision_reason: string }) =>
    request<ApprovalRecord>(`/approvals/${encodeURIComponent(approvalId)}/decide`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),

  workflows: () => request<WorkflowDef[]>('/workflows'),
  createWorkflow: (body: { name: string; entity_type: string; escalation_minutes: number }) =>
    request<WorkflowDef>('/workflows', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  workflowExecutions: () => request<WorkflowExecutionRecord[]>('/workflow-executions'),
  createWorkflowExecution: (body: Record<string, unknown>) =>
    request<WorkflowExecutionRecord>('/workflow-executions', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  transitionWorkflowExecution: (executionId: string, body: { target_status: string; reason: string; assignee_username?: string }) =>
    request<WorkflowExecutionRecord>(`/workflow-executions/${encodeURIComponent(executionId)}/transition`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  notifications: () => request<NotificationRecord[]>('/notifications'),
  acknowledgeNotification: (notificationId: string) =>
    request<NotificationRecord>(`/notifications/${encodeURIComponent(notificationId)}/acknowledge`, {
      method: 'POST',
    }),
  auditEvents: (params: { limit?: number; action?: string; actor?: string } = {}) => {
    const query = new URLSearchParams({ limit: String(params.limit ?? 100) })
    if (params.action?.trim()) query.set('action', params.action.trim())
    if (params.actor?.trim()) query.set('actor', params.actor.trim())
    return request<AuditEventRecord[]>(`/audit-events?${query.toString()}`)
  },
  inspectionReport: (fromDate?: string, toDate?: string) => {
    const query = new URLSearchParams()
    if (fromDate) query.set('from_date', fromDate)
    if (toDate) query.set('to_date', toDate)
    const suffix = query.toString() ? `?${query.toString()}` : ''
    return request<InspectionReport>(`/reports/inspections${suffix}`)
  },

  fingerprints: () => request<ProcessFingerprintRecord[]>('/intelligence/fingerprints'),
  createFingerprint: (body: { asset_external_id: string; product_code: string; version: string }) =>
    request<ProcessFingerprintRecord>('/intelligence/fingerprints', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  approveFingerprint: (fingerprintId: string) =>
    request<ProcessFingerprintRecord>(`/intelligence/fingerprints/${encodeURIComponent(fingerprintId)}/approve`, {
      method: 'POST',
    }),
  forecasts: () => request<QualityForecastRecord[]>('/intelligence/forecasts'),
  createForecast: (body: { asset_external_id: string; product_code: string; horizon_inspections: number }) =>
    request<QualityForecastRecord>('/intelligence/forecasts', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  investigations: () => request<InvestigationPacketRecord[]>('/intelligence/investigations'),
  createInvestigation: (inspectionId: string) =>
    request<InvestigationPacketRecord>('/intelligence/investigations', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ inspection_id: inspectionId }),
    }),
  adaptivePlans: () => request<AdaptivePlanRecord[]>('/intelligence/adaptive-plans'),
  createAdaptivePlan: (body: { asset_external_id: string; product_code: string; mandatory_floor: number }) =>
    request<AdaptivePlanRecord>('/intelligence/adaptive-plans', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  approveAdaptivePlan: (planId: string, decision: 'approved' | 'rejected', rationale: string) =>
    request<AdaptivePlanRecord>(`/intelligence/adaptive-plans/${encodeURIComponent(planId)}/approve`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ decision, rationale }),
    }),
  qualityMemory: () => request<QualityMemoryRecord[]>('/intelligence/quality-memory'),
  createQualityMemory: (body: { inspection_id: string; review_id: string; defect_category: string; notes: string }) =>
    request<QualityMemoryRecord>('/intelligence/quality-memory', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
  adjudicateQualityMemory: (entryId: string, adjudicationStatus: string, notes: string) =>
    request<QualityMemoryRecord>(`/intelligence/quality-memory/${encodeURIComponent(entryId)}/adjudicate`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ adjudication_status: adjudicationStatus, notes }),
    }),
  simulations: () => request<SimulationRunRecord[]>('/intelligence/simulations'),
  runSimulation: (body: { asset_external_id: string; product_code: string; scenario_name: string; proposed_parameters: Record<string, number> }) =>
    request<SimulationRunRecord>('/intelligence/simulations', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    }),
}
