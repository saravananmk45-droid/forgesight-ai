export type SessionInfo = {
  status: string
  actor: string
  email?: string
  full_name?: string
  employee_id?: string | null
  phone_number?: string | null
  department?: string | null
  designation?: string | null
  shift?: string | null
  profile_completed?: boolean
  tenant_id: string
  plant_id?: string | null
  zone_ids?: string[]
  roles: string[]
  permissions: string[]
}

export type RoleRecord = {
  id: string
  name: string
  description: string
}

export type UserAccountRecord = {
  id: string
  tenant_id: string
  username: string
  email: string
  display_name: string
  status: string
  roles: string[]
  created_at: string
  employee_id?: string | null
  phone_number?: string | null
  department?: string | null
  designation?: string | null
  plant_id?: string | null
  zone_ids?: string[]
  shift?: string | null
  profile_completed?: boolean
  keycloak_user_id?: string | null
  keycloak_sync_status?: 'synced' | 'pending' | 'failed' | string
  keycloak_sync_detail?: string | null
}

export type TenantRecord = {
  id: string
  name: string
  status: string
  created_at: string
}

export type Asset = {
  id: string
  external_id: string
  name: string
  asset_type: string
  parent_id?: string | null
  lifecycle_status?: string
  created_at: string
}

export type Product = {
  id: string
  product_code: string
  variant_code: string
  revision: string
  name: string
  status: string
  effective_from: string
  effective_to: string | null
  created_at: string
}

export type ComponentRecord = {
  id: string
  product_id: string
  component_code: string
  name: string
  revision: string
  status: string
  effective_from: string
  effective_to: string | null
  created_at: string
}

export type ProductionBatch = {
  id: string
  asset_id: string
  product_id: string | null
  batch_code: string
  source_system: string
  status: string
  started_at: string
  ended_at: string | null
  created_at: string
}

export type MaintenanceRecord = {
  id: string
  asset_id: string
  source_system: string
  source_id: string
  category: string
  summary: string
  occurred_at: string
  ended_at: string | null
  created_at: string
}

export type Prediction = {
  status: string
  model_version: string | null
  artifact_sha256?: string | null
  dataset_manifest_sha256?: string | null
  score: number | null
  threshold: number | null
  evidence: Array<{ x: number; y: number; width: number; height: number; score: number }>
  limitation: string
  latency_ms: number | null
}

export type Inspection = {
  id: string
  source_id: string
  asset_id: string
  asset_external_id: string
  product_code: string
  batch_id: string
  image_sha256: string
  image_width: number
  image_height: number
  status: string
  created_at: string
  prediction: Prediction | null
}

export type ReviewRecord = {
  id: string
  inspection_id: string
  disposition: string
  reason: string
  reviewer: string
  created_at: string
}

export type InspectionSummary = {
  total: number
  needs_review: number
  by_status: Record<string, number>
}

export type ServiceHealth = {
  status: 'ok'
  service: string
  environment: string
}

export type ProcessMeasurement = {
  id: string
  asset_external_id: string
  source_system: string
  source_id: string
  parameter: string
  value: string
  unit: string
  observed_at: string
  received_at: string
  quality_flag: 'valid' | 'estimated' | 'suspect' | 'invalid' | 'unknown'
  arrival_status: 'in_order' | 'late_arrival'
  unit_status: 'unverified'
  clock_status: 'not_assessed'
  range_status: 'not_assessed'
  assessment_status: 'not_assessed'
}

export type ProcessMeasurementAssociation = {
  id: string
  inspection_id: string
  basis: 'operator_asserted'
  reason: string
  actor: string
  status: 'active' | 'retracted'
  created_at: string
  retracted_at: string | null
  retracted_reason: string | null
  retracted_by: string | null
  measurement: ProcessMeasurement
}

export type ModelStatus = {
  available: boolean
  status: string
  metadata?: {
    model_version: string
    product_code: string
    asset_external_id: string
    training_image_count: number
    intended_use: string
  }
  intended_use?: string
}

