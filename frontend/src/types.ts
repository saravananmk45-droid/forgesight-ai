export type Asset = {
  id: string
  external_id: string
  name: string
  asset_type: string
  created_at: string
}

export type Prediction = {
  status: string
  model_version: string | null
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
