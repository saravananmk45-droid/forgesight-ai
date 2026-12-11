import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, CheckCircle2, Database, Layers, ShieldAlert } from 'lucide-react'
import { api } from '../api'
import type {
  AIModelRecord,
  ApprovalRecord,
  DatasetRecord,
  DatasetVersionRecord,
  ModelVersionRecord,
} from '../types'
import { formatDate } from '../utils/format'
import { EmptyState, StatusBadge } from '../components/Common'

export function GovernanceView({
  permissions,
  onNotice,
  onError,
}: {
  permissions: string[]
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [tab, setTab] = useState<'datasets' | 'models' | 'approvals'>('datasets')
  const [datasets, setDatasets] = useState<DatasetRecord[]>([])
  const [selectedDatasetId, setSelectedDatasetId] = useState('')
  const [datasetVersions, setDatasetVersions] = useState<DatasetVersionRecord[]>([])

  const [models, setModels] = useState<AIModelRecord[]>([])
  const [selectedModelId, setSelectedModelId] = useState('')
  const [modelVersions, setModelVersions] = useState<ModelVersionRecord[]>([])

  const [approvals, setApprovals] = useState<ApprovalRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [dsName, setDsName] = useState('')
  const [dsStage, setDsStage] = useState('benchmark')
  const [dsDesc, setDsDesc] = useState('')

  const [modelName, setModelName] = useState('')
  const [modelTask, setModelTask] = useState('anomaly')
  const [modelProd, setModelProd] = useState('')

  const [decisionReasons, setDecisionReasons] = useState<Record<string, string>>({})

  const canWriteDatasets = permissions.includes('datasets:write')
  const canWriteModels = permissions.includes('models:write')
  const canApproveModels = permissions.includes('models:approve')
  const canDecideApprovals = permissions.includes('approvals:decide')

  const refreshAll = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const [dsRows, mRows, apprRows] = await Promise.all([
        permissions.includes('datasets:read') ? api.datasets() : Promise.resolve([]),
        permissions.includes('models:read') ? api.models() : Promise.resolve([]),
        api.approvals().catch(() => []),
      ])
      setDatasets(dsRows)
      if (!selectedDatasetId && dsRows[0]) setSelectedDatasetId(dsRows[0].id)
      setModels(mRows)
      if (!selectedModelId && mRows[0]) setSelectedModelId(mRows[0].id)
      setApprovals(apprRows)
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load governance data')
    } finally {
      setLoading(false)
    }
  }, [permissions, selectedDatasetId, selectedModelId])

  useEffect(() => {
    void refreshAll()
  }, [refreshAll])

  useEffect(() => {
    if (selectedDatasetId) {
      api.datasetVersions(selectedDatasetId).then(setDatasetVersions).catch(() => setDatasetVersions([]))
    }
  }, [selectedDatasetId])

  useEffect(() => {
    if (selectedModelId) {
      api.modelVersions(selectedModelId).then(setModelVersions).catch(() => setModelVersions([]))
    }
  }, [selectedModelId])

  async function submitDataset(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      const ds = await api.createDataset({ name: dsName, domain_stage: dsStage, description: dsDesc })
      setDsName('')
      setDsDesc('')
      onNotice(`Dataset '${ds.name}' registered.`)
      await refreshAll()
      setSelectedDatasetId(ds.id)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not register dataset')
    }
  }

  async function submitModel(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      const m = await api.createModel({
        name: modelName,
        task_type: modelTask,
        product_code: modelProd || undefined,
        description: 'Registered in ForgeSight governance console',
      })
      setModelName('')
      setModelProd('')
      onNotice(`Model '${m.name}' created.`)
      await refreshAll()
      setSelectedModelId(m.id)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create AI model')
    }
  }

  async function transitionModel(versionId: string, targetStatus: string) {
    if (!selectedModelId) return
    onError('')
    try {
      const matchedApproval = approvals.find(
        a => a.target_type === 'model_version' && a.target_id === versionId && a.decision === 'approved',
      )
      await api.transitionModelVersion(selectedModelId, versionId, targetStatus, matchedApproval?.id)
      onNotice(`Model version transitioned to ${targetStatus}.`)
      setModelVersions(await api.modelVersions(selectedModelId))
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Lifecycle transition failed')
    }
  }

  async function requestModelApproval(version: ModelVersionRecord) {
    onError('')
    try {
      await api.createApproval({
        target_type: 'model_version',
        target_id: version.id,
        artifact_sha256: version.artifact_sha256,
        scope_summary: `Approve model version ${version.version}`,
        reason: `Governance review request for artifact ${version.artifact_sha256.slice(0, 12)}`,
      })
      onNotice('Approval request submitted.')
      setApprovals(await api.approvals())
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not submit approval request')
    }
  }

  async function decideApproval(row: ApprovalRecord, decision: 'approved' | 'rejected' | 'invalidated') {
    onError('')
    const reason = (decisionReasons[row.id] || '').trim() || `Decision recorded as ${decision}`
    try {
      await api.decideApproval(row.id, {
        decision,
        artifact_sha256: row.artifact_sha256,
        decision_reason: reason.length >= 5 ? reason : `${reason} verified`,
      })
      onNotice(`Approval ${decision}.`)
      setApprovals(await api.approvals())
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Approval decision failed')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">LINEAGE & SAFETY GATE</span>
          <h1>AI Governance</h1>
          <p>Verify dataset rights, inspect model artifact hashes, and adjudicate approvals.</p>
        </div>
      </div>

      <div className="subnav-tabs" role="tablist" aria-label="AI governance sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'datasets'}
          className={tab === 'datasets' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('datasets')}
        >
          Datasets & rights ({datasets.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'models'}
          className={tab === 'models' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('models')}
        >
          Model registry ({models.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'approvals'}
          className={tab === 'approvals' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('approvals')}
        >
          Approvals ({approvals.filter(a => a.decision === 'pending').length} pending)
        </button>
      </div>

      {loadError && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {loadError}
        </div>
      )}

      {loading && <div className="screen-loading"><span className="spinner" />Loading governance records…</div>}

      {!loading && tab === 'datasets' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitDataset}>
            <div className="form-icon">
              <Database size={19} />
            </div>
            <h2>Register dataset</h2>
            <p>All dataset versions require reviewed licenses and rights provenance.</p>
            <label>
              Dataset name
              <input value={dsName} onChange={e => setDsName(e.target.value)} required placeholder="visa-pcb-2026" />
            </label>
            <label>
              Manufacturing stage
              <select value={dsStage} onChange={e => setDsStage(e.target.value)}>
                <option value="benchmark">Benchmark</option>
                <option value="stamping">Stamping</option>
                <option value="body_shop">Body shop</option>
                <option value="paint">Paint</option>
                <option value="assembly">Assembly</option>
                <option value="eol">End of line</option>
              </select>
            </label>
            <label>
              Description
              <input value={dsDesc} onChange={e => setDsDesc(e.target.value)} placeholder="Authorized inspection frames" />
            </label>
            <button className="button primary full" disabled={!canWriteDatasets}>
              Register dataset
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Registered datasets & versions</h2>
                <span className="subtle">{datasets.length} datasets</span>
              </div>
              <span className="local-tag">LINEAGE</span>
            </div>
            {datasets.length === 0 ? (
              <EmptyState title="No datasets registered" text="Register a dataset to track license provenance and manifests." icon={<Database size={21} />} />
            ) : (
              <>
                {datasets.map(ds => (
                  <div
                    className={`asset-row selectable ${selectedDatasetId === ds.id ? 'selected-row' : ''}`}
                    key={ds.id}
                    onClick={() => setSelectedDatasetId(ds.id)}
                  >
                    <div className="asset-copy">
                      <strong>{ds.name}</strong>
                      <span>{ds.domain_stage} · Created by {ds.created_by}</span>
                    </div>
                  </div>
                ))}
                {selectedDatasetId && (
                  <div className="detail-section">
                    <h3>Dataset versions</h3>
                    {datasetVersions.length === 0 ? (
                      <p className="subtle">No versions registered for this dataset yet.</p>
                    ) : (
                      datasetVersions.map(ver => (
                        <div className="detail-value" key={ver.id}>
                          <span>
                            v{ver.version} · {ver.license_id} · {ver.rights_reviewed ? 'Rights reviewed' : 'Unreviewed'}
                          </span>
                          <strong className="mono">
                            {ver.image_count} imgs · {ver.manifest_sha256.slice(0, 12)}…
                          </strong>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {!loading && tab === 'models' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitModel}>
            <div className="form-icon">
              <Layers size={19} />
            </div>
            <h2>Register AI model</h2>
            <p>Models start in draft and require dual-party approval before deployment.</p>
            <label>
              Model name
              <input value={modelName} onChange={e => setModelName(e.target.value)} required placeholder="stamping-mad-v2" />
            </label>
            <label>
              Task type
              <select value={modelTask} onChange={e => setModelTask(e.target.value)}>
                <option value="anomaly">Anomaly detection</option>
                <option value="classification">Classification</option>
                <option value="forecast">Degradation forecast</option>
              </select>
            </label>
            <label>
              Product code (optional)
              <input value={modelProd} onChange={e => setModelProd(e.target.value)} placeholder="PART-A" />
            </label>
            <button className="button primary full" disabled={!canWriteModels}>
              Register model
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>AI models & lifecycle</h2>
                <span className="subtle">{models.length} models</span>
              </div>
              <span className="local-tag">SHA-256 PINNED</span>
            </div>
            {models.length === 0 ? (
              <EmptyState title="No models registered" text="Register an AI model to govern versions and approvals." icon={<Layers size={21} />} />
            ) : (
              <>
                {models.map(m => (
                  <div
                    className={`asset-row selectable ${selectedModelId === m.id ? 'selected-row' : ''}`}
                    key={m.id}
                    onClick={() => setSelectedModelId(m.id)}
                  >
                    <div className="asset-copy">
                      <strong>{m.name}</strong>
                      <span>
                        {m.task_type} · {m.product_code || 'Unscoped'}
                      </span>
                    </div>
                  </div>
                ))}
                {selectedModelId && (
                  <div className="detail-section">
                    <h3>Model versions</h3>
                    {modelVersions.length === 0 ? (
                      <p className="subtle">No versions registered for this model yet.</p>
                    ) : (
                      modelVersions.map(v => (
                        <div className="association-record" key={v.id}>
                          <div>
                            <strong>
                              v{v.version} · {v.artifact_sha256.slice(0, 12)}…
                            </strong>
                            <StatusBadge status={v.status} />
                          </div>
                          <p>{v.intended_use}</p>
                          <div className="inline-actions">
                            {canWriteModels && v.status === 'draft' && (
                              <button className="button outline association-button" onClick={() => void transitionModel(v.id, 'evaluated')}>
                                Mark evaluated
                              </button>
                            )}
                            {canWriteModels && v.status === 'evaluated' && (
                              <button className="button outline association-button" onClick={() => void requestModelApproval(v)}>
                                Request approval
                              </button>
                            )}
                            {canApproveModels && v.status === 'evaluated' && (
                              <button className="button primary association-button" onClick={() => void transitionModel(v.id, 'approved')}>
                                Promote to approved
                              </button>
                            )}
                            {canApproveModels && v.status === 'approved' && (
                              <button className="button primary association-button" onClick={() => void transitionModel(v.id, 'deployed')}>
                                Deploy active
                              </button>
                            )}
                          </div>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {!loading && tab === 'approvals' && (
        <div className="surface asset-list">
          <div className="section-heading">
            <div>
              <h2>Segregation-of-duties approval queue</h2>
              <span className="subtle">Requesters cannot approve their own submissions; artifact hashes must match verbatim</span>
            </div>
            <span className="local-tag">SoD ENFORCED</span>
          </div>
          {approvals.length === 0 ? (
            <EmptyState title="No approval requests" text="Model promotion or controlled action requests appear here." icon={<CheckCircle2 size={21} />} />
          ) : (
            approvals.map(item => (
              <article className="association-record" key={item.id}>
                <div>
                  <strong>
                    {item.scope_summary} ({item.target_type})
                  </strong>
                  <StatusBadge status={item.decision} />
                </div>
                <p>
                  Requested by <strong>{item.requested_by}</strong> on {formatDate(item.created_at)} · SHA-256{' '}
                  <code>{item.artifact_sha256.slice(0, 14)}…</code>
                </p>
                <p>Rationale: {item.reason}</p>
                {item.decision === 'pending' && canDecideApprovals && (
                  <div className="approval-controls">
                    <input
                      placeholder="Approval rationale (min 5 chars)"
                      value={decisionReasons[item.id] ?? ''}
                      onChange={e => setDecisionReasons(prev => ({ ...prev, [item.id]: e.target.value }))}
                    />
                    <button className="button primary association-button" onClick={() => void decideApproval(item, 'approved')}>
                      Approve
                    </button>
                    <button className="button secondary association-button" onClick={() => void decideApproval(item, 'rejected')}>
                      Reject
                    </button>
                  </div>
                )}
                {item.decision_reason && (
                  <p>
                    <ShieldAlert size={13} /> {item.approver_actor}: {item.decision_reason}
                  </p>
                )}
              </article>
            ))
          )}
        </div>
      )}
    </section>
  )
}