export type DatasetRecord = {
  id: string
  name: string
  domain_stage: string
  description: string
  created_by: string
  created_at: string
}

export type DatasetVersionRecord = {
  id: string
  dataset_id: string
  version: string
  source_url: string
  license_id: string
  rights_reference: string
  rights_reviewed: boolean
  acquisition_date: string
  manifest_sha256: string
  manifest_path: string
  image_count: number
  normal_count: number
  anomaly_count: number
  split_counts: Record<string, number>
  status: string
  created_by: string
  created_at: string
}

export type AIModelRecord = {
  id: string
  name: string
  task_type: string
  asset_id: string | null
  product_code: string | null
  description: string
  created_by: string
  created_at: string
}

export type ModelVersionRecord = {
  id: string
  ai_model_id: string
  dataset_version_id: string | null
  version: string
  artifact_path: string
  artifact_sha256: string
  preprocessing_version: string
  threshold: number
  metrics: Record<string, unknown>
  intended_use: string
  limitations: string
  status: string
  created_by: string
  created_at: string
}

export type ApprovalRecord = {
  id: string
  target_type: string
  target_id: string
  artifact_sha256: string
  scope_summary: string
  reason: string
  requested_by: string
  approver_actor: string | null
  decision: string
  decision_reason: string | null
  expires_at: string | null
  created_at: string
  decided_at: string | null
}

export type WorkflowDef = {
  id: string
  name: string
  entity_type: string
  escalation_minutes: number
  is_active: boolean
  created_at: string
}

export type WorkflowExecutionRecord = {
  id: string
  workflow_id: string | null
  target_type: string
  target_id: string
  title: string
  status: string
  priority: string
  assignee_user_id: string | null
  due_at: string | null
  created_by: string
  created_at: string
  closed_at: string | null
}

export type NotificationRecord = {
  id: string
  recipient_user_id: string | null
  channel: string
  event_type: string
  target_id: string
  message: string
  delivery_status: string
  retry_count: number
  created_at: string
  acknowledged_at: string | null
}

export type AuditEventRecord = {
  id: string
  actor: string
  action: string
  target_id: string
  created_at: string
}

export type InspectionReport = {
  tenant_id: string
  from_date: string | null
  to_date: string | null
  total_inspections: number
  by_status: Record<string, number>
  total_reviews: number
  reviews_by_disposition: Record<string, number>
  unresolved_inspections: number
  open_investigations: number
}

export type ProcessFingerprintRecord = {
  id: string
  asset_id: string
  asset_external_id: string
  product_code: string
  version: string
  envelope: {
    total_measurements: number
    parameters: Record<string, Record<string, unknown>>
    epistemic_notice: string
  }
  artifact_sha256: string
  sample_count: number
  status: string
  created_by: string
  created_at: string
}

export type QualityForecastRecord = {
  id: string
  asset_id: string
  asset_external_id: string
  product_code: string
  horizon_inspections: number
  sample_count: number
  status: string
  slope_per_inspection: number | null
  projected_score: number | null
  uncertainty_lower: number | null
  uncertainty_upper: number | null
  risk_band: string
  summary: Record<string, unknown>
  epistemic_notice: string
  created_by: string
  created_at: string
}

export type InvestigationPacketRecord = {
  id: string
  inspection_id: string
  summary: Record<string, unknown>
  candidate_factors: Array<{
    kind: string
    factor_type: string
    title: string
    strength: number
    confidence: string
    evidence: string
  }>
  epistemic_notice: string
  created_by: string
  created_at: string
}

export type AdaptivePlanRecord = {
  id: string
  asset_id: string
  asset_external_id: string
  product_code: string
  mandatory_floor: number
  recommended_rate: number
  rationale: string
  evidence: Record<string, unknown>
  status: string
  proposed_by: string
  approved_by: string | null
  created_at: string
  decided_at: string | null
}

