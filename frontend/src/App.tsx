import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowUpRight, Boxes, Check, ChevronDown,
  CircleHelp, Clock3, Factory, FileImage, Gauge, LogOut, Plus, Radio, Search,
  ShieldCheck, Sparkles, TriangleAlert, Upload, X,
} from 'lucide-react'
import { api } from './api'
import type {
  Asset,
  Inspection,
  ModelStatus,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
} from './types'

type View = 'overview' | 'inspections' | 'assets'

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function statusLabel(value: string) {
  return value.replaceAll('_', ' ')
}

function Login({ onLogin }: { onLogin: (key: string) => Promise<void> }) {
  const [key, setKey] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(''); setBusy(true)
    try { await onLogin(key) } catch (cause) { setError(cause instanceof Error ? cause.message : 'Sign in failed') }
    finally { setBusy(false) }
  }
  return <main className="login-shell">
    <div className="login-visual">
      <div className="brand-lockup"><span className="brand-mark"><Activity size={22} /></span><span>ForgeSight<span className="brand-ai"> AI</span></span></div>
      <div className="login-message"><span className="eyebrow">INDUSTRIAL QUALITY INTELLIGENCE</span><h1>See the signal.<br /><em>Keep people</em> in control.</h1><p>Bring inspection evidence, process context, and quality decisions into one traceable workspace.</p></div>
      <div className="login-bottom"><span className="status-dot" /> Local development environment <span className="login-separator">•</span> Advisory mode</div>
    </div>
    <section className="login-panel"><div className="login-card">
      <div className="login-icon"><ShieldCheck size={22} /></div><span className="eyebrow">WELCOME BACK</span><h2>Sign in to your workspace</h2>
      <p className="muted">Use the local API key configured for this development environment.</p>
      <form onSubmit={submit} className="stack-form"><label htmlFor="api-key">Workspace API key</label><input id="api-key" type="password" autoComplete="current-password" value={key} onChange={event => setKey(event.target.value)} placeholder="Enter your configured key" required minLength={32} /><button className="button primary full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<ArrowUpRight size={16} /></button></form>
      {error && <div className="inline-error"><AlertCircle size={16} />{error}</div>}
      <div className="login-help"><CircleHelp size={16} /><span>Need setup help? See <code>docs/Environment_Setup_Guide.md</code>.</span></div>
    </div></section>
  </main>
}

