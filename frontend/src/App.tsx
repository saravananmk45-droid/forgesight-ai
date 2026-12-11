import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowDownToLine,
  Bell,
  Boxes,
  Check,
  ChevronDown,
  Factory,
  FileBarChart2,
  FileImage,
  Gauge,
  LogOut,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from 'lucide-react'
import { api, setUnauthorizedHandler } from './api'
import {
  buildEndSessionUrl,
  completeKeycloakCallback,
  hasOidcCallbackParams,
  startKeycloakLogin,
} from './auth/pkce'
import { InspectionTable } from './components/Common'
import { InspectionDetail } from './components/InspectionDetail'
import { Login } from './components/Login'
import { Overview } from './components/Overview'
import { UploadPanel } from './components/UploadPanel'
import { AdminView } from './pages/AdminView'
import { AssetsView } from './pages/AssetsView'
import { GovernanceView } from './pages/GovernanceView'
import { IntelligenceView } from './pages/IntelligenceView'
import { ReportsView } from './pages/ReportsView'
import { WorkflowsView } from './pages/WorkflowsView'
import type {
  Asset,
  Inspection,
  InspectionSummary,
  ModelStatus,
  OidcPublicConfig,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  ReviewRecord,
  ServiceHealth,
} from './types'
import { hasAnyPermission } from './utils/format'

type View =
  | 'overview'
  | 'inspections'
  | 'assets'
  | 'intelligence'
  | 'governance'
  | 'workflows'
  | 'reports'
  | 'admin'
const INSPECTION_PAGE_SIZE = 25

type CompletedOidcBootstrap = {
  idToken?: string
  endSessionEndpoint?: string
  clientId: string
}

let inFlightOidcBootstrap: {
  search: string
  promise: Promise<CompletedOidcBootstrap>
} | null = null

function executeOidcCallbackOnce(search: string): Promise<CompletedOidcBootstrap> {
  if (inFlightOidcBootstrap && inFlightOidcBootstrap.search === search) {
    return inFlightOidcBootstrap.promise
  }
  const promise = (async () => {
    try {
      const tokens = await completeKeycloakCallback(search)
      await api.exchangeOidcSession(tokens.accessToken)
      return {
        idToken: tokens.idToken,
        endSessionEndpoint: tokens.endSessionEndpoint,
        clientId: tokens.clientId,
      }
    } finally {
      window.history.replaceState({}, document.title, window.location.pathname)
      window.setTimeout(() => {
        if (inFlightOidcBootstrap?.search === search) {
          inFlightOidcBootstrap = null
        }
      }, 1000)
    }
  })()
  inFlightOidcBootstrap = { search, promise }
  return promise
}