export type QualityMemoryRecord = {
  id: string
  inspection_id: string
  review_id: string
  defect_category: string
  adjudication_status: string
  adjudicated_by: string | null
  promoted_dataset_version_id: string | null
  notes: string
  created_at: string
}

export type SimulationRunRecord = {
  id: string
  asset_id: string
  asset_external_id: string
  product_code: string
  scenario_name: string
  inputs: Record<string, unknown>
  outputs: {
    advisory_only: boolean
    historical_baseline_score: number
    estimated_deviation_score: number
    estimated_interval: [number, number]
    parameter_bounds: Record<string, unknown>
  }
  uncertainty_notice: string
  created_by: string
  created_at: string
}

export type OtpChallengeStartResponse = {
  status: 'otp_required'
  challenge_id: string
  masked_email: string
  expires_in_seconds: number
  resend_cooldown_seconds: number
  max_attempts: number
}

export type RoleSummaryRecord = {
  role_name: string
  description: string
  user_count: number
  active_user_count: number
  tenant_count: number
}

export type TenantSummaryRecord = {
  tenant_id: string
  tenant_name: string
  status: string
  created_at: string
  user_count: number
  active_user_count: number
  asset_count: number
  inspection_count: number
  anomaly_count: number
  unresolved_inspections: number
  review_count: number
  open_workflows: number
  dataset_count: number
  model_count: number
  quality_memory_count: number
  anomaly_rate: number
}

export type PlatformActivityRecord = {
  id: string
  tenant_id: string
  actor: string
  action: string
  target_id: string
  created_at: string
}

export type PlatformOverviewRecord = {
  total_tenants: number
  active_tenants: number
  total_users: number
  active_users: number
  disabled_users: number
  total_assets: number
  total_inspections: number
  unresolved_inspections: number
  total_reviews: number
  open_workflows: number
  total_datasets: number
  total_models: number
  total_quality_memory_entries: number
  role_summaries: RoleSummaryRecord[]
  tenant_summaries: TenantSummaryRecord[]
  recent_activity: PlatformActivityRecord[]
}

export type TenantDrilldownUserRecord = {
  id: string
  username: string
  email: string
  display_name: string
  status: string
  roles: string[]
  created_at: string
}

export type TenantDrilldownRecord = {
  summary: TenantSummaryRecord
  by_inspection_status: Record<string, number>
  reviews_by_disposition: Record<string, number>
  role_counts: Record<string, number>
  users: TenantDrilldownUserRecord[]
  recent_activity: PlatformActivityRecord[]
}

export type OtpConfigRecord = {
  otp_expiry_seconds: number
  resend_cooldown_seconds: number
  max_verification_attempts: number
  lockout_duration_seconds: number
  auto_unlock_enabled: boolean
  updated_by: string
  updated_at: string
}

export type OtpLockoutRecord = {
  email: string
  failed_attempts_total: number
  locked_until: string | null
  last_failed_at: string | null
  unlocked_by: string | null
  unlocked_at: string | null
}

export type OtpPolicyBundle = {
  config: OtpConfigRecord
  active_lockouts: OtpLockoutRecord[]
}

export type CanonicalRole =
  | 'platform_super_admin'
  | 'plant_admin'
  | 'quality_engineer'
  | 'machine_operator'
  | 'maintenance_engineer'
  | 'ml_engineer'
  | 'compliance_auditor'

export type RegisterPayload = {
  full_name: string
  email: string
  employee_id: string
  password: string
  requested_role: Exclude<CanonicalRole, 'platform_super_admin'>
  plant_id: string
  zone_ids: string[]
  shift: 'day_a' | 'swing_b' | 'night_c'
}

export type CameraStreamRecord = {
  id: string
  machine_asset_id: string
  machine_external_id: string
  zone_external_id: string | null
  name: string
  protocol: 'rtsp' | 'onvif' | 'webcam' | 'mp4_simulator'
  stream_uri_redacted: string
  target_fps: number
  screening_threshold: number
  status: 'live' | 'degraded' | 'offline' | 'paused'
  last_frame_at: string | null
  consecutive_failures: number
  created_at: string
}

