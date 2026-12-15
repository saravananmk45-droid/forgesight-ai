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
  KeyRound,
  LogOut,
  Plus,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from 'lucide-react'
import { api, setUnauthorizedHandler } from './api'
import { InspectionTable } from './components/Common'
import { InspectionDetail } from './components/InspectionDetail'
import { Login } from './components/Login'
import { Overview } from './components/Overview'
import { UploadPanel } from './components/UploadPanel'
import { AdminView } from './pages/AdminView'
import { AssetsView } from './pages/AssetsView'
import { GovernanceView } from './pages/GovernanceView'
import { IntelligenceView } from './pages/IntelligenceView'
import { OtpConfigView } from './pages/OtpConfigView'
import { ReportsView } from './pages/ReportsView'
import { SignInHelpView } from './pages/SignInHelpView'
import { VerifyOtpPage } from './pages/VerifyOtpPage'
import { WorkflowsView } from './pages/WorkflowsView'
import type {
  Asset,
  Inspection,
  InspectionSummary,
  ModelStatus,
  OtpChallengeStartResponse,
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
  | 'workspace-users'
  | 'admin'
  | 'otp-config'
const INSPECTION_PAGE_SIZE = 25

function normalizePath(pathname: string): string {
  return pathname.replace(/\/+$/, '') || '/'
}

function isAdminPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return normalized === '/admin' || normalized.startsWith('/admin/')
}

function isOtpPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return normalized === '/verify-otp' || normalized === '/admin/verify-otp'
}

function isHelpPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return normalized === '/help/sign-in' || normalized === '/sign-in-help'
}

function routeForView(view: View): string {
  switch (view) {
    case 'admin':
      return '/admin'
    case 'otp-config':
      return '/admin/otp-config'
    case 'overview':
      return '/overview'
    case 'inspections':
      return '/inspections'
    case 'assets':
      return '/workstations'
    case 'intelligence':
      return '/intelligence'
    case 'governance':
      return '/governance'
    case 'workflows':
      return '/workflows'
    case 'reports':
      return '/reports'
    case 'workspace-users':
      return '/workspace-users'
  }
}

function viewFromPath(pathname: string): View | null {
  const normalized = normalizePath(pathname)
  if (normalized === '/admin') return 'admin'
  if (normalized === '/admin/otp-config') return 'otp-config'
  if (normalized === '/overview') return 'overview'
  if (normalized === '/inspections') return 'inspections'
  if (normalized === '/workstations') return 'assets'
  if (normalized === '/intelligence') return 'intelligence'
  if (normalized === '/governance') return 'governance'
  if (normalized === '/workflows') return 'workflows'
  if (normalized === '/reports') return 'reports'
  if (normalized === '/workspace-users') return 'workspace-users'
  return null
}

function defaultDashboardView(roles: string[], permissions: string[]): View {
  if (roles.includes('platform_super_admin')) {
    return 'admin'
  }
  if (roles.includes('auditor')) {
    return 'reports'
  }
  if (roles.includes('ai_ml_engineer')) {
    return 'governance'
  }
  if (roles.includes('operator')) {
    return 'inspections'
  }
  if (permissions.includes('inspections:read') || permissions.includes('assets:read')) {
    return 'overview'
  }
  if (permissions.includes('reports:read') || permissions.includes('audit:read')) {
    return 'reports'
  }
  if (permissions.includes('users:manage')) {
    return 'workspace-users'
  }
  return 'overview'
}