export default function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  const [oidcConfig, setOidcConfig] = useState<OidcPublicConfig | null>(null)
  const [authError, setAuthError] = useState('')
  const [view, setView] = useState<View>('overview')
  const [assets, setAssets] = useState<Asset[]>([])
  const [assetsAvailable, setAssetsAvailable] = useState<boolean | null>(null)
  const [inspections, setInspections] = useState<Inspection[]>([])
  const [model, setModel] = useState<ModelStatus | null>(null)
  const [summary, setSummary] = useState<InspectionSummary | null>(null)
  const [health, setHealth] = useState<ServiceHealth | null>(null)
  const [actor, setActor] = useState('')
  const [tenantId, setTenantId] = useState('')
  const [permissions, setPermissions] = useState<string[]>([])
  const [selected, setSelected] = useState<Inspection | null>(null)
  const [selectedReviews, setSelectedReviews] = useState<ReviewRecord[]>([])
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
  const oidcLogoutMeta = useRef<{
    idToken?: string
    endSessionEndpoint?: string
    clientId: string
  } | null>(null)

  const refresh = useCallback(async () => {
    const results = await Promise.allSettled([
      api.assets(),
      api.inspections({ limit: 5 }),
      api.model(),
      api.inspectionSummary(),
      api.health(),
    ] as const)
    const errors: string[] = []
    const [assetResult, inspectionResult, modelResult, summaryResult, healthResult] = results
    if (assetResult.status === 'fulfilled') {
      setAssets(assetResult.value)
      setAssetsAvailable(true)
    } else {
      setAssets([])
      setAssetsAvailable(false)
      errors.push('workstations')
    }
    if (inspectionResult.status === 'fulfilled') {
      setInspections(inspectionResult.value.rows)
      setListTotal(inspectionResult.value.total)
      setListError('')
      setSelected(current =>
        current ? inspectionResult.value.rows.find(row => row.id === current.id) ?? null : null,
      )
    } else {
      setInspections([])
      setListTotal(0)
      setSelected(null)
      errors.push('recent inspections')
    }
    if (modelResult.status === 'fulfilled') setModel(modelResult.value)
    else {
      setModel(null)
      errors.push('model status')
    }
    if (summaryResult.status === 'fulfilled') setSummary(summaryResult.value)
    else {
      setSummary(null)
      errors.push('inspection summary')
    }
    if (healthResult.status === 'fulfilled') setHealth(healthResult.value)
    else {
      setHealth(null)
      errors.push('API/database health')
    }
    if (errors.length) {
      throw new Error(`Could not load current ${errors.join(', ')}. Retry when the service is available.`)
    }
  }, [])

  const closeSelectedInspection = useCallback(() => setSelected(null), [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      oidcLogoutMeta.current = null
      setAuthenticated(false)
      setSelected(null)
      setPermissions([])
      setAuthError('Your session expired or was revoked. Please sign in again.')
    })
    return () => setUnauthorizedHandler(null)
  }, [])

  useEffect(() => {
    let active = true
    async function bootstrapAuth() {
      const configPromise = api.oidcConfig().catch(() => null)
      const currentSearch = window.location.search
      if (hasOidcCallbackParams(currentSearch)) {
        try {
          const meta = await executeOidcCallbackOnce(currentSearch)
          oidcLogoutMeta.current = meta
          const session = await api.session()
          if (active) {
            setActor(session.actor)
            setTenantId(session.tenant_id)
            setPermissions(session.permissions ?? [])
            setAuthenticated(true)
            setAuthError('')
          }
        } catch (cause) {
          if (active) {
            setAuthenticated(false)
            setAuthError(cause instanceof Error ? cause.message : 'Keycloak authentication failed')
          }
        } finally {
          const cfg = await configPromise
          if (active) {
            setOidcConfig(cfg)
            setCheckingSession(false)
          }
        }
        return
      }

      try {
        const [session, cfg] = await Promise.all([api.session(), configPromise])
        if (active) {
          setOidcConfig(cfg)
          setActor(session.actor)
          setTenantId(session.tenant_id)
          setPermissions(session.permissions ?? [])
          setAuthenticated(true)
        }
      } catch {
        const cfg = await configPromise
        if (active) {
          setOidcConfig(cfg)
          setAuthenticated(false)
        }
      } finally {
        if (active) setCheckingSession(false)
      }
    }
    void bootstrapAuth()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    if (!authenticated) return
    refresh().catch(cause => setError(cause instanceof Error ? cause.message : 'Could not load workspace'))
  }, [authenticated, refresh])

  async function handleRefresh() {
    setError('')
    try {
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not refresh workspace')
    }
  }

  useEffect(() => {
    if (!authenticated) return
    let active = true
    const check = () =>
      api
        .health()
        .then(value => {
          if (active) {
            setHealth(value)
            if (outageObserved.current) {
              outageObserved.current = false
              void refresh()
                .then(() => setError(''))
                .catch(cause =>
                  setError(
                    cause instanceof Error ? cause.message : 'Could not reload workspace after reconnecting',
                  ),
                )
            }
          }
        })
        .catch(() => {
          if (active) {
            outageObserved.current = true
            setHealth(null)
            setAssets([])
            setAssetsAvailable(false)
            setInspections([])
            setListTotal(0)
            setListError('Cannot reach the ForgeSight API. Check the connection and retry.')
            setModel(null)
            setSummary(null)
            setSelected(null)
            setError('API or database unavailable. Current records were cleared; retry after the service recovers.')
          }
        })
    const timer = window.setInterval(() => {
      void check()
    }, 15_000)
    return () => {
      active = false
      window.clearInterval(timer)
    }
  }, [authenticated, refresh])

  useEffect(() => {
    if (!authenticated || view !== 'inspections') return
    let current = true
    setListLoading(true)
    setListError('')
    const timer = window.setTimeout(() => {
      api
        .inspections({
          search,
          status: statusFilter || undefined,
          limit: INSPECTION_PAGE_SIZE,
          offset: pageOffset,
          sortBy,
          sortOrder,
        })
        .then(page => {
          if (current) {
            setInspections(page.rows)
            setListTotal(page.total)
          }
        })
        .catch(cause => {
          if (current) {
            setInspections([])
            setListTotal(0)
            setListError(cause instanceof Error ? cause.message : 'Could not load inspections. Retry the request.')
          }
        })
        .finally(() => {
          if (current) setListLoading(false)
        })
    }, 180)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [authenticated, view, search, statusFilter, pageOffset, sortBy, sortOrder, listRevision])

  useEffect(() => {
    const requestId = ++processContextRequest.current
    const assetExternalId = selected?.asset_external_id
    if (!assetExternalId || !selected) {
      setProcessMeasurements([])
      setProcessAssociations([])
      setSelectedReviews([])
      setMeasurementsError('')
      setMeasurementsLoading(false)
      return
    }
    let current = true
    setMeasurementsLoading(true)
    setMeasurementsError('')
    setProcessMeasurements([])
    setProcessAssociations([])
    setSelectedReviews([])
    Promise.all([
      api.measurements(assetExternalId),
      api.measurementAssociations(selected.id),
      api.reviews(selected.id).catch(() => []),
    ])
      .then(([rows, associations, reviews]) => {
        if (current && requestId === processContextRequest.current) {
          setProcessMeasurements(rows)
          setProcessAssociations(associations)
          setSelectedReviews(reviews)
        }
      })
      .catch(cause => {
        if (current && requestId === processContextRequest.current) {
          setMeasurementsError(cause instanceof Error ? cause.message : 'Could not load process readings')
        }
      })
      .finally(() => {
        if (current && requestId === processContextRequest.current) setMeasurementsLoading(false)
      })
    return () => {
      current = false
    }
  }, [selected?.asset_external_id, selected?.id])

  async function refreshSelectedProcessContext() {
    if (!selected) return
    const requestId = ++processContextRequest.current
    setMeasurementsLoading(true)
    setMeasurementsError('')
    setProcessMeasurements([])
    setProcessAssociations([])
    try {
      const [rows, associations, reviews] = await Promise.all([
        api.measurements(selected.asset_external_id),
        api.measurementAssociations(selected.id),
        api.reviews(selected.id).catch(() => []),
      ])
      if (requestId === processContextRequest.current) {
        setProcessMeasurements(rows)
        setProcessAssociations(associations)
        setSelectedReviews(reviews)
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

  async function applySession() {
    const session = await api.session()
    setActor(session.actor)
    setTenantId(session.tenant_id)
    setPermissions(session.permissions ?? [])
    setAuthenticated(true)
    setError('')
  }

  async function handleLoginKey(key: string) {
    setAuthError('')
    await api.login(key)
    await applySession()
  }

  async function handleLoginUser(username: string, password: string) {
    setAuthError('')
    await api.loginUser(username, password)
    await applySession()
  }

  async function handleLoginKeycloak() {
    if (!oidcConfig) {
      throw new Error('Keycloak OIDC configuration is unavailable')
    }
    setAuthError('')
    await startKeycloakLogin(oidcConfig)
  }

  async function handleLogout() {
    const logoutMeta = oidcLogoutMeta.current
    oidcLogoutMeta.current = null
    await api.logout().catch(() => undefined)
    setAuthenticated(false)
    setSelected(null)
    setPermissions([])
    if (logoutMeta?.endSessionEndpoint) {
      window.location.assign(
        buildEndSessionUrl({
          endSessionEndpoint: logoutMeta.endSessionEndpoint,
          postLogoutRedirectUri: `${window.location.origin}/`,
          clientId: logoutMeta.clientId,
          idTokenHint: logoutMeta.idToken,
        }),
      )
    }
  }

  async function handleAsset(payload: {
    external_id: string
    name: string
    asset_type: string
    parent_external_id?: string | null
  }): Promise<boolean> {
    setBusy(true)
    setError('')
    let saved = false
    try {
      await api.createAsset(payload)
      saved = true
      setNotice('Workstation added to this workspace.')
      await refresh()
      return true
    } catch (cause) {
      setError(
        saved
          ? `Workstation was added, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}`
          : cause instanceof Error
            ? cause.message
            : 'Could not add workstation',
      )
      return saved
    } finally {
      setBusy(false)
    }
  }

  async function handleDeleteAsset(externalId: string) {
    setBusy(true)
    setError('')
    try {
      await api.deleteAsset(externalId)
      setNotice(`Asset '${externalId}' deleted.`)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not delete asset')
    } finally {
      setBusy(false)
    }
  }

  async function handleInspection(form: FormData) {
    setBusy(true)
    setError('')
    let saved = false
    try {
      const row = await api.createInspection(form)
      saved = true
      setSearch('')
      setStatusFilter('')
      setPageOffset(0)
      setSelected(row)
      setView('inspections')
      setListRevision(value => value + 1)
      setNotice('Inspection evidence received. Review its status before taking action.')
      await refresh()
    } catch (cause) {
      setError(
        saved
          ? `Inspection evidence was received, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}`
          : cause instanceof Error
            ? cause.message
            : 'Could not submit inspection',
      )
    } finally {
      setBusy(false)
    }
  }

  async function handleReview(row: Inspection, disposition: string, reason: string) {
    setBusy(true)
    setError('')
    let saved = false
    try {
      const savedReview = await api.review(row.id, disposition, reason)
      saved = true
      setSelectedReviews(prev => [savedReview, ...prev])
      setListRevision(value => value + 1)
      setNotice('Review recorded in the audit history.')
      await refresh()
    } catch (cause) {
      setError(
        saved
          ? `Review was recorded, but the workspace could not be fully refreshed: ${cause instanceof Error ? cause.message : 'Refresh failed'}`
          : cause instanceof Error
            ? cause.message
            : 'Could not save review',
      )
    } finally {
      setBusy(false)
    }
  }

  async function handleMeasurementAssociationAction(
    action: 'link' | 'retract',
    targetId: string,
    reason: string,
  ): Promise<boolean> {
    if (!selected) return false
    setBusy(true)
    setMeasurementsError('')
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
      setNotice(
        action === 'link'
          ? 'Process reading linked with an operator rationale.'
          : 'Process reading link retracted with an audit record.',
      )
      return true
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Could not update process reading link'
      if (saved) {
        setProcessMeasurements([])
        setProcessAssociations([])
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
  const actorInitials = actorLabel
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map(part => part[0]?.toUpperCase())
    .join('')
  const lastVisible = Math.min(pageOffset + INSPECTION_PAGE_SIZE, listTotal)

  const canIntelligence = hasAnyPermission(permissions, ['intelligence:read', 'simulations:run'])
  const canGovernance = hasAnyPermission(permissions, ['datasets:read', 'models:read', 'approvals:decide'])
  const canWorkflows = hasAnyPermission(permissions, ['workflows:read', 'workflows:write'])
  const canReports = hasAnyPermission(permissions, ['reports:read', 'audit:read'])
  const canAdmin = hasAnyPermission(permissions, ['users:manage', 'tenants:manage'])

  const viewTitle: Record<View, string> = {
    overview: 'Overview',
    inspections: 'Inspections',
    assets: 'Workstations',
    intelligence: 'Platform Intelligence',
    governance: 'AI Governance',
    workflows: 'Workflows',
    reports: 'Reports & Audit',
    admin: 'Administration',
  }

  if (checkingSession) {
    return (
      <div className="screen-loading">
        <span className="spinner" />
        Checking secure session…
      </div>
    )
  }
  if (!authenticated) {
    return (
      <Login
        onLoginKey={handleLoginKey}
        onLoginUser={handleLoginUser}
        onLoginKeycloak={handleLoginKeycloak}
        oidcConfig={oidcConfig}
        initialError={authError}
      />
    )
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-lockup">
          <span className="brand-mark">
            <Activity size={21} />
          </span>
          <span>
            ForgeSight<span className="brand-ai"> AI</span>
          </span>
        </div>
        <div className="workspace-switch">
          <div className="workspace-avatar">
            <Factory size={16} />
          </div>
          <div>
            <strong>Quality workspace</strong>
            <span>{tenantId ? `Tenant ${tenantId}` : 'Tenant unavailable'}</span>
          </div>
          <ChevronDown size={15} />
        </div>
        <span className="nav-label">WORKSPACE</span>
        <nav className="side-nav" aria-label="Main navigation">
          <button
            className={view === 'overview' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('overview')
              setSelected(null)
            }}
          >
            <Gauge size={18} />
            Overview
          </button>
          <button
            className={view === 'inspections' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('inspections')
              setSelected(null)
            }}
          >
            <FileImage size={18} />
            Inspections
            <span className="nav-count">{summary?.total ?? '—'}</span>
          </button>
          <button
            className={view === 'assets' ? 'nav-item active' : 'nav-item'}
            onClick={() => {
              setView('assets')
              setSelected(null)
            }}
          >
            <Boxes size={18} />
            Workstations
            <span className="nav-count">{assets.length}</span>
          </button>
          {canIntelligence && (
            <button
              className={view === 'intelligence' ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                setView('intelligence')
                setSelected(null)
              }}
            >
              <Sparkles size={18} />
              Intelligence
            </button>
          )}
          {canGovernance && (
            <button
              className={view === 'governance' ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                setView('governance')
                setSelected(null)
              }}
            >
              <ShieldCheck size={18} />
              AI Governance
            </button>
          )}
          {canWorkflows && (
            <button
              className={view === 'workflows' ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                setView('workflows')
                setSelected(null)
              }}
            >
              <Bell size={18} />
              Workflows
            </button>
          )}
          {canReports && (
            <button
              className={view === 'reports' ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                setView('reports')
                setSelected(null)
              }}
            >
              <FileBarChart2 size={18} />
              Reports & Audit
            </button>
          )}
          {canAdmin && (
            <button
              className={view === 'admin' ? 'nav-item active' : 'nav-item'}
              onClick={() => {
                setView('admin')
                setSelected(null)
              }}
            >
              <Users size={18} />
              Administration
            </button>
          )}
        </nav>
        <div className="sidebar-spacer" />
        <div className="sidebar-safety">
          <span className="safety-icon">
            <ShieldCheck size={17} />
          </span>
          <div>
            <strong>Human in control</strong>
            <p>AI findings are advisory. Use your approved inspection plan.</p>
          </div>
        </div>
        <div className="profile-row">
          <div className="profile-avatar">{actorInitials || '—'}</div>
          <div className="profile-copy">
            <strong>{actorLabel || 'Authenticated operator'}</strong>
            <span>Signed-in session</span>
          </div>
          <button className="icon-button" aria-label="Sign out" title="Sign out" onClick={handleLogout}>
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Quality workspace</span>
            <span className="crumb-sep">/</span>
            <strong>{viewTitle[view]}</strong>
          </div>
          <div className="topbar-right">
            <span className={health?.status === 'ok' ? 'connection-pill' : 'connection-pill disconnected'}>
              <span className="status-dot" />
              {health?.status === 'ok' ? 'API reachable' : 'API unavailable'}
            </span>
            <button
              className="icon-button help-button"
              title="Refresh workspace"
              aria-label="Refresh workspace"
              onClick={handleRefresh}
            >
              <ArrowDownToLine size={17} />
            </button>
            <div className="top-avatar">{actorInitials || '—'}</div>
          </div>
        </header>
        <div className="page-content">
          {error && (
            <div className="toast error-toast" role="alert">
              <AlertCircle size={17} />
              {error}
              <button onClick={() => setError('')} aria-label="Dismiss">
                <X size={16} />
              </button>
            </div>
          )}
          {notice && (
            <div className="toast success-toast" role="status">
              <Check size={17} />
              {notice}
              <button onClick={() => setNotice('')} aria-label="Dismiss">
                <X size={16} />
              </button>
            </div>
          )}
          {view === 'overview' && (
            <Overview
              inspections={inspections}
              assets={assets}
              assetsAvailable={assetsAvailable}
              model={model}
              summary={summary}
              health={health}
              onNew={() => setView('inspections')}
              onSelect={row => {
                setSelected(row)
                setView('inspections')
              }}
            />
          )}
          {view === 'inspections' && (
            <section>
              <div className="page-heading">
                <div>
                  <span className="eyebrow">QUALITY OPERATIONS</span>
                  <h1>Inspection evidence</h1>
                  <p>Review incoming observations and their model evidence.</p>
                </div>
                <button
                  className="button primary"
                  onClick={() => document.getElementById('inspection-upload')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}
                >
                  <Plus size={17} />
                  New inspection
                </button>
              </div>
              <UploadPanel assets={assets} busy={busy} onSubmit={handleInspection} />
              <div className="section-heading table-heading">
                <div>
                  <h2>Inspection records</h2>
                  <span className="subtle">{listLoading ? 'Loading records…' : `${listTotal} matching records`}</span>
                </div>
                <label className="search-box">
                  <Search size={16} />
                  <input
                    value={search}
                    onChange={event => {
                      setSearch(event.target.value)
                      setPageOffset(0)
                    }}
                    placeholder="Search observations"
                    aria-label="Search inspections"
                  />
                </label>
              </div>
              <div className="inspection-controls">
                <label>
                  Result status
                  <select
                    aria-label="Filter by result status"
                    value={statusFilter}
                    onChange={event => {
                      setStatusFilter(event.target.value)
                      setPageOffset(0)
                    }}
                  >
                    <option value="">All statuses</option>
                    <option value="not_evaluated">Not evaluated</option>
                    <option value="normal_pattern_review">Normal pattern review</option>
                    <option value="anomaly_review">Anomaly review</option>
                    <option value="inference_error">Inference error</option>
                  </select>
                </label>
                <label>
                  Sort by
                  <select
                    aria-label="Sort inspections"
                    value={sortBy}
                    onChange={event => setSortBy(event.target.value as typeof sortBy)}
                  >
                    <option value="created_at">Received time</option>
                    <option value="status">Result status</option>
                    <option value="source_id">Observation ID</option>
                  </select>
                </label>
                <label>
                  Order
                  <select
                    aria-label="Sort order"
                    value={sortOrder}
                    onChange={event => setSortOrder(event.target.value as typeof sortOrder)}
                  >
                    <option value="desc">Descending</option>
                    <option value="asc">Ascending</option>
                  </select>
                </label>
              </div>
              {listLoading && inspections.length === 0 ? (
                <div className="screen-loading">
                  <span className="spinner" />
                  Loading inspections…
                </div>
              ) : (
                <InspectionTable rows={inspections} selectedId={selected?.id} onSelect={setSelected} error={listError} />
              )}
              {listError && (
                <div className="inline-error list-error" role="alert">
                  <AlertCircle size={15} />
                  <span>{listError}</span>
                  <button className="button outline" onClick={() => setListRevision(value => value + 1)}>
                    Retry
                  </button>
                </div>
              )}
              <div className="pagination-controls">
                <span>
                  {listError
                    ? 'Inspection records unavailable'
                    : listTotal
                      ? `Showing ${pageOffset + 1}–${lastVisible} of ${listTotal}`
                      : 'No inspection records'}
                </span>
                <div>
                  <button
                    className="button outline"
                    disabled={pageOffset === 0 || listLoading}
                    onClick={() => setPageOffset(Math.max(0, pageOffset - INSPECTION_PAGE_SIZE))}
                  >
                    Previous
                  </button>
                  <button
                    className="button outline"
                    disabled={lastVisible >= listTotal || listLoading}
                    onClick={() => setPageOffset(pageOffset + INSPECTION_PAGE_SIZE)}
                  >
                    Next
                  </button>
                </div>
              </div>
              {selected && (
                <InspectionDetail
                  key={selected.id}
                  row={selected}
                  busy={busy}
                  reviews={selectedReviews}
                  processMeasurements={processMeasurements}
                  processAssociations={processAssociations}
                  measurementsLoading={measurementsLoading}
                  measurementsError={measurementsError}
                  onRefreshProcessContext={refreshSelectedProcessContext}
                  onMeasurementAssociationAction={handleMeasurementAssociationAction}
                  onReview={handleReview}
                  onClose={closeSelectedInspection}
                />
              )}
            </section>
          )}
          {view === 'assets' && (
            <AssetsView
              assets={assets}
              assetsAvailable={assetsAvailable}
              canWriteAssets={permissions.length === 0 || permissions.includes('assets:write')}
              canWriteProducts={permissions.length === 0 || permissions.includes('products:write')}
              busy={busy}
              onCreate={handleAsset}
              onDelete={handleDeleteAsset}
              onRefresh={handleRefresh}
              onNotice={setNotice}
              onError={setError}
            />
          )}
          {view === 'intelligence' && (
            <IntelligenceView
              assets={assets}
              inspections={inspections}
              permissions={permissions}
              onNotice={setNotice}
              onError={setError}
            />
          )}
          {view === 'governance' && (
            <GovernanceView permissions={permissions} onNotice={setNotice} onError={setError} />
          )}
          {view === 'workflows' && (
            <WorkflowsView
              canWrite={permissions.includes('workflows:write')}
              onNotice={setNotice}
              onError={setError}
            />
          )}
          {view === 'reports' && (
            <ReportsView
              canReadReports={permissions.includes('reports:read')}
              canReadAudit={permissions.includes('audit:read')}
            />
          )}
          {view === 'admin' && (
            <AdminView
              canManageUsers={permissions.includes('users:manage')}
              canManageTenants={permissions.includes('tenants:manage')}
              onNotice={setNotice}
              onError={setError}
            />
          )}
        </div>
        <footer className="page-footer">
          <span>
            ForgeSight AI <b>•</b> Local development workspace
          </span>
          <span>
            <ShieldCheck size={14} /> Advisory mode · No machine control
          </span>
        </footer>
      </main>
    </div>
  )
}
