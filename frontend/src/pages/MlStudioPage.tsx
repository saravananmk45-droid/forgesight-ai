import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { BrainCircuit, CheckSquare, Database, GitBranch, ShieldAlert } from 'lucide-react'
import { api } from '../api'
import type {
  AIModelRecord,
  ApprovalRecord,
  DatasetRecord,
  DatasetVersionRecord,
  ModelVersionRecord,
  QualityMemoryRecord,
} from '../types'
import { formatDate } from '../utils/format'

export function MlStudioPage({
  actor,
  onNotice,
  onError,
}: {
  actor: string
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [datasets, setDatasets] = useState<DatasetRecord[]>([])
  const [selectedDatasetId, setSelectedDatasetId] = useState('')
  const [datasetVersions, setDatasetVersions] = useState<DatasetVersionRecord[]>([])
  const [models, setModels] = useState<AIModelRecord[]>([])
  const [selectedModelId, setSelectedModelId] = useState('')
  const [modelVersions, setModelVersions] = useState<ModelVersionRecord[]>([])
  const [memoryEntries, setMemoryEntries] = useState<QualityMemoryRecord[]>([])
  const [approvals, setApprovals] = useState<ApprovalRecord[]>([])

  const [dsName, setDsName] = useState('')
  const [dsStage, setDsStage] = useState('benchmark')
  const [dsDesc, setDsDesc] = useState('')
  const [versionTag, setVersionTag] = useState('v2.1.0-gemini-hybrid')
  const [artifactSha, setArtifactSha] = useState('sha256-local-patchcore-gemini-01')
  const [threshold, setThreshold] = useState('0.82')
  const [busy, setBusy] = useState(false)

  const loadAll = useCallback(async () => {
    try {
      const [dsRows, mRows, memRows, appRows] = await Promise.all([
        api.datasets(),
        api.models(),
        api.qualityMemory().catch(() => []),
        api.approvals().catch(() => []),
      ])
      setDatasets(dsRows)
      setModels(mRows)
      setMemoryEntries(memRows)
      setApprovals(appRows)
      if (!selectedDatasetId && dsRows.length > 0) setSelectedDatasetId(dsRows[0].id)
      if (!selectedModelId && mRows.length > 0) setSelectedModelId(mRows[0].id)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Failed to load ML Studio data')
    }
  }, [onError, selectedDatasetId, selectedModelId])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  useEffect(() => {
    if (!selectedDatasetId) return
    api.datasetVersions(selectedDatasetId).then(setDatasetVersions).catch(() => setDatasetVersions([]))
  }, [selectedDatasetId])

  useEffect(() => {
    if (!selectedModelId) return
    api.modelVersions(selectedModelId).then(setModelVersions).catch(() => setModelVersions([]))
  }, [selectedModelId])

  async function handleCreateDataset(e: FormEvent) {
    e.preventDefault()
    if (!dsName.trim()) return
    setBusy(true)
    try {
      const created = await api.createDataset({
        name: dsName.trim(),
        domain_stage: dsStage,
        description: dsDesc.trim() || 'Rights-cleared shop-floor inspection dataset',
      })
      setDsName('')
      setDsDesc('')
      setSelectedDatasetId(created.id)
      onNotice(`Created rights-cleared dataset "${created.name}".`)
      await loadAll()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Dataset creation failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleAdjudicateMemory(entryId: string, status: 'approved' | 'rejected') {
    setBusy(true)
    try {
      await api.adjudicateQualityMemory(
        entryId,
        status,
        `ML curation adjudication by ${actor}`,
      )
      onNotice(`Quality Memory entry marked ${status}.`)
      await loadAll()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Adjudication failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleCreateModelVersion(e: FormEvent) {
    e.preventDefault()
    if (!selectedModelId) return
    setBusy(true)
    try {
      const created = await api.createModelVersion(selectedModelId, {
        dataset_version_id: datasetVersions[0]?.id || null,
        version: versionTag.trim(),
        artifact_path: `models/${versionTag.trim()}/patchcore_gemini.onnx`,
        artifact_sha256: artifactSha.trim(),
        preprocessing_version: '2.0-gemini-hybrid',
        threshold: Number(threshold) || 0.82,
        metrics: { f1: 0.94, precision: 0.96, recall: 0.92, gemini_model: 'gemini-2.5-flash' },
        intended_use: 'Continuous live camera & video defect detection with Gemini multimodal reasoning',
        limitations: 'Advisory screening only; physical stops require operator or safety interlock confirmation',
      })
      onNotice(`Registered model version ${created.version} (pending SoD approval).`)
      await loadAll()
      const mv = await api.modelVersions(selectedModelId)
      setModelVersions(mv)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Model version registration failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleRequestPromotion(version: ModelVersionRecord) {
    setBusy(true)
    try {
      await api.createApproval({
        target_type: 'model_version',
        target_id: version.id,
        artifact_sha256: version.artifact_sha256,
        scope_summary: `Promote ${version.version} to production validation`,
        reason: `Submitted by ML Engineer (${actor}); requires Quality Engineer SoD sign-off`,
      })
      onNotice(`Submitted SoD approval request for ${version.version}.`)
      await loadAll()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Approval submission failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="role-kicker">
            <BrainCircuit size={16} /> ML Studio · Gated Learning & Model Registry
          </span>
          <h2>Model Training, Quality Memory & SoD Promotions</h2>
          <p className="muted-copy">
            Curate dual-adjudicated datasets from confirmed evidence and submit signed model versions
            for Quality Engineer Segregation-of-Duties approval.
          </p>
        </div>
        <div className="sod-warning-pill">
          <ShieldAlert size={16} />
          <span>SoD Guard: ML Engineers submit promotions; Quality Engineers approve</span>
        </div>
      </div>

      <div className="workspace-two-col">
        <div className="panel fs-card">
          <div className="panel-head">
            <h3><Database size={18} /> Rights-Cleared Datasets ({datasets.length})</h3>
          </div>
          <form className="stack-form" onSubmit={handleCreateDataset}>
            <div className="form-grid-two">
              <label className="field-label">
                <span>Dataset Name</span>
                <input
                  value={dsName}
                  onChange={e => setDsName(e.target.value)}
                  placeholder="biw-weld-cracks-q4"
                  required
                />
              </label>
              <label className="field-label">
                <span>Domain Stage</span>
                <select value={dsStage} onChange={e => setDsStage(e.target.value)}>
                  <option value="benchmark">benchmark</option>
                  <option value="stamping">stamping</option>
                  <option value="welding">welding</option>
                  <option value="cnc">cnc</option>
                  <option value="assembly">assembly</option>
                </select>
              </label>
            </div>
            <label className="field-label">
              <span>Curation Scope</span>
              <input
                value={dsDesc}
                onChange={e => setDsDesc(e.target.value)}
                placeholder="Dual-reviewed crack & thermal drift captures"
              />
            </label>
            <button type="submit" className="button primary" disabled={busy}>
              Create Dataset Container
            </button>
          </form>

          <div className="record-list" style={{ marginTop: '16px' }}>
            {datasets.map(ds => (
              <button
                key={ds.id}
                type="button"
                className={`record-item ${selectedDatasetId === ds.id ? 'is-selected' : ''}`}
                onClick={() => setSelectedDatasetId(ds.id)}
              >
                <div>
                  <strong>{ds.name}</strong>
                  <div className="muted-copy">{ds.domain_stage} · {ds.description}</div>
                </div>
                <span className="pill-badge">{formatDate(ds.created_at)}</span>
              </button>
            ))}
          </div>

          {datasetVersions.length > 0 && (
            <div className="subpanel-note">
              <strong>Versions for selected dataset:</strong>{' '}
              {datasetVersions.map(v => `${v.version} (${v.image_count} samples)`).join(', ')}
            </div>
          )}
        </div>

        <div className="panel fs-card">
          <div className="panel-head">
            <h3><GitBranch size={18} /> Model Versions & SoD Requests</h3>
          </div>
          <label className="field-label">
            <span>Target Model</span>
            <select value={selectedModelId} onChange={e => setSelectedModelId(e.target.value)}>
              {models.length === 0 && <option value="">No models registered yet</option>}
              {models.map(m => (
                <option key={m.id} value={m.id}>{m.name} ({m.task_type})</option>
              ))}
            </select>
          </label>
          <form className="stack-form" onSubmit={handleCreateModelVersion} style={{ marginTop: '12px' }}>
            <div className="form-grid-two">
              <label className="field-label">
                <span>Version Tag</span>
                <input value={versionTag} onChange={e => setVersionTag(e.target.value)} required />
              </label>
              <label className="field-label">
                <span>Anomaly Threshold</span>
                <input value={threshold} onChange={e => setThreshold(e.target.value)} required />
              </label>
            </div>
            <label className="field-label">
              <span>Artifact SHA-256</span>
              <input value={artifactSha} onChange={e => setArtifactSha(e.target.value)} required />
            </label>
            <button type="submit" className="button primary" disabled={busy || !selectedModelId}>
              Register Model Version
            </button>
          </form>

          <div className="record-list" style={{ marginTop: '16px' }}>
            {modelVersions.map(mv => (
              <div key={mv.id} className="record-item">
                <div>
                  <strong>{mv.version}</strong> · threshold {mv.threshold}
                  <div className="muted-copy">Status: {mv.status} · SHA: {mv.artifact_sha256.slice(0, 16)}…</div>
                </div>
                <button
                  type="button"
                  className="button outline"
                  disabled={busy}
                  onClick={() => void handleRequestPromotion(mv)}
                >
                  Request SoD Approval
                </button>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="panel fs-card">
        <div className="panel-head">
          <h3><CheckSquare size={18} /> Quality Memory Adjudication & Pending Approvals</h3>
        </div>
        <div className="workspace-two-col">
          <div className="record-list">
            {memoryEntries.length === 0 ? (
              <p className="muted-copy">No Quality Memory entries queued for curation yet.</p>
            ) : (
              memoryEntries.slice(0, 8).map(entry => (
                <div key={entry.id} className="record-item">
                  <div>
                    <strong>{entry.defect_category}</strong> · {entry.adjudication_status}
                    <div className="muted-copy">{entry.notes || `Inspection ${entry.inspection_id}`}</div>
                  </div>
                  {entry.adjudication_status === 'pending' && (
                    <div className="inline-actions">
                      <button
                        type="button"
                        className="button primary"
                        disabled={busy}
                        onClick={() => void handleAdjudicateMemory(entry.id, 'approved')}
                      >
                        Approve
                      </button>
                      <button
                        type="button"
                        className="button outline"
                        disabled={busy}
                        onClick={() => void handleAdjudicateMemory(entry.id, 'rejected')}
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
          <div className="record-list">
            {approvals.length === 0 ? (
              <p className="muted-copy">No model promotion approvals requested yet.</p>
            ) : (
              approvals.slice(0, 8).map(app => (
                <div key={app.id} className="record-item">
                  <div>
                    <strong>{app.scope_summary}</strong>
                    <div className="muted-copy">
                      Requested by {app.requested_by} · Decision: {app.decision}
                    </div>
                  </div>
                  <span className="pill-badge">{app.decision}</span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </section>
  )
}