export default function App() {
  const [authenticated, setAuthenticated] = useState(false)
  const [checkingSession, setCheckingSession] = useState(true)
  const [routePath, setRoutePath] = useState<string>(() => window.location.pathname)
  const [pendingChallenge, setPendingChallenge] = useState<OtpChallengeStartResponse | null>(null)
  const [authError, setAuthError] = useState('')
  const [view, setView] = useState<View>(() => viewFromPath(window.location.pathname) ?? 'overview')
  const [assets, setAssets] = useState<Asset[]>([])
  const [assetsAvailable, setAssetsAvailable] = useState<boolean | null>(null)
  const [inspections, setInspections] = useState<Inspection[]>([])
  const [model, setModel] = useState<ModelStatus | null>(null)
  const [summary, setSummary] = useState<InspectionSummary | null>(null)
  const [health, setHealth] = useState<ServiceHealth | null>(null)
  const [actor, setActor] = useState('')
  const [tenantId, setTenantId] = useState('')
  const [roles, setRoles] = useState<string[]>([])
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

  const refresh = useCallback(async (activePermissions: string[] = permissions) => {
    const checkAssets = activePermissions.length === 0 || activePermissions.includes('assets:read')
    const checkInspections = activePermissions.length === 0 || activePermissions.includes('inspections:read')
    const checkModels = activePermissions.length === 0 || activePermissions.includes('models:read')

    const errors: string[] = []
    const [assetResult, inspectionResult, modelResult, summaryResult, healthResult] = await Promise.allSettled([
      checkAssets ? api.assets() : Promise.resolve<Asset[]>([]),
      checkInspections
        ? api.inspections({ limit: 5 })
        : Promise.resolve<{ rows: Inspection[]; total: number }>({ rows: [], total: 0 }),
      checkModels ? api.model() : Promise.resolve<ModelStatus | null>(null),
      checkInspections ? api.inspectionSummary() : Promise.resolve<InspectionSummary | null>(null),
      api.health(),
    ] as const)

    if (!checkAssets) {
      setAssets([])
      setAssetsAvailable(null)
    } else if (assetResult.status === 'fulfilled') {
      setAssets(assetResult.value)
      setAssetsAvailable(true)
    } else {
      setAssets([])
      setAssetsAvailable(false)
      errors.push('workstations')
    }

    if (!checkInspections) {
      setInspections([])
      setListTotal(0)
      setListError('')
      setSelected(null)
    } else if (inspectionResult.status === 'fulfilled') {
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

    if (!checkModels) setModel(null)
    else if (modelResult.status === 'fulfilled') setModel(modelResult.value)
    else {
      setModel(null)
      errors.push('model status')
    }

    if (!checkInspections) setSummary(null)
    else if (summaryResult.status === 'fulfilled') setSummary(summaryResult.value)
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
  }, [permissions])

  const closeSelectedInspection = useCallback(() => setSelected(null), [])

  const navigateTo = useCallback((nextPath: string, nextView?: View, replace = false) => {
    if (window.location.pathname !== nextPath) {
      if (replace) {
        window.history.replaceState({}, '', nextPath)
      } else {
        window.history.pushState({}, '', nextPath)
      }
      setRoutePath(nextPath)
    }
    if (nextView) {
      setView(nextView)
    }
    setSelected(null)
  }, [])

  useEffect(() => {
    const onPopState = () => {
      const next = window.location.pathname
      setRoutePath(next)
      const mapped = viewFromPath(next)
      if (mapped) setView(mapped)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setAuthenticated(false)
      setPendingChallenge(null)
      setSelected(null)
      setAssets([])
      setInspections([])
      setSummary(null)
      setModel(null)
      setRoles([])
      setPermissions([])
      setAuthError('Your session expired or was revoked. Please sign in again.')
      navigateTo('/admin', undefined, true)
    })
    return () => setUnauthorizedHandler(null)
  }, [navigateTo])

  useEffect(() => {
    let active = true
    async function bootstrapAuth() {
      try {
        const session = await api.session()
        if (active) {
          const sessionRoles = session.roles ?? []
          const sessionPerms = session.permissions ?? []
          setActor(session.actor)
          setTenantId(session.tenant_id)
          setRoles(sessionRoles)
          setPermissions(sessionPerms)
          const landing = defaultDashboardView(sessionRoles, sessionPerms)
          const currentPathView = viewFromPath(window.location.pathname)
          if (currentPathView === 'admin' || currentPathView === 'otp-config') {
            if (sessionRoles.includes('platform_super_admin')) {
              setView(currentPathView)
            } else {
              // Preserve the /admin path when manually visited so Access Denied renders cleanly
              setView(landing)
            }
          } else if (currentPathView) {
            setView(currentPathView)
          } else {
            navigateTo(routeForView(landing), landing, true)
          }
          setAuthenticated(true)
        }
      } catch {
        if (active) {
          setAuthenticated(false)
          setRoles([])
          setPermissions([])
          if (!isHelpPath(window.location.pathname) && !isAdminPath(window.location.pathname)) {
            navigateTo('/admin', undefined, true)
          }
        }
      } finally {
        if (active) setCheckingSession(false)
      }
    }
    void bootstrapAuth()
    return () => {
      active = false
    }
  }, [navigateTo])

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
    const sessionRoles = session.roles ?? []
    const sessionPerms = session.permissions ?? []
    setActor(session.actor)
    setTenantId(session.tenant_id)
    setRoles(sessionRoles)
    setPermissions(sessionPerms)
    setPendingChallenge(null)
    const targetView = defaultDashboardView(sessionRoles, sessionPerms)
    navigateTo(routeForView(targetView), targetView, true)
    setAuthenticated(true)
    setError('')
    setNotice('')
  }

  async function handleStartOtp(email: string, password: string) {
    setAuthError('')
    const challenge = await api.startEmailOtpLogin(email, password, 'unified')
    setPendingChallenge(challenge)
    navigateTo('/verify-otp')
  }

  async function handleResendOtp(challengeId: string) {
    setAuthError('')
    const updated = await api.resendEmailOtp(challengeId, 'unified')
    setPendingChallenge(updated)
    return updated
  }

  async function handleVerifyOtp(challengeId: string, otpCode: string) {
    setAuthError('')
    await api.verifyEmailOtp(challengeId, otpCode, 'unified')
    await applySession()
  }

  async function handleLogout() {
    await api.logout().catch(() => undefined)
    setAuthenticated(false)
    setPendingChallenge(null)
    setSelected(null)
    setAssets([])
    setInspections([])
    setSummary(null)
    setModel(null)
    setRoles([])
    setPermissions([])
    setError('')
    setNotice('')
    navigateTo('/admin', undefined, true)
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

  const isAdminRoute = isAdminPath(routePath)
  const isSuperAdmin = roles.includes('platform_super_admin')
  const canOverview = permissions.length === 0 || hasAnyPermission(permissions, ['inspections:read', 'assets:read'])
  const canInspections = permissions.length === 0 || hasAnyPermission(permissions, ['inspections:read', 'inspections:write'])
  const canWriteInspections = permissions.length === 0 || permissions.includes('inspections:write')
  const canAssets = permissions.length === 0 || hasAnyPermission(permissions, ['assets:read', 'assets:write'])
  const canIntelligence = hasAnyPermission(permissions, ['intelligence:read', 'simulations:run'])
  const canGovernance = hasAnyPermission(permissions, ['datasets:read', 'models:read', 'approvals:decide'])
  const canWorkflows = hasAnyPermission(permissions, ['workflows:read', 'workflows:write'])
  const canReports = hasAnyPermission(permissions, ['reports:read', 'audit:read'])
  const canWorkspaceUsers = !isSuperAdmin && permissions.includes('users:manage')

  const viewTitle: Record<View, string> = {
    overview: 'Overview',
    inspections: 'Inspections',
    assets: 'Workstations',
    intelligence: 'Platform Intelligence',
    governance: 'AI Governance',
    workflows: 'Workflows',
    reports: 'Reports & Audit',
    'workspace-users': 'Workspace Users',
    admin: 'Global Platform',
    'otp-config': 'OTP Configuration',
  }

  const routeViewMap: Record<View, boolean> = {
    overview: canOverview,
    inspections: canInspections,
    assets: canAssets,
    intelligence: canIntelligence,
    governance: canGovernance,
    workflows: canWorkflows,
    reports: canReports,
    'workspace-users': canWorkspaceUsers,
    admin: isSuperAdmin,
    'otp-config': isSuperAdmin,
  }
  const hasRoutePermission = !isAdminRoute ? routeViewMap[view] : isSuperAdmin

  if (checkingSession) {
    return (
      <div className="screen-loading">
        <span className="spinner" />
        Checking secure session…
      </div>
    )
  }
  if (!authenticated) {
    if (isHelpPath(routePath)) {
      return <SignInHelpView onBackToSignIn={() => navigateTo('/admin')} />
    }
    if (isOtpPath(routePath) && pendingChallenge) {
      return (
        <VerifyOtpPage
          challenge={pendingChallenge}
          onVerifyOtp={handleVerifyOtp}
          onResendOtp={handleResendOtp}
          onBackToSignIn={() => {
            setPendingChallenge(null)
            navigateTo('/admin')
          }}
          onOpenHelp={() => navigateTo('/help/sign-in')}
        />
      )
    }
    return (
      <Login
        onStartOtp={handleStartOtp}
        onOpenHelp={() => navigateTo('/help/sign-in')}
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
        <span className="nav-label">{isSuperAdmin ? 'PLATFORM ADMIN' : 'WORKSPACE'}</span>
        <nav className="side-nav" aria-label="Main navigation">
          {isSuperAdmin && (
            <button
              className={view === 'admin' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/admin', 'admin')}
            >
              <Users size={18} />
              Global Platform
            </button>
          )}
          {isSuperAdmin && (
            <button
              className={view === 'otp-config' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/admin/otp-config', 'otp-config')}
            >
              <KeyRound size={18} />
              OTP Configuration
            </button>
          )}
          {!isSuperAdmin && canOverview && (
            <button
              className={view === 'overview' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/overview', 'overview')}
            >
              <Gauge size={18} />
              Overview
            </button>
          )}
          {!isSuperAdmin && canInspections && (
            <button
              className={view === 'inspections' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/inspections', 'inspections')}
            >
              <FileImage size={18} />
              Inspections
              <span className="nav-count">{summary?.total ?? '—'}</span>
            </button>
          )}
          {!isSuperAdmin && canAssets && (
            <button
              className={view === 'assets' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/workstations', 'assets')}
            >
              <Boxes size={18} />
              Workstations
              <span className="nav-count">{assets.length}</span>
            </button>
          )}
          {canIntelligence && (
            <button
              className={view === 'intelligence' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/intelligence', 'intelligence')}
            >
              <Sparkles size={18} />
              Intelligence
            </button>
          )}
          {canGovernance && (
            <button
              className={view === 'governance' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/governance', 'governance')}
            >
              <ShieldCheck size={18} />
              AI Governance
            </button>
          )}
          {canWorkflows && (
            <button
              className={view === 'workflows' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/workflows', 'workflows')}
            >
              <Bell size={18} />
              Workflows
            </button>
          )}
          {!isSuperAdmin && canReports && (
            <button
              className={view === 'reports' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/reports', 'reports')}
            >
              <FileBarChart2 size={18} />
              Reports & Audit
            </button>
          )}
          {canWorkspaceUsers && (
            <button
              className={view === 'workspace-users' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/workspace-users', 'workspace-users')}
            >
              <Users size={18} />
              Workspace Users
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
          {!hasRoutePermission ? (
            <section className="surface" style={{ maxWidth: 600 }}>
              <div className="form-icon">
                <ShieldAlert size={20} />
              </div>
              <h2>{isAdminRoute ? 'Super Admin Access Required' : 'Access Denied'}</h2>
              <p className="muted" style={{ marginBottom: 16 }}>
                {isAdminRoute
                  ? 'The /admin portal is restricted to users with the Super Admin role assigned in Keycloak. Your current session does not hold Super Admin privileges.'
                  : 'Your assigned Keycloak role does not grant access to this route.'}
              </p>
              <button
                type="button"
                className="button primary"
                onClick={() => {
                  const landing = defaultDashboardView(roles, permissions)
                  navigateTo(routeForView(landing), landing)
                }}
              >
                Return to authorized dashboard
              </button>
            </section>
          ) : (
            <>
              {view === 'overview' && (
            <Overview
              inspections={inspections}
              assets={assets}
              assetsAvailable={assetsAvailable}
              model={model}
              summary={summary}
              health={health}
              onNew={() => navigateTo('/inspections', 'inspections')}
              onSelect={row => {
                setSelected(row)
                navigateTo('/inspections', 'inspections')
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
                {canWriteInspections && (
                  <button
                    className="button primary"
                    onClick={() => document.getElementById('inspection-upload')?.scrollIntoView({ behavior: 'smooth', block: 'center' })}
                  >
                    <Plus size={17} />
                    New inspection
                  </button>
                )}
              </div>
              {canWriteInspections && <UploadPanel assets={assets} busy={busy} onSubmit={handleInspection} />}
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
          {(view === 'admin' || view === 'workspace-users') && (
            <AdminView
              isSuperAdmin={isSuperAdmin}
              canManageUsers={permissions.includes('users:manage')}
              canManageTenants={permissions.includes('tenants:manage')}
              onNotice={setNotice}
              onError={setError}
            />
          )}
          {view === 'otp-config' && isSuperAdmin && (
            <OtpConfigView
              onNotice={setNotice}
              onError={setError}
            />
          )}
            </>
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
