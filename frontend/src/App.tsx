import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity, AlertCircle, ArrowDownToLine, ArrowUpRight, Boxes, Check, ChevronDown,
  CircleHelp, Clock3, Factory, FileImage, Gauge, LogOut, Plus, Radio, Search,
  ShieldCheck, Sparkles, TriangleAlert, Upload, X,
} from 'lucide-react'
import { api } from './api'
import type {
  Asset,
  Inspection,
  InspectionSummary,
  ModelStatus,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  ServiceHealth,
} from './types'

type View = 'overview' | 'inspections' | 'assets'
const INSPECTION_PAGE_SIZE = 25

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
      <div className="login-bottom"><span className="status-dot" /> Configured API environment <span className="login-separator">•</span> Advisory mode</div>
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
  const [assetsAvailable, setAssetsAvailable] = useState<boolean | null>(null)
  const [inspections, setInspections] = useState<Inspection[]>([])
  const [model, setModel] = useState<ModelStatus | null>(null)
  const [summary, setSummary] = useState<InspectionSummary | null>(null)
  const [health, setHealth] = useState<ServiceHealth | null>(null)
  const [actor, setActor] = useState('')
  const [tenantId, setTenantId] = useState('')
  const [selected, setSelected] = useState<Inspection | null>(null)
  const [processMeasurements, setProcessMeasurements] = useState<ProcessMeasurement[]>([])
  const [processAssociations, setProcessAssociations] = useState<ProcessMeasurementAssociation[]>([])
  const [measurementsLoading, setMeasurementsLoading] = useState(false)
  const [measurementsError, setMeasurementsError] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [sortBy, setSortBy] = useState<'created_at' | 'status' | 'source_id'>('created_at')
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc')
  const [pageOffset, setPageOffset] = useState(0)
  const [listTotal, setListTotal] = useState(0)
  const [listLoading, setListLoading] = useState(false)
  const [listError, setListError] = useState('')
  const [listRevision, setListRevision] = useState(0)
  const outageObserved = useRef(false)
  const processContextRequest = useRef(0)

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled([
      api.assets(), api.inspections({ limit: 5 }), api.model(), api.inspectionSummary(), api.health(),
    ] as const)
    const errors: string[] = []
    const [assetResult, inspectionResult, modelResult, summaryResult, healthResult] = results
    if (assetResult.status === 'fulfilled') {
      setAssets(assetResult.value); setAssetsAvailable(true)
    } else {
      setAssets([]); setAssetsAvailable(false); errors.push('workstations')
    }
    if (inspectionResult.status === 'fulfilled') {
      setInspections(inspectionResult.value.rows); setListTotal(inspectionResult.value.total)
      setListError('')
      setSelected(current => current ? inspectionResult.value.rows.find(row => row.id === current.id) ?? null : null)
    } else {
      setInspections([]); setListTotal(0); setSelected(null); errors.push('recent inspections')
    }
    if (modelResult.status === 'fulfilled') setModel(modelResult.value)
    else { setModel(null); errors.push('model status') }
    if (summaryResult.status === 'fulfilled') setSummary(summaryResult.value)
    else { setSummary(null); errors.push('inspection summary') }
    if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
    else { setHealth(null); errors.push('API/database health') }
    if (errors.length) throw new Error(`Could not load current ${errors.join(', ')}. Retry when the service is available.`)
  }, [])
  const closeSelectedInspection = useCallback(() => setSelected(null), [])

  useEffect(() => {
    api.session().then(session => {
      setActor(session.actor); setTenantId(session.tenant_id); setAuthenticated(true)
    }).catch(() => setAuthenticated(false)).finally(() => setCheckingSession(false))
  }, [])

  useEffect(() => {
    if (!authenticated) return
    refresh().catch(cause => setError(cause instanceof Error ? cause.message : 'Could not load workspace'))
  }, [authenticated, refresh])

  async function handleRefresh() {
    setError('')
    try { await refresh() }
    catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not refresh workspace') }
  }

  useEffect(() => {
    if (!authenticated) return
    let active = true
    const check = () => api.health().then(value => {
      if (active) {
        setHealth(value)
        if (outageObserved.current) {
          outageObserved.current = false
          void refresh().then(() => setError('')).catch(cause => setError(cause instanceof Error ? cause.message : 'Could not reload workspace after reconnecting'))
        }
      }
    }).catch(() => {
      if (active) {
        outageObserved.current = true
        setHealth(null); setAssets([]); setAssetsAvailable(false); setInspections([]); setListTotal(0)
        setListError('Cannot reach the ForgeSight API. Check the connection and retry.')
        setModel(null); setSummary(null); setSelected(null)
        setError('API or database unavailable. Current records were cleared; retry after the service recovers.')
      }
    })
    const timer = window.setInterval(() => { void check() }, 15_000)
    return () => { active = false; window.clearInterval(timer) }
  }, [authenticated, refresh])

  useEffect(() => {
    if (!authenticated || view !== 'inspections') return
    let current = true
    setListLoading(true)
    setListError('')
    const timer = window.setTimeout(() => {
      api.inspections({
        search,
        status: statusFilter || undefined,
        limit: INSPECTION_PAGE_SIZE,
        offset: pageOffset,
        sortBy,
        sortOrder,
      }).then(page => {
        if (current) { setInspections(page.rows); setListTotal(page.total) }
      }).catch(cause => {
        if (current) {
          setInspections([]); setListTotal(0)
          setListError(cause instanceof Error ? cause.message : 'Could not load inspections. Retry the request.')
        }
      }).finally(() => { if (current) setListLoading(false) })
    }, 180)
    return () => { current = false; window.clearTimeout(timer) }
  }, [authenticated, view, search, statusFilter, pageOffset, sortBy, sortOrder, listRevision])

  useEffect(() => {
    const requestId = ++processContextRequest.current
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
    setProcessMeasurements([])
    setProcessAssociations([])
    Promise.all([
      api.measurements(assetExternalId),
      api.measurementAssociations(selected.id),
    ])
      .then(([rows, associations]) => {
        if (current && requestId === processContextRequest.current) {
          setProcessMeasurements(rows)
          setProcessAssociations(associations)
        }
      })
      .catch(cause => {
        if (current && requestId === processContextRequest.current) setMeasurementsError(cause instanceof Error ? cause.message : 'Could not load process readings')
      })
      .finally(() => { if (current && requestId === processContextRequest.current) setMeasurementsLoading(false) })
    return () => { current = false }
  }, [selected?.asset_external_id, selected?.id])

  async function refreshSelectedProcessContext() {
    if (!selected) return
    const requestId = ++processContextRequest.current
    setMeasurementsLoading(true)
    setMeasurementsError('')
    setProcessMeasurements([])
    setProcessAssociations([])
    try {
      const [rows, associations] = await Promise.all([
        api.measurements(selected.asset_external_id),
        api.measurementAssociations(selected.id),
      ])
      if (requestId === processContextRequest.current) {
        setProcessMeasurements(rows)
        setProcessAssociations(associations)
      }
    } catch (cause) {
      if (requestId === processContextRequest.current) {
        setProcessMeasurements([])
        setProcessAssociations([])
        setMeasurementsError(cause instanceof Error ? cause.message : 'Could not load process context')
      }
    } finally {
      if (requestId === processContextRequest.current) setMeasurementsLoading(false)
    }
  }

  async function handleLogin(key: string) {
    await api.login(key)
    const session = await api.session()
    setActor(session.actor); setTenantId(session.tenant_id); setAuthenticated(true); setError('')
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined); setAuthenticated(false); setSelected(null)
  }

  async function handleAsset(payload: { external_id: string; name: string; asset_type: string }): Promise<boolean> {
    setBusy(true); setError('')
    let saved = false
    try {
      await api.createAsset(payload); saved = true; setNotice('Workstation added to this workspace.')
      await refresh()
      return true
    }
    catch (cause) {
      setError(saved ? `Workstation was added, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}` : cause instanceof Error ? cause.message : 'Could not add workstation')
      return saved
    }
    finally { setBusy(false) }
  }

  async function handleInspection(form: FormData) {
    setBusy(true); setError('')
    let saved = false
    try {
      const row = await api.createInspection(form); saved = true
      setSearch(''); setStatusFilter(''); setPageOffset(0); setSelected(row); setView('inspections'); setListRevision(value => value + 1)
      setNotice('Inspection evidence received. Review its status before taking action.')
      await refresh()
    }
    catch (cause) { setError(saved ? `Inspection evidence was received, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}` : cause instanceof Error ? cause.message : 'Could not submit inspection') }
    finally { setBusy(false) }
  }

  async function handleReview(row: Inspection, disposition: string, reason: string) {
    setBusy(true); setError('')
    let saved = false
    try {
      await api.review(row.id, disposition, reason); saved = true
      setListRevision(value => value + 1); setNotice('Review recorded in the audit history.')
      await refresh()
    }
    catch (cause) { setError(saved ? `Review was recorded, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}` : cause instanceof Error ? cause.message : 'Could not save review') }
    finally { setBusy(false) }
  }

  async function handleMeasurementAssociationAction(
    action: 'link' | 'retract',
    targetId: string,
    reason: string,
  ): Promise<boolean> {
    if (!selected) return false
    setBusy(true); setMeasurementsError('')
    let saved = false
    try {
      if (action === 'link') {
        await api.linkMeasurement(selected.id, targetId, reason)
      } else {
        await api.retractMeasurementLink(selected.id, targetId, reason)
      }
      saved = true
      const [rows, associations] = await Promise.all([
        api.measurements(selected.asset_external_id),
        api.measurementAssociations(selected.id),
      ])
      setProcessMeasurements(rows)
      setProcessAssociations(associations)
      setNotice(action === 'link' ? 'Process reading linked with an operator rationale.' : 'Process reading link retracted with an audit record.')
      return true
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Could not update process reading link'
      if (saved) {
        setProcessMeasurements([]); setProcessAssociations([])
        setMeasurementsError(`The association was saved, but process context could not be refreshed: ${message}`)
        setNotice('Association change was recorded in the audit history.')
        return true
      }
      setMeasurementsError(message)
      return false
    } finally {
      setBusy(false)
    }
  }

  const actorLabel = actor.replaceAll('_', ' ').replaceAll('-', ' ')
  const actorInitials = actorLabel.split(' ').filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase()).join('')
  const lastVisible = Math.min(pageOffset + INSPECTION_PAGE_SIZE, listTotal)

  if (checkingSession) return <div className="screen-loading"><span className="spinner" />Checking secure session…</div>
  if (!authenticated) return <Login onLogin={handleLogin} />

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand-lockup"><span className="brand-mark"><Activity size={21} /></span><span>ForgeSight<span className="brand-ai"> AI</span></span></div>
      <div className="workspace-switch"><div className="workspace-avatar"><Factory size={16} /></div><div><strong>Quality workspace</strong><span>{tenantId ? `Tenant ${tenantId}` : 'Tenant unavailable'}</span></div><ChevronDown size={15} /></div>
      <span className="nav-label">WORKSPACE</span>
      <nav className="side-nav" aria-label="Main navigation">
        <button className={view === 'overview' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('overview'); setSelected(null) }}><Gauge size={18} />Overview</button>
        <button className={view === 'inspections' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('inspections'); setSelected(null) }}><FileImage size={18} />Inspections<span className="nav-count">{summary?.total ?? '—'}</span></button>
        <button className={view === 'assets' ? 'nav-item active' : 'nav-item'} onClick={() => { setView('assets'); setSelected(null) }}><Boxes size={18} />Workstations<span className="nav-count">{assets.length}</span></button>
      </nav>
      <div className="sidebar-spacer" />
      <div className="sidebar-safety"><span className="safety-icon"><ShieldCheck size={17} /></span><div><strong>Human in control</strong><p>AI findings are advisory. Use your approved inspection plan.</p></div></div>
      <div className="profile-row"><div className="profile-avatar">{actorInitials || '—'}</div><div className="profile-copy"><strong>{actorLabel || 'Authenticated operator'}</strong><span>Signed-in session</span></div><button className="icon-button" aria-label="Sign out" title="Sign out" onClick={handleLogout}><LogOut size={17} /></button></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><div className="breadcrumb"><span>Quality workspace</span><span className="crumb-sep">/</span><strong>{view === 'overview' ? 'Overview' : view === 'inspections' ? 'Inspections' : 'Workstations'}</strong></div><div className="topbar-right"><span className={health?.status === 'ok' ? 'connection-pill' : 'connection-pill disconnected'}><span className="status-dot" />{health?.status === 'ok' ? 'API reachable' : 'API unavailable'}</span><button className="icon-button help-button" title="Refresh workspace" aria-label="Refresh workspace" onClick={handleRefresh}><ArrowDownToLine size={17} /></button><div className="top-avatar">{actorInitials || '—'}</div></div></header>
      <div className="page-content">
        {error && <div className="toast error-toast"><AlertCircle size={17} />{error}<button onClick={() => setError('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {notice && <div className="toast success-toast"><Check size={17} />{notice}<button onClick={() => setNotice('')} aria-label="Dismiss"><X size={16} /></button></div>}
        {view === 'overview' && <Overview inspections={inspections} assets={assets} assetsAvailable={assetsAvailable} model={model} summary={summary} health={health} onNew={() => setView('inspections')} onSelect={row => { setSelected(row); setView('inspections') }} />}
        {view === 'inspections' && <section>
          <div className="page-heading"><div><span className="eyebrow">QUALITY OPERATIONS</span><h1>Inspection evidence</h1><p>Review incoming observations and their model evidence.</p></div><button className="button primary" onClick={() => document.getElementById('inspection-upload')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}><Plus size={17} />New inspection</button></div>
          <UploadPanel assets={assets} busy={busy} onSubmit={handleInspection} />
          <div className="section-heading table-heading"><div><h2>Inspection records</h2><span className="subtle">{listLoading ? 'Loading records…' : `${listTotal} matching records`}</span></div><label className="search-box"><Search size={16} /><input value={search} onChange={event => { setSearch(event.target.value); setPageOffset(0) }} placeholder="Search observations" aria-label="Search inspections" /></label></div>
          <div className="inspection-controls"><label>Result status<select aria-label="Filter by result status" value={statusFilter} onChange={event => { setStatusFilter(event.target.value); setPageOffset(0) }}><option value="">All statuses</option><option value="not_evaluated">Not evaluated</option><option value="normal_pattern_review">Normal pattern review</option><option value="anomaly_review">Anomaly review</option><option value="inference_error">Inference error</option></select></label><label>Sort by<select aria-label="Sort inspections" value={sortBy} onChange={event => setSortBy(event.target.value as typeof sortBy)}><option value="created_at">Received time</option><option value="status">Result status</option><option value="source_id">Observation ID</option></select></label><label>Order<select aria-label="Sort order" value={sortOrder} onChange={event => setSortOrder(event.target.value as typeof sortOrder)}><option value="desc">Descending</option><option value="asc">Ascending</option></select></label></div>
          {listLoading && inspections.length === 0 ? <div className="screen-loading"><span className="spinner" />Loading inspections…</div> : <InspectionTable rows={inspections} selectedId={selected?.id} onSelect={setSelected} error={listError} />}
          {listError && <div className="inline-error list-error" role="alert"><AlertCircle size={15} /><span>{listError}</span><button className="button outline" onClick={() => setListRevision(value => value + 1)}>Retry</button></div>}
          <div className="pagination-controls"><span>{listError ? 'Inspection records unavailable' : listTotal ? `Showing ${pageOffset + 1}–${lastVisible} of ${listTotal}` : 'No inspection records'}</span><div><button className="button outline" disabled={pageOffset === 0 || listLoading} onClick={() => setPageOffset(Math.max(0, pageOffset - INSPECTION_PAGE_SIZE))}>Previous</button><button className="button outline" disabled={lastVisible >= listTotal || listLoading} onClick={() => setPageOffset(pageOffset + INSPECTION_PAGE_SIZE)}>Next</button></div></div>
          {selected && <InspectionDetail key={selected.id} row={selected} busy={busy} processMeasurements={processMeasurements} processAssociations={processAssociations} measurementsLoading={measurementsLoading} measurementsError={measurementsError} onRefreshProcessContext={refreshSelectedProcessContext} onMeasurementAssociationAction={handleMeasurementAssociationAction} onReview={handleReview} onClose={closeSelectedInspection} />}
        </section>}
        {view === 'assets' && <AssetsView assets={assets} assetsAvailable={assetsAvailable} busy={busy} onCreate={handleAsset} onRefresh={handleRefresh} />}
      </div>
      <footer className="page-footer"><span>ForgeSight AI <b>•</b> M1 local prototype</span><span><ShieldCheck size={14} /> Advisory mode · No machine control</span></footer>
    </main>
  </div>
}

function Overview({ inspections, assets, assetsAvailable, model, summary, health, onNew, onSelect }: {
  inspections: Inspection[]; assets: Asset[]; assetsAvailable: boolean | null; model: ModelStatus | null; summary: InspectionSummary | null; health: ServiceHealth | null; onNew: () => void; onSelect: (row: Inspection) => void
}) {
  return <>
    <div className="welcome-row"><div><span className="eyebrow">{new Intl.DateTimeFormat(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' }).format(new Date()).toUpperCase()}</span><h1>Quality overview</h1><p>Here’s the latest activity from this workspace.</p></div><button className="button primary" onClick={onNew}><Plus size={17} />New inspection</button></div>
    <div className="prototype-banner"><div className="banner-icon"><Sparkles size={19} /></div><div><strong>Build your visual baseline</strong><p>Register a workstation, then train the fixed-view model with authorized normal images to enable advisory comparisons.</p></div><span className="beta-tag">M1 FOUNDATION</span></div>
    <div className="metric-grid">
      <Metric label="INSPECTIONS" value={summary?.total ?? '—'} icon={<FileImage size={18} />} accent="teal" foot="Persisted observations" />
      <Metric label="NEEDS REVIEW" value={summary?.needs_review ?? '—'} icon={<TriangleAlert size={18} />} accent="amber" foot="Includes unassessed results" />
      <Metric label="WORKSTATIONS" value={assetsAvailable ? assets.length : '—'} icon={<Factory size={18} />} accent="blue" foot={assetsAvailable ? 'Registered in this tenant' : 'Registry unavailable'} />
      <Metric label="MODEL STATUS" value={model === null ? '—' : model.available ? 'Active' : 'Not set'} icon={<Activity size={18} />} accent={model?.available ? 'green' : 'slate'} foot={model?.metadata?.model_version ?? (model ? 'No compatible baseline' : 'Service unavailable')} />
    </div>
    <div className="overview-grid">
      <section className="surface recent-panel"><div className="section-heading"><div><h2>Recent inspection activity</h2><span className="subtle">Latest observations</span></div><button className="text-button" onClick={onNew}>Add evidence <ArrowUpRight size={15} /></button></div>
        {inspections.length ? <InspectionTable rows={inspections.slice(0, 5)} onSelect={onSelect} compact /> : <EmptyState title="No inspection evidence yet" text="Register a workstation and upload authorized inspection evidence to begin." icon={<FileImage size={21} />} />}
      </section>
      <section className="surface readiness-panel"><div className="section-heading"><div><h2>System readiness</h2><span className="subtle">{health?.environment ?? 'Environment unavailable'}</span></div><span className={health?.status === 'ok' ? 'ready-badge' : 'ready-badge unavailable'}><span className="status-dot" />{health?.status === 'ok' ? 'Reachable' : 'Unavailable'}</span></div>
        <ReadinessRow icon={<Radio size={17} />} label="API service" status={health?.status === 'ok' ? 'Reachable' : 'Unavailable'} good={health?.status === 'ok'} />
        <ReadinessRow icon={<Boxes size={17} />} label="Asset registry" status={assetsAvailable === null ? 'Loading' : assetsAvailable ? `${assets.length} workstations` : 'Unavailable'} good={assetsAvailable === true && assets.length > 0} />
        <ReadinessRow icon={<Sparkles size={17} />} label="Visual baseline" status={model === null ? 'Unavailable' : model.available ? model.metadata?.model_version ?? 'Active' : 'Not configured'} good={Boolean(model?.available)} />
        <div className="readiness-note"><ShieldCheck size={16} /><p>Inspection results are advisory and do not replace required quality checks.</p></div>
      </section>
    </div>
    <div className="footnote"><Clock3 size={14} /><span>Inspection outcomes remain advisory and do not control machines or replace required checks.</span></div>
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

function InspectionTable({ rows, selectedId, onSelect, compact = false, error = '' }: { rows: Inspection[]; selectedId?: string; onSelect: (row: Inspection) => void; compact?: boolean; error?: string }) {
  if (!rows.length && error) return null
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

function InspectionDetail({ row, busy, processMeasurements, processAssociations, measurementsLoading, measurementsError, onRefreshProcessContext, onMeasurementAssociationAction, onReview, onClose }: {
  row: Inspection
  busy: boolean
  processMeasurements: ProcessMeasurement[]
  processAssociations: ProcessMeasurementAssociation[]
  measurementsLoading: boolean
  measurementsError: string
  onRefreshProcessContext: () => Promise<void>
  onMeasurementAssociationAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
  onReview: (row: Inspection, disposition: string, reason: string) => Promise<void>
  onClose: () => void
}) {
  const [reason, setReason] = useState('Reviewed in ForgeSight workspace')
  const dialogRef = useRef<HTMLElement>(null)
  useEffect(() => {
    const dialog = dialogRef.current
    const previouslyFocused = document.activeElement instanceof HTMLElement
      ? document.activeElement
      : null
    const closeButton = dialog?.querySelector<HTMLButtonElement>('.drawer-head button')
    closeButton?.focus()
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(
        'a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])',
      )).filter(element => element.getAttribute('aria-hidden') !== 'true' && element.getClientRects().length > 0)
      if (!focusable.length) {
        event.preventDefault()
        dialog.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        last?.focus()
      } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        first?.focus()
      }
    }
    dialog?.addEventListener('keydown', handleKeyDown)
    return () => {
      dialog?.removeEventListener('keydown', handleKeyDown)
      if (previouslyFocused?.isConnected) previouslyFocused.focus()
    }
  }, [onClose])
  return <div className="detail-backdrop" role="presentation" onClick={onClose}><aside ref={dialogRef} tabIndex={-1} className="detail-drawer" role="dialog" aria-modal="true" aria-label="Inspection details" onClick={event => event.stopPropagation()}>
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
        onRefresh={onRefreshProcessContext}
        onAction={onMeasurementAssociationAction}
      />
      <div className="detail-section review-section"><h3>Record a human review</h3><label htmlFor="review-reason">Review note</label><textarea id="review-reason" value={reason} onChange={event => setReason(event.target.value)} rows={2} minLength={3} /><div className="review-actions"><button className="button secondary" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'inconclusive', reason)}>Inconclusive</button><button className="button outline" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'false_positive', reason)}>False positive</button><button className="button review-primary" disabled={busy || reason.trim().length < 3} onClick={() => onReview(row, 'confirmed_defect', reason)}>Flag defect</button></div><p>These labels are reviewer feedback, not a production disposition.</p></div>
    </div>
  </aside></div>
}