export type ZoneTerminalRecord = {
  id: string
  zone_asset_id: string
  zone_external_id: string
  terminal_code: string
  tts_voice: string
  tts_rate: number
  qe_emails: string[]
  maint_emails: string[]
  ws_connected: boolean
  last_heartbeat_at: string | null
  created_at: string
}

export type MediaArtifactRecord = {
  id: string
  inspection_id: string
  artifact_type: string
  mime_type: string
  byte_size: number
  sha256: string
  width_px: number
  height_px: number
  duration_ms: number | null
  fps: number | null
  frame_timestamp_ms: number | null
  created_at: string
}

export type GeminiAnalysisRecord = {
  id: string
  inspection_id: string
  gemini_model: string
  prompt_version: string
  schema_version: string
  defect_category: string
  severity: 'INFO' | 'WARNING' | 'CRITICAL_STOP'
  confidence_score: number
  visual_citations: {
    bounding_boxes?: Array<{
      label: string
      ymin: number
      xmin: number
      ymax: number
      xmax: number
      frame_index: number
    }>
    video_timestamps?: Array<{
      start_ms: number
      end_ms: number
      observation: string
    }>
  }
  advisory_hypotheses: Array<{
    hypothesis: string
    supporting_signals?: string[]
    advisory_unconfirmed: boolean
  }>
  containment_actions: string[]
  visual_evidence_summary: string
  raw_response_sha256: string
  status: string
  latency_ms: number
  created_at: string
}

export type NotificationDeliveryRecord = {
  id: string
  alert_event_id: string
  channel: string
  recipient: string
  status: string
  retry_count: number
  latency_ms: number
  error_detail: string | null
  dispatched_at: string
}

export type AlertEventRecord = {
  id: string
  zone_external_id: string | null
  machine_external_id: string
  inspection_id: string
  gemini_analysis_id: string | null
  severity: 'INFO' | 'WARNING' | 'CRITICAL_STOP'
  defect_category: string
  deduplicated_parent_id: string | null
  status: 'open' | 'acknowledged' | 'escalated' | 'resolved'
  detected_at: string
  acknowledged_by: string | null
  acknowledged_at: string | null
  machine_stopped_at: string | null
  ack_note: string | null
  resolved_by: string | null
  resolved_at: string | null
  resolution_note: string | null
  deliveries: NotificationDeliveryRecord[]
}

export type ZoneWsAlertPayload = {
  event_type: string
  alert_id?: string
  zone_id: string
  machine_id?: string
  inspection_id?: string
  defect_category?: string
  severity: 'INFO' | 'WARNING' | 'CRITICAL_STOP'
  tts_announcement: string
  advisory_summary?: string
  snapshot_url?: string
  detected_at?: string
}

export type AuditChainVerification = {
  tenant_id: string
  total_events: number
  chained_events: number
  chain_valid: boolean
  broken_event_ids: string[]
}

export type AlertSlaReport = {
  tenant_id: string
  total_alerts: number
  open_alerts: number
  acknowledged_alerts: number
  resolved_alerts: number
  avg_ack_seconds: number
  avg_resolve_seconds: number
}

export type PasswordlessOtpVerifyResponse = {
  status: string
  actor: string
  email: string
  tenant_id: string
  roles: string[]
  profile_completed: boolean
  redirect_to: string
}

export type UserProfilePayload = {
  full_name: string
  employee_id: string
  phone_number: string
  department: string
  designation: string
  plant_id: string
  shift: 'day_a' | 'swing_b' | 'night_c'
}

export type AdminProvisionUserPayload = {
  email: string
  full_name: string
  password: string
  role: CanonicalRole
  tenant_id?: string
  plant_id: string
  zone_ids: string[]
  department: string
  designation?: string
  shift: 'day_a' | 'swing_b' | 'night_c'
  employee_id?: string
  phone_number?: string
}