export default function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  const [view, setView] = useState<View>('overview')
  const [assets, setAssets] = useState<Asset[]>([])
  const [inspections, setInspections] = useState<Inspection[]>([])
  const [model, setModel] = useState<ModelStatus | null>(null)
  const [selected, setSelected] = useState<Inspection | null>(null)
  const [processMeasurements, setProcessMeasurements] = useState<ProcessMeasurement[]>([])
  const [processAssociations, setProcessAssociations] = useState<ProcessMeasurementAssociation[]>([])
  const [measurementsLoading, setMeasurementsLoading] = useState(false)
  const [measurementsError, setMeasurementsError] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')

  const refresh = useCallback(async () => {
    const [assetRows, inspectionRows, modelState] = await Promise.all([api.assets(), api.inspections(), api.model()])
    setAssets(assetRows); setInspections(inspectionRows); setModel(modelState)
    setSelected(current => current ? inspectionRows.find(row => row.id === current.id) ?? current : null)
  }, [])

  useEffect(() => {
    api.session().then(() => setAuthenticated(true)).catch(() => setAuthenticated(false)).finally(() => setCheckingSession(false))
  }, [])

  useEffect(() => {
    if (!authenticated) return
    refresh().catch(cause => setError(cause instanceof Error ? cause.message : 'Could not load workspace'))
  }, [authenticated, refresh])

  useEffect(() => {
    const assetExternalId = selected?.asset_external_id
    if (!assetExternalId) {
      setProcessMeasurements([])
      setProcessAssociations([])
      setMeasurementsError('')
      setMeasurementsLoading(false)
      return
    }
    let current = true
    setMeasurementsLoading(true)
    setMeasurementsError('')
    Promise.all([
      api.measurements(assetExternalId),
      api.measurementAssociations(selected.id),
    ])
      .then(([rows, associations]) => {
        if (current) {
          setProcessMeasurements(rows)
          setProcessAssociations(associations)
        }
      })
      .catch(cause => {
        if (current) setMeasurementsError(cause instanceof Error ? cause.message : 'Could not load process readings')
      })
      .finally(() => { if (current) setMeasurementsLoading(false) })
    return () => { current = false }
  }, [selected?.asset_external_id, selected?.id])

  async function handleLogin(key: string) {
    await api.login(key); setAuthenticated(true); setError('')
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined); setAuthenticated(false); setSelected(null)
  }

  async function handleAsset(payload: { external_id: string; name: string; asset_type: string }) {
    setBusy(true); setError('')
    try { await api.createAsset(payload); await refresh(); setNotice('Workstation added to this workspace.') }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not add asset') }
    finally { setBusy(false) }
  }

  async function handleInspection(form: FormData) {
    setBusy(true); setError('')
    try { const row = await api.createInspection(form); await refresh(); setSelected(row); setView('inspections'); setNotice('Inspection evidence received. Review its status before taking action.') }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not submit inspection') }
    finally { setBusy(false) }
  }

  async function handleReview(row: Inspection, disposition: string, reason: string) {
    setBusy(true); setError('')
    try { await api.review(row.id, disposition, reason); await refresh(); setNotice('Review recorded in the audit history.') }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save review') }
    finally { setBusy(false) }
  }

  async function handleMeasurementAssociationAction(
    action: 'link' | 'retract',
    targetId: string,
    reason: string,
  ): Promise<boolean> {
    if (!selected) return false
    setBusy(true); setMeasurementsError('')
    try {
      if (action === 'link') {
        await api.linkMeasurement(selected.id, targetId, reason)
      } else {
        await api.retractMeasurementLink(selected.id, targetId, reason)
      }
      const [rows, associations] = await Promise.all([
        api.measurements(selected.asset_external_id),
        api.measurementAssociations(selected.id),
      ])
      setProcessMeasurements(rows)
      setProcessAssociations(associations)
      setNotice(action === 'link' ? 'Process reading linked with an operator rationale.' : 'Process reading link retracted with an audit record.')
      return true
    } catch (cause) {
      setMeasurementsError(cause instanceof Error ? cause.message : 'Could not update process reading link')
      return false
    } finally {
      setBusy(false)
    }
  }

  const filteredInspections = useMemo(() => inspections.filter(item => {
    const query = search.toLowerCase().trim()
    return !query || [item.source_id, item.asset_external_id, item.product_code, item.batch_id, item.status].some(value => value.toLowerCase().includes(query))
  }), [inspections, search])
  const needsReview = inspections.filter(item => item.status !== 'normal_pattern_review').length

  if (checkingSession) return <div className="screen-loading"><span className="spinner" />Checking secure session…</div>
  if (!authenticated) return <Login onLogin={handleLogin} />

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand-lockup"><span className="brand-mark"><Activity size={21} /></span><span>ForgeSight<span className="brand-ai"> AI</span></span></div>
      <div className="workspace-switch"><div className="workspace-avatar">F</div><div><strong>ForgeSight demo</strong><span>Local workspace</span></div><ChevronDown size={15} /></div>
      <span className="nav-label">WORKSPACE</span>
      <nav className="side-nav" aria-label="Main navigation">
        <button className={view === 'overview' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('overview'); setSelected(null) }}><Gauge size={18} />Overview</button>
        <button className={view === 'inspections' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('inspections'); setSelected(null) }}><FileImage size={18} />Inspections<span className="nav-count">{inspections.length}</span></button>
        <button className={view === 'assets' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('assets'); setSelected(null) }}><Boxes size={18} />Workstations<span className="nav-count">{assets.length}</span></button>
      </nav>
      <div className="sidebar-spacer" />
      <div className="sidebar-safety"><span className="safety-icon"><ShieldCheck size={17} /></span><div><strong>Human in control</strong><p>AI findings are advisory. Use your approved inspection plan.</p></div></div>
      <div className="profile-row"><div className="profile-avatar">QR</div><div className="profile-copy"><strong>Quality reviewer</strong><span>Local operator</span></div><button className="icon-button" aria-label="Sign out" title="Sign out" onClick={handleLogout}><LogOut size={17} /></button></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>ForgeSight demo</span><span className="crumb-sep">/</span><strong>{view === 'overview' ? 'Overview' : view === 'inspections' ? 'Inspections' : 'Workstations'}</strong></div><div className="topbar-right"><span className="connection-pill"><span className="status-dot" />API connected</span><button className="icon-button help-button" title="Refresh workspace" aria-label="Refresh workspace" onClick={() => refresh().catch(cause => setError(String(cause)))}><ArrowDownToLine size={17} /></button><div className="top-avatar">QR</div></div></header>
      <div className="page-content">
        {error && <div className="toast error-toast"><AlertCircle size={17} />{error}<button onClick={() => setError('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {notice && <div className="toast success-toast"><Check size={17} />{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {view === 'overview' && <Overview inspections={inspections} assets={assets} model={model} needsReview={needsReview} onNew={() => setView('inspections')} onSelect={row => { setSelected(row); setView('inspections') }} />}
        {view === 'inspections' && <section>
          <div className="page-heading"><div><span className="eyebrow">QUALITY OPERATIONS</span><h1>Inspection evidence</h1><p>Review incoming observations and their model evidence.</p></div><button className="button primary" onClick={() => document.getElementById('inspection-upload')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}><Plus size={17} />New inspection</button></div>
          <UploadPanel assets={assets} busy={busy} onSubmit={handleInspection} />
          <div className="section-heading table-heading"><div><h2>Recent inspections</h2><span className="subtle">{filteredInspections.length} records</span></div><label className="search-box"><Search size={16} /><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search records" aria-label="Search inspections" /></label></div>
          <InspectionTable rows={filteredInspections} selectedId={selected?.id} onSelect={setSelected} />
          {selected && <InspectionDetail key={selected.id} row={selected} busy={busy} processMeasurements={processMeasurements} processAssociations={processAssociations} measurementsLoading={measurementsLoading} measurementsError={measurementsError} onMeasurementAssociationAction={handleMeasurementAssociationAction} onReview={handleReview} onClose={() => setSelected(null)} />}
        </section>}
        {view === 'assets' && <AssetsView assets={assets} busy={busy} onCreate={handleAsset} />}
      </div>
      <footer className="page-footer"><span>ForgeSight AI <b>•</b> M1 local prototype</span><span><ShieldCheck size={14} /> Advisory mode · No machine control</span></footer>
    </main>
  </div>
}

function Overview({ inspections, assets, model, needsReview, onNew, onSelect }: {
  inspections: Inspection[]; assets: Asset[]; model: ModelStatus | null; needsReview: number; onNew: () => void; onSelect: (row: Inspection) => void
}) {
  return <>
    <div className="welcome-row"><div><span className="eyebrow">{new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(new Date()).toUpperCase()}</span><h1>Quality overview</h1><p>Here’s the latest activity from your local workspace.</p></div><button className="button primary" onClick={onNew}><Plus size={17} />New inspection</button></div>
    <div className="prototype-banner"><div className="banner-icon"><Sparkles size={19} /></div><div><strong>Build your visual baseline</strong><p>Register a workstation, then train the fixed-view model with authorized normal images to enable advisory comparisons.</p></div><span className="beta-tag">M1 FOUNDATION</span></div>
    <div className="metric-grid">
      <Metric label="INSPECTIONS" value={inspections.length} icon={<FileImage size={18} />} accent="teal" foot="Observations received" />
      <Metric label="NEEDS REVIEW" value={needsReview} icon={<TriangleAlert size={18} />} accent="amber" foot="Includes not evaluated" />
      <Metric label="WORKSTATIONS" value={assets.length} icon={<Factory size={18} />} accent="blue" foot="Registered in this workspace" />
      <Metric label="MODEL STATUS" value={model?.available ? 'Active' : 'Not set'} icon={<Activity size={18} />} accent={model?.available ? 'green' : 'slate'} foot={model?.metadata?.model_version ?? 'No compatible baseline'} />
    </div>
    <div className="overview-grid">
      <section className="surface recent-panel"><div className="section-heading"><div><h2>Recent inspection activity</h2><span className="subtle">Latest observations</span></div><button className="text-button" onClick={onNew}>Add evidence <ArrowUpRight size={15} /></button></div>
        {inspections.length ? <InspectionTable rows={inspections.slice(0, 5)} onSelect={onSelect} compact /> : <EmptyState title="No inspection evidence yet" text="Upload a sample image to start a traceable inspection record." icon={<FileImage size={21} />} />}
      </section>
      <section className="surface readiness-panel"><div className="section-heading"><div><h2>System readiness</h2><span className="subtle">Local environment</span></div><span className="ready-badge"><span className="status-dot" />Online</span></div>
        <ReadinessRow icon={<Radio size={17} />} label="API service" status="Connected" good />
        <ReadinessRow icon={<Boxes size={17} />} label="Asset registry" status={`${assets.length} workstations`} good={assets.length > 0} />
        <ReadinessRow icon={<Sparkles size={17} />} label="Visual baseline" status={model?.available ? model.metadata?.model_version ?? 'Active' : 'Training needed'} good={Boolean(model?.available)} />
        <div className="readiness-note"><ShieldCheck size={16} /><p>Inspection results are advisory and do not replace required quality checks.</p></div>
      </section>
    </div>
    <div className="footnote"><Clock3 size={14} /><span>Local prototype data is stored on this machine. No production system is connected.</span></div>
  </>
}

function Metric({ label, value, icon, accent, foot }: { label: string; value: string | number; icon: ReactNode; accent: string; foot: string }) {
  return <article className="metric-card"><div className="metric-top"><span className={`metric-icon ${accent}`}>{icon}</span><span className="metric-kicker">{label}</span><ArrowUpRight size={15} className="metric-arrow" /></div><div className="metric-value">{value}</div><div className="metric-foot">{foot}</div></article>
}

function ReadinessRow({ icon, label, status, good }: { icon: ReactNode; label: string; status: string; good: boolean }) {
  return <div className="readiness-row"><span className="readiness-icon">{icon}</span><span className="readiness-label">{label}</span><span className={good ? 'readiness-state good' : 'readiness-state'}>{good && <Check size={13} />}{status}</span></div>
}

function EmptyState({ title, text, icon }: { title: string; text: string; icon: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon">{icon}</div><strong>{title}</strong><p>{text}</p></div>
}

function UploadPanel({ assets, busy, onSubmit }: { assets: Asset[]; busy: boolean; onSubmit: (form: FormData) => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null)
  const [assetId, setAssetId] = useState(assets[0]?.external_id ?? '')
  const [sourceId, setSourceId] = useState('')
  const [productCode, setProductCode] = useState('')
  const [batchId, setBatchId] = useState('')
  const [formError, setFormError] = useState('')
  useEffect(() => { if (!assetId && assets[0]) setAssetId(assets[0].external_id) }, [assets, assetId])
  async function submit(event: FormEvent) {
    event.preventDefault(); setFormError('')
    if (!file) { setFormError('Choose an image file to continue.'); return }
    if (!assetId) { setFormError('Register a workstation before uploading inspection evidence.'); return }
    const data = new FormData(); data.append('image', file); data.append('asset_external_id', assetId); data.append('source_id', sourceId); data.append('product_code', productCode); data.append('batch_id', batchId)
    await onSubmit(data)
  }
  return <form id="inspection-upload" className="surface upload-panel" onSubmit={submit}>
    <div className="upload-panel-head"><div className="upload-icon"><Upload size={19} /></div><div><h2>Submit inspection evidence</h2><p>Upload one image with its production context. Maximum size: 10 MB.</p></div><span className="advisory-chip"><ShieldCheck size={14} />Review required</span></div>
    <div className="upload-fields">
      <label>Workstation<select value={assetId} onChange={event => setAssetId(event.target.value)} required><option value="">Select workstation</option>{assets.map(asset => <option key={asset.id} value={asset.external_id}>{asset.name} · {asset.external_id}</option>)}</select></label>
      <label>Source observation ID<input value={sourceId} onChange={event => setSourceId(event.target.value)} placeholder="e.g. CAM-01-00042" required maxLength={200} /></label>
      <label>Product code<input value={productCode} onChange={event => setProductCode(event.target.value)} placeholder="e.g. PART-A" required maxLength={100} /></label>
      <label>Batch / lot ID<input value={batchId} onChange={event => setBatchId(event.target.value)} placeholder="e.g. LOT-2026-010" required maxLength={100} /></label>
    </div>
    <label className={file ? 'drop-zone file-chosen' : 'drop-zone'} htmlFor="image-file" onDragOver={event => event.preventDefault()} onDrop={event => { event.preventDefault(); const dropped = event.dataTransfer.files.item(0); if (dropped) setFile(dropped) }}><input id="image-file" type="file" accept="image/jpeg,image/png,image/webp,image/bmp" onChange={event => setFile(event.target.files?.[0] ?? null)} /><span className="drop-icon">{file ? <Check size={19} /> : <Upload size={19} />}</span><span><strong>{file ? file.name : 'Choose an image or drop it here'}</strong><small>{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB · ${file.type || 'image'}` : 'JPEG, PNG, WebP or BMP · up to 10 MB'}</small></span><span className="browse-button">Browse files</span></label>
    {formError && <div className="inline-error"><AlertCircle size={15} />{formError}</div>}
    <div className="upload-footer"><p><ShieldCheck size={15} />The image is stored locally and linked to its inspection record.</p><button className="button primary" disabled={busy || !assets.length}>{busy ? 'Submitting…' : 'Submit for review'}<ArrowUpRight size={16} /></button></div>
  </form>
}

function InspectionTable({ rows, selectedId, onSelect, compact = false }: { rows: Inspection[]; selectedId?: string; onSelect: (row: Inspection) => void; compact?: boolean }) {
  if (!rows.length) return <EmptyState title="No matching inspections" text="Try a different search, or add new evidence." icon={<Search size={20} />} />
  return <div className="table-wrap"><table className={compact ? 'data-table compact' : 'data-table'}><thead><tr><th>OBSERVATION</th><th>WORKSTATION</th><th>PRODUCT / BATCH</th><th>RESULT STATUS</th><th>RECEIVED</th><th></th></tr></thead><tbody>{rows.map(row => <tr key={row.id} className={selectedId === row.id ? 'selected-row' : ''} onClick={() => onSelect(row)} tabIndex={0} onKeyDown={event => { if (event.key === 'Enter') onSelect(row) }}>
    <td><div className="record-cell"><span className="record-thumb"><FileImage size={16} /></span><span><strong>{row.source_id}</strong><small>#{row.id.slice(0, 8)}</small></span></div></td>
    <td>{row.asset_external_id}</td><td><strong>{row.product_code}</strong><small className="cell-sub">{row.batch_id}</small></td>
    <td><StatusBadge status={row.status} /></td><td className="date-cell">{formatDate(row.created_at)}</td><td><ArrowUpRight size={15} className="row-arrow" /></td>
  </tr>)}</tbody></table></div>
}

function StatusBadge({ status }: { status: string }) {
  const tone = status === 'normal_pattern_review' ? 'neutral' : status === 'anomaly_review' ? 'warning' : 'muted'
  return <span className={`status-badge ${tone}`}><span />{statusLabel(status)}</span>
}

function InspectionDetail({ row, busy, processMeasurements, processAssociations, measurementsLoading, measurementsError, onMeasurementAssociationAction, onReview, onClose }: {
  row: Inspection
  busy: boolean
  processMeasurements: ProcessMeasurement[]
  processAssociations: ProcessMeasurementAssociation[]
  measurementsLoading: boolean
  measurementsError: string
  onMeasurementAssociationAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
  onReview: (row: Inspection, disposition: string, reason: string) => Promise<void>
  onClose: () => void
}) {
  const [reason, setReason] = useState('Reviewed in ForgeSight workspace')
  return <div className="detail-backdrop" role="presentation" onClick={onClose}><aside className="detail-drawer" role="dialog" aria-modal="true" aria-label="Inspection details" onClick={event => event.stopPropagation()}>
    <div className="drawer-head"><div><span className="eyebrow">INSPECTION RECORD</span><h2>{row.source_id}</h2></div><button className="icon-button" aria-label="Close details" onClick={onClose}><X size={18} /></button></div>
    <div className="drawer-scroll"><div className="inspection-image"><img src={api.imageUrl(row.id)} alt={`Inspection evidence for ${row.source_id}`} /><span className="image-size">{row.image_width} × {row.image_height}</span></div>
      <div className="detail-status-line"><StatusBadge status={row.status} /><span>{formatDate(row.created_at)}</span></div>
      <div className="detail-section"><h3>Model assessment</h3><div className="assessment-card"><div className="assessment-heading"><span className="assessment-symbol"><Sparkles size={16} /></span><strong>{row.prediction?.status === 'not_evaluated' ? 'Not evaluated' : row.prediction?.status === 'inference_error' ? 'Assessment unavailable' : row.prediction?.status === 'anomaly_review' ? 'Pattern deviation flagged' : row.prediction?.status === 'normal_pattern_review' ? 'Within baseline pattern' : 'Assessment unavailable'}</strong></div>
        {row.prediction?.score !== null && row.prediction?.score !== undefined && <div className="score-row"><span>Deviation score</span><strong>{(row.prediction.score * 100).toFixed(1)}%</strong></div>}
        <p>{row.prediction?.limitation ?? 'No model assessment is available. Follow the approved inspection plan.'}</p>{row.prediction?.model_version && <small>Model · {row.prediction.model_version}{row.prediction.latency_ms !== null ? ` · ${row.prediction.latency_ms} ms` : ''}</small>}
      </div></div>
      {!!row.prediction?.evidence?.length && <div className="detail-section"><h3>Highest deviation regions</h3><div className="evidence-list">{row.prediction.evidence.map((item, index) => <div className="evidence-item" key={`${item.x}-${item.y}`}><span>Region {index + 1}</span><span>{item.x}, {item.y} · {item.width}×{item.height}</span><strong>{(item.score * 100).toFixed(1)}%</strong></div>)}</div><p className="microcopy">Coordinates refer to the model’s 64 × 64 resized input. They are not calibrated defect boundaries.</p></div>}
      <div className="detail-section"><h3>Production context</h3><DetailValue label="Workstation" value={row.asset_external_id} /><DetailValue label="Product code" value={row.product_code} /><DetailValue label="Batch / lot" value={row.batch_id} /><DetailValue label="Image SHA-256" value={row.image_sha256} mono /></div>
      <ProcessContext
        inspectionId={row.id}
        measurements={processMeasurements}
        associations={processAssociations}
        loading={measurementsLoading}
        busy={busy}
        error={measurementsError}
        onAction={onMeasurementAssociationAction}
      />
      <div className="detail-section review-section"><h3>Record a human review</h3><label htmlFor="review-reason">Review note</label><textarea id="review-reason" value={reason} onChange={event => setReason(event.target.value)} rows={2} minLength={3} /><div className="review-actions"><button className="button secondary" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'inconclusive', reason)}>Inconclusive</button><button className="button outline" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'false_positive', reason)}>False positive</button><button className="button review-primary" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'confirmed_defect', reason)}>Flag defect</button></div><p>These labels are reviewer feedback, not a production disposition.</p></div>
    </div>
  </aside></div>
}

function ProcessContext({ inspectionId, measurements, associations, loading, busy, error, onAction }: {
  inspectionId: string
  measurements: ProcessMeasurement[]
  associations: ProcessMeasurementAssociation[]
  loading: boolean
  busy: boolean
  error: string
  onAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
}) {
  const [pendingAction, setPendingAction] = useState<{ type: 'link' | 'retract'; targetId: string } | null>(null)
  const [associationReason, setAssociationReason] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  async function submitAssociationAction(event: FormEvent) {
    event.preventDefault()
    if (!pendingAction || associationReason.trim().length < 5) return
    const succeeded = await onAction(pendingAction.type, pendingAction.targetId, associationReason.trim())
    if (succeeded) {
      setActionNotice(pendingAction.type === 'link' ? 'Operator assertion recorded.' : 'Association retracted and retained in history.')
      setPendingAction(null)
      setAssociationReason('')
    }
  }

  return <section className="detail-section process-context" aria-labelledby="process-context-title">
    <h3 id="process-context-title">Recent process readings</h3>
    <p className="process-context-note">Asset-level context only. Readings have not been matched to this product, batch, or inspection time window.</p>
    <p className="process-context-note">Linking requires an operator assertion and rationale. It records context only; it does not validate or score the reading.</p>
    {loading ? <div className="process-context-state" role="status">Loading process readings…</div>
      : error ? <div className="process-context-state process-context-error" role="alert">Could not load process readings: {error}</div>
        : measurements.length === 0 ? <div className="process-context-state">No process readings are recorded for this workstation.</div>
          : <div className="measurement-table-wrap" role="region" aria-label="Process readings table" tabIndex={0}>
            <table className="measurement-table">
              <thead><tr><th>Parameter</th><th>Reading</th><th>Source time</th><th>Source</th><th>Source flag</th><th>Inspection link</th></tr></thead>
              <tbody>{measurements.map(item => <tr key={item.id}>
                <th scope="row">{item.parameter}</th>
                <td><strong>{item.value}</strong> {item.unit}</td>
                <td><time dateTime={item.observed_at}>{item.observed_at}</time></td>
                <td><strong>{item.source_system}</strong><small>{item.source_id}</small></td>
                <td><span className="measurement-quality">{statusLabel(item.quality_flag)}</span>{item.arrival_status === 'late_arrival' && <small className="measurement-late">Late arrival</small>}</td>
                <td>{(() => {
                  const link = associations.find(entry => entry.measurement.id === item.id)
                  if (!link) return <button className="button outline association-button" disabled={busy} onClick={() => { setActionNotice(''); setAssociationReason(''); setPendingAction({ type: 'link', targetId: item.id }) }}>Link to inspection</button>
                  return <div className="association-cell"><span className={`association-state ${link.status}`}>{link.status === 'active' ? 'Operator asserted' : 'Retracted'}</span>{link.status === 'active' && <button className="button outline association-button" disabled={busy} onClick={() => { setActionNotice(''); setAssociationReason(''); setPendingAction({ type: 'retract', targetId: link.id }) }}>Retract</button>}</div>
                })()}</td>
              </tr>)}</tbody>
            </table>
            <div className="measurement-assessment" aria-label="Measurement validation status">
              <span>Unit: unverified</span><span>Clock: not assessed</span><span>Range: not assessed</span><span>Engineering assessment: not assessed</span>
            </div>
          </div>}
    {!loading && !error && associations.length > 0 && <div className="association-history">
      <h4>Inspection association history</h4>
      {associations.map(link => <article className="association-record" key={link.id}>
        <div><strong>{link.measurement.parameter}</strong><span className={`association-state ${link.status}`}>{link.status === 'active' ? 'Operator asserted' : 'Retracted'}</span></div>
        <p>Basis: operator assertion · Recorded by {link.actor} · {formatDate(link.created_at)}</p>
        <p>Reason: {link.reason}</p>
        {link.status === 'retracted' && <p>Retraction: {link.retracted_reason} · {link.retracted_by ? `by ${link.retracted_by}` : ''}</p>}
      </article>)}
    </div>}
    {pendingAction && <form className="association-editor" onSubmit={submitAssociationAction}>
      <label htmlFor={`association-reason-${inspectionId}`}>{pendingAction.type === 'link' ? 'Why does this reading relate to this inspection?' : 'Why is this association being retracted?'}</label>
      <textarea id={`association-reason-${inspectionId}`} value={associationReason} onChange={event => setAssociationReason(event.target.value)} minLength={5} maxLength={1000} required rows={2} />
      <div><button className="button primary" disabled={busy || associationReason.trim().length < 5}>{busy ? 'Saving…' : pendingAction.type === 'link' ? 'Record operator assertion' : 'Record retraction'}</button><button className="button secondary" type="button" disabled={busy} onClick={() => setPendingAction(null)}>Cancel</button></div>
    </form>}
    {actionNotice && <p className="association-notice" role="status">{actionNotice}</p>}
  </section>
}

function DetailValue({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return <div className="detail-value"><span>{label}</span><strong className={mono ? 'mono' : ''}>{value}</strong></div>
}

function AssetsView({ assets, busy, onCreate }: { assets: Asset[]; busy: boolean; onCreate: (payload: { external_id: string; name: string; asset_type: string }) => Promise<void> }) {
  const [externalId, setExternalId] = useState('')
  const [name, setName] = useState('')
  const [assetType, setAssetType] = useState('workstation')
  async function submit(event: FormEvent) { event.preventDefault(); await onCreate({ external_id: externalId, name, asset_type: assetType }); setExternalId(''); setName('') }
  return <section><div className="page-heading"><div><span className="eyebrow">PLANT CONFIGURATION</span><h1>Workstations</h1><p>Scope a visual baseline to a specific product and capture point.</p></div></div>
    <div className="assets-layout"><form className="surface asset-form" onSubmit={submit}><div className="form-icon"><Factory size={19} /></div><h2>Register a workstation</h2><p>Asset identifiers are unique within this local workspace.</p><label>External ID<input value={externalId} onChange={event => setExternalId(event.target.value)} placeholder="e.g. LINE-01-INSPECT-02" required maxLength={100} /></label><label>Display name<input value={name} onChange={event => setName(event.target.value)} placeholder="Final visual inspection" required maxLength={200} /></label><label>Asset type<select value={assetType} onChange={event => setAssetType(event.target.value)}><option value="workstation">Workstation</option><option value="machine">Machine</option><option value="line">Production line</option><option value="plant">Plant</option></select></label><button className="button primary full" disabled={busy}><Plus size={16} />{busy ? 'Saving…' : 'Add workstation'}</button></form>
      <div className="surface asset-list"><div className="section-heading"><div><h2>Registered assets</h2><span className="subtle">{assets.length} total</span></div><span className="local-tag">LOCAL</span></div>{assets.length ? assets.map(asset => <div className="asset-row" key={asset.id}><span className="asset-symbol"><Factory size={18} /></span><div className="asset-copy"><strong>{asset.name}</strong><span>{asset.external_id}</span></div><span className="asset-type">{statusLabel(asset.asset_type)}</span></div>) : <EmptyState title="No assets registered" text="Add a workstation before sending inspection images." icon={<Factory size={21} />} />}</div>
    </div>
    <div className="tip-card"><Sparkles size={17} /><p><strong>Why scope matters</strong> — the baseline compares images from a single capture setup. Different products or workstations require separate validation and models.</p></div>
  </section>
}