function ProcessContext({ inspectionId, measurements, associations, loading, busy, error, onAction, onRefresh }: {
  inspectionId: string
  measurements: ProcessMeasurement[]
  associations: ProcessMeasurementAssociation[]
  loading: boolean
  busy: boolean
  error: string
  onAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
  onRefresh: () => Promise<void>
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
      : error ? <div className="process-context-state process-context-error" role="alert"><span>Process context unavailable: {error}</span><button className="button outline" disabled={busy || loading} onClick={() => void onRefresh()}>Retry</button></div>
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

function AssetsView({ assets, assetsAvailable, busy, onCreate, onRefresh }: { assets: Asset[]; assetsAvailable: boolean | null; busy: boolean; onCreate: (payload: { external_id: string; name: string; asset_type: string }) => Promise<boolean>; onRefresh: () => void }) {
  const [externalId, setExternalId] = useState('')
  const [name, setName] = useState('')
  const [assetType, setAssetType] = useState('workstation')
  async function submit(event: FormEvent) { event.preventDefault(); const created = await onCreate({ external_id: externalId, name, asset_type: assetType }); if (created) { setExternalId(''); setName('') } }
  return <section><div className="page-heading"><div><span className="eyebrow">PLANT CONFIGURATION</span><h1>Workstations</h1><p>Scope a visual baseline to a specific product and capture point.</p></div></div>
    <div className="assets-layout"><form className="surface asset-form" onSubmit={submit}><div className="form-icon"><Factory size={19} /></div><h2>Register a workstation</h2><p>Asset identifiers are unique within this local workspace.</p><label>External ID<input value={externalId} onChange={event => setExternalId(event.target.value)} placeholder="e.g. LINE-01-INSPECT-02" required maxLength={100} /></label><label>Display name<input value={name} onChange={event => setName(event.target.value)} placeholder="Final visual inspection" required maxLength={200} /></label><label>Asset type<select value={assetType} onChange={event => setAssetType(event.target.value)}><option value="workstation">Workstation</option><option value="machine">Machine</option><option value="line">Production line</option><option value="plant">Plant</option></select></label><button className="button primary full" disabled={busy}><Plus size={16} />{busy ? 'Saving…' : 'Add workstation'}</button></form>
      <div className="surface asset-list"><div className="section-heading"><div><h2>Registered assets</h2><span className="subtle">{assetsAvailable === true ? `${assets.length} total` : assetsAvailable === false ? 'Unavailable' : 'Loading'}</span></div><span className="local-tag">API DATA</span></div>{assetsAvailable === null ? <div className="screen-loading"><span className="spinner" />Loading workstations…</div> : assetsAvailable === false ? <div className="inline-error" role="alert"><AlertCircle size={15} /><span>Workstation records could not be loaded.</span><button className="button outline" onClick={onRefresh}>Retry</button></div> : assets.length ? assets.map(asset => <div className="asset-row" key={asset.id}><span className="asset-symbol"><Factory size={18} /></span><div className="asset-copy"><strong>{asset.name}</strong><span>{asset.external_id}</span></div><span className="asset-type">{statusLabel(asset.asset_type)}</span></div>) : <EmptyState title="No assets registered" text="Add a workstation before sending inspection images." icon={<Factory size={21} />} />}</div>
    </div>
    <div className="tip-card"><Sparkles size={17} /><p><strong>Why scope matters</strong> — the baseline compares images from a single capture setup. Different products or workstations require separate validation and models.</p></div>
  </section>
}
