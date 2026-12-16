import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  ArrowDownToLine,
  Bell,
  Boxes,
  BrainCircuit,
  ChevronDown,
  Factory,
  FileBarChart2,
  FileImage,
  Gauge,
  GlobeLock,
  KeyRound,
  Lock,
  LogOut,
  Plus,
  Radio,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserPlus,
  Users,
  Wrench,
} from 'lucide-react'
import { api, setUnauthorizedHandler } from './api'
import { completeKeycloakCallback } from './auth/keycloakAuth'
import { InspectionTable } from './components/Common'
import { InspectionDetail } from './components/InspectionDetail'
import { Overview } from './components/Overview'
import { UploadPanel } from './components/UploadPanel'
import { ToastBanner, UserProfileDrawer } from './components/ui'
import { ZoneEmergencyOverlay } from './components/ZoneEmergencyOverlay'
import { useZoneAlerts } from './hooks/useZoneAlerts'
import { AdminView } from './pages/AdminView'
import { AssetsView } from './pages/AssetsView'
import { ComplianceAuditorPage } from './pages/ComplianceAuditorPage'
import { CreateRoleUserPage } from './pages/CreateRoleUserPage'
import { GovernanceView } from './pages/GovernanceView'
import { IntelligenceView } from './pages/IntelligenceView'
import { MaintenanceReliabilityPage } from './pages/MaintenanceReliabilityPage'
import { MlStudioPage } from './pages/MlStudioPage'
import { OperatorHmiPage } from './pages/OperatorHmiPage'
import { OtpConfigView } from './pages/OtpConfigView'
import { PlantAdminPage } from './pages/PlantAdminPage'
import { QualityWorkbenchPage } from './pages/QualityWorkbenchPage'
import { ReportsView } from './pages/ReportsView'
import { SignInHelpView } from './pages/SignInHelpView'
import { SignInPage } from './pages/SignInPage'
import { SuperAdminControlPlanePage } from './pages/SuperAdminControlPlanePage'
import { VerifyOtpPage } from './pages/VerifyOtpPage'
import { WelcomeProfilePage } from './pages/WelcomeProfilePage'
import { WorkflowsView } from './pages/WorkflowsView'
import type {
  Asset,
  CanonicalRole,
  Inspection,
  InspectionSummary,
  ModelStatus,
  OtpChallengeStartResponse,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  ReviewRecord,
  ServiceHealth,
  SessionInfo,
  ZoneWsAlertPayload,
} from './types'
import { hasAnyPermission } from './utils/format'

type View =
  | 'welcome'
  | 'operator-hmi'
  | 'quality-workbench'
  | 'maintenance-reliability'
  | 'plant-admin'
  | 'ml-studio'
  | 'compliance-ledger'
  | 'super-admin'
  | 'create-role-user'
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

const ROLE_ALIASES: Record<string, CanonicalRole> = {
  platform_super_admin: 'platform_super_admin',
  'platform-admin': 'platform_super_admin',
  super_admin: 'platform_super_admin',
  plant_admin: 'plant_admin',
  admin: 'plant_admin',
  quality_engineer: 'quality_engineer',
  reviewer: 'quality_engineer',
  machine_operator: 'machine_operator',
  operator: 'machine_operator',
  maintenance_engineer: 'maintenance_engineer',
  maintainer: 'maintenance_engineer',
  ml_engineer: 'ml_engineer',
  ai_ml_engineer: 'ml_engineer',
  compliance_auditor: 'compliance_auditor',
  auditor: 'compliance_auditor',
}

function normalizePath(pathname: string): string {
  return pathname.replace(/\/+$/, '') || '/'
}

function normalizeRoles(rawRoles: string[]): CanonicalRole[] {
  const out: CanonicalRole[] = []
  for (const r of rawRoles) {
    const mapped = ROLE_ALIASES[r.toLowerCase()]
    if (mapped && !out.includes(mapped)) out.push(mapped)
  }
  return out
}

function isAdminPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return (
    normalized === '/admin' ||
    normalized.startsWith('/admin/') ||
    normalized.startsWith('/super-admin/')
  )
}

function isOtpPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return normalized === '/verify-otp' || normalized === '/admin/verify-otp'
}

function isHelpPath(pathname: string): boolean {
  const normalized = normalizePath(pathname)
  return normalized === '/help/sign-in' || normalized === '/sign-in-help'
}

function isCallbackPath(pathname: string): boolean {
  return normalizePath(pathname) === '/auth/callback'
}

function routeForView(view: View): string {
  switch (view) {
    case 'welcome':
      return '/welcome'
    case 'operator-hmi':
      return '/operator/hmi'
    case 'quality-workbench':
      return '/quality/workbench'
    case 'maintenance-reliability':
      return '/maintenance/reliability'
    case 'plant-admin':
      return '/admin/plant'
    case 'ml-studio':
      return '/ml/studio'
    case 'compliance-ledger':
      return '/audit/ledger'
    case 'super-admin':
      return '/super-admin/control-plane'
    case 'create-role-user':
      return '/super-admin/users'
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
  if (normalized === '/welcome') return 'welcome'
  if (normalized === '/operator/hmi') return 'operator-hmi'
  if (normalized === '/quality/workbench') return 'quality-workbench'
  if (normalized === '/maintenance/reliability') return 'maintenance-reliability'
  if (normalized === '/admin/plant') return 'plant-admin'
  if (normalized === '/ml/studio') return 'ml-studio'
  if (normalized === '/audit/ledger') return 'compliance-ledger'
  if (normalized === '/super-admin/control-plane') return 'super-admin'
  if (normalized === '/super-admin/users') return 'create-role-user'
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
  const canonical = normalizeRoles(roles)
  if (canonical.includes('platform_super_admin')) return 'super-admin'
  if (canonical.includes('plant_admin')) return 'plant-admin'
  if (canonical.includes('quality_engineer')) return 'quality-workbench'
  if (canonical.includes('machine_operator')) return 'operator-hmi'
  if (canonical.includes('maintenance_engineer')) return 'maintenance-reliability'
  if (canonical.includes('ml_engineer')) return 'ml-studio'
  if (canonical.includes('compliance_auditor')) return 'compliance-ledger'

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
  const [sessionData, setSessionData] = useState<SessionInfo | null>(null)
  const [onboardingDismissed, setOnboardingDismissed] = useState(false)
  const [tenantId, setTenantId] = useState('')
  const [plantId, setPlantId] = useState('PLANT-01')
  const [zoneIds, setZoneIds] = useState<string[]>([])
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
  const [localOverlay, setLocalOverlay] = useState<ZoneWsAlertPayload | null>(null)
  const [profileDrawerOpen, setProfileDrawerOpen] = useState(false)
  const outageObserved = useRef(false)
  const processContextRequest = useRef(0)

  const activeZoneId = useMemo(() => {
    if (zoneIds.length > 0) return zoneIds[0]
    const zoneAsset = assets.find(a => a.asset_type === 'zone')
    return zoneAsset?.external_id || 'ZONE-STAMP-01'
  }, [assets, zoneIds])

  const {
    wsConnected,
    activeAlert: wsActiveAlert,
    ttsSpoken,
    dismissLocalAlert,
  } = useZoneAlerts(activeZoneId, authenticated)

  const displayedOverlay = localOverlay || wsActiveAlert

  const refresh = useCallback(
    async (activePermissions: string[] = permissions) => {
      const checkAssets = activePermissions.length === 0 || activePermissions.includes('assets:read')
      const checkInspections = activePermissions.length === 0 || activePermissions.includes('inspections:read')
      const checkModels = activePermissions.length === 0 || activePermissions.includes('models:read')

      const errors: string[] = []
      const [assetResult, inspectionResult, modelResult, summaryResult, healthResult] = await Promise.allSettled([
        checkAssets ? api.assets() : Promise.resolve<Asset[]>([]),
        checkInspections
          ? api.inspections({ limit: 8 })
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
    },
    [permissions],
  )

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
      navigateTo('/login', undefined, true)
    })
    return () => setUnauthorizedHandler(null)
  }, [navigateTo])

  useEffect(() => {
    let active = true
    async function bootstrapAuth() {
      api.health().then(h => active && setHealth(h)).catch(() => active && setHealth(null))
      const oidc = await api.oidcConfig().catch(() => null)

      try {
        if (isCallbackPath(window.location.pathname)) {
          const authCode = new URLSearchParams(window.location.search).get('code')
          if (!authCode) {
            throw new Error('Missing Keycloak authorization code in callback URL')
          }
          const accessToken = await completeKeycloakCallback(
            authCode,
            oidc?.issuer_url ?? undefined,
            oidc?.client_id ?? undefined,
          )
          await api.oidcExchangeSession(accessToken)
        }

        const session = await api.session()
        if (active) {
          const sessionRoles = session.roles ?? []
          const sessionPerms = session.permissions ?? []
          setSessionData(session)
          setActor(session.actor)
          setTenantId(session.tenant_id)
          setPlantId(session.plant_id || 'PLANT-01')
          setZoneIds(session.zone_ids || [])
          setRoles(sessionRoles)
          setPermissions(sessionPerms)
          const landing = defaultDashboardView(sessionRoles, sessionPerms)
          const currentPathView = viewFromPath(window.location.pathname)
          if (session.profile_completed === false) {
            navigateTo('/welcome', 'welcome', true)
          } else if (
            currentPathView === 'admin' ||
            currentPathView === 'otp-config' ||
            currentPathView === 'super-admin' ||
            currentPathView === 'create-role-user'
          ) {
            if (normalizeRoles(sessionRoles).includes('platform_super_admin')) {
              setView(currentPathView)
            } else {
              setView(landing)
            }
          } else if (currentPathView && currentPathView !== 'welcome') {
            setView(currentPathView)
          } else {
            navigateTo(routeForView(landing), landing, true)
          }
          setAuthenticated(true)
        }
      } catch (cause) {
        if (active) {
          setAuthenticated(false)
          setSessionData(null)
          setRoles([])
          setPermissions([])
          if (isCallbackPath(window.location.pathname)) {
            setAuthError(cause instanceof Error ? cause.message : 'Keycloak SSO sign-in failed')
            navigateTo('/login', undefined, true)
          } else if (
            !isHelpPath(window.location.pathname) &&
            !isOtpPath(window.location.pathname) &&
            normalizePath(window.location.pathname) !== '/login'
          ) {
            navigateTo('/login', undefined, true)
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
    if (!authenticated || (view !== 'inspections' && view !== 'quality-workbench')) return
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
    if (!selected || !selected.asset_external_id) return
    const assetExternalId = selected.asset_external_id
    const inspectionId = selected.id
    const requestId = ++processContextRequest.current
    setMeasurementsLoading(true)
    setMeasurementsError('')
    setProcessMeasurements([])
    setProcessAssociations([])
    try {
      const [rows, associations, reviews] = await Promise.all([
        api.measurements(assetExternalId),
        api.measurementAssociations(inspectionId),
        api.reviews(inspectionId).catch(() => []),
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

  async function refreshSessionProfile() {
    const session = await api.session()
    const sessionRoles = session.roles ?? []
    const sessionPerms = session.permissions ?? []
    setSessionData(session)
    setActor(session.actor)
    setTenantId(session.tenant_id)
    setPlantId(session.plant_id || 'PLANT-01')
    setZoneIds(session.zone_ids || [])
    setRoles(sessionRoles)
    setPermissions(sessionPerms)
  }

  async function applySession(forceWelcome = false) {
    const session = await api.session()
    const sessionRoles = session.roles ?? []
    const sessionPerms = session.permissions ?? []
    setSessionData(session)
    setActor(session.actor)
    setTenantId(session.tenant_id)
    setPlantId(session.plant_id || 'PLANT-01')
    setZoneIds(session.zone_ids || [])
    setRoles(sessionRoles)
    setPermissions(sessionPerms)
    setPendingChallenge(null)
    if (forceWelcome || (session.profile_completed === false && !onboardingDismissed)) {
      navigateTo('/welcome', 'welcome', true)
    } else {
      const targetView = defaultDashboardView(sessionRoles, sessionPerms)
      navigateTo(routeForView(targetView), targetView, true)
    }
    setAuthenticated(true)
    setError('')
    setNotice('')
  }

  async function handleRequestPasswordlessOtp(workEmail: string, password: string) {
    setAuthError('')
    return api.requestEmailOtp(workEmail, password)
  }

  async function handleResendPasswordlessOtp(challengeId: string) {
    setAuthError('')
    return api.resendPasswordlessOtp(challengeId)
  }

  async function handleVerifyPasswordlessOtp(challengeId: string, otpCode: string, workEmail: string) {
    setAuthError('')
    const res = await api.verifyPasswordlessOtp(challengeId, otpCode, workEmail)
    setOnboardingDismissed(false)
    await applySession(!res.profile_completed)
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
    setSessionData(null)
    setOnboardingDismissed(false)
    setPendingChallenge(null)
    setSelected(null)
    setLocalOverlay(null)
    setAssets([])
    setInspections([])
    setSummary(null)
    setModel(null)
    setRoles([])
    setPermissions([])
    setError('')
    setNotice('')
    navigateTo('/login', undefined, true)
  }

  async function handleAcknowledgeOverlayAlert(alertId: string) {
    await api.acknowledgeAlert(alertId, true, `Operator ${actor} confirmed physical stop at HMI.`)
    setLocalOverlay(null)
    dismissLocalAlert()
    setNotice('Emergency stop acknowledged and recorded in SHA-256 audit ledger.')
    await refresh()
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

  const canonicalRoles = useMemo(() => normalizeRoles(roles), [roles])
  const actorLabel = actor.replaceAll('_', ' ').replaceAll('-', ' ')
  const actorInitials = actorLabel
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map(part => part[0]?.toUpperCase())
    .join('')
  const lastVisible = Math.min(pageOffset + INSPECTION_PAGE_SIZE, listTotal)

  const isAdminRoute = isAdminPath(routePath)
  const isSuperAdmin = canonicalRoles.includes('platform_super_admin')
  const isPlantAdmin = canonicalRoles.includes('plant_admin')
  const isQualityEng = canonicalRoles.includes('quality_engineer')
  const isOperator = canonicalRoles.includes('machine_operator')
  const isMaintEng = canonicalRoles.includes('maintenance_engineer')
  const isMlEng = canonicalRoles.includes('ml_engineer')
  const isAuditor = canonicalRoles.includes('compliance_auditor')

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
    welcome: 'Welcome & Profile Onboarding',
    'operator-hmi': 'Operator Zone HMI',
    'quality-workbench': 'Quality Workbench',
    'maintenance-reliability': 'Maintenance & Reliability',
    'plant-admin': 'Plant Administration',
    'ml-studio': 'ML Studio',
    'compliance-ledger': 'Compliance & Audit Ledger',
    'super-admin': 'Platform Control Plane',
    'create-role-user': 'Users & Role Provisioning',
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
    welcome: true,
    'operator-hmi': isOperator || isPlantAdmin || isQualityEng || canWriteInspections,
    'quality-workbench': isQualityEng || isPlantAdmin || permissions.includes('reviews:write'),
    'maintenance-reliability': isMaintEng || isPlantAdmin || permissions.includes('simulations:run'),
    'plant-admin': isPlantAdmin || permissions.includes('streams:write'),
    'ml-studio': isMlEng || permissions.includes('models:write'),
    'compliance-ledger': isAuditor || permissions.includes('audit:read'),
    'super-admin': isSuperAdmin,
    'create-role-user': isSuperAdmin,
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
  const hasRoutePermission = !isAdminRoute || isPlantAdmin
    ? routeViewMap[view]
    : isSuperAdmin || (view === 'plant-admin' && isPlantAdmin)

  if (checkingSession) {
    return (
      <div className="screen-loading">
        <span className="spinner" />
        Checking ForgeSight AI session…
      </div>
    )
  }

  if (!authenticated) {
    if (isHelpPath(routePath)) {
      return <SignInHelpView onBackToSignIn={() => navigateTo('/login')} />
    }
    if (isOtpPath(routePath) && pendingChallenge) {
      return (
        <VerifyOtpPage
          challenge={pendingChallenge}
          onVerifyOtp={handleVerifyOtp}
          onResendOtp={handleResendOtp}
          onBackToSignIn={() => {
            setPendingChallenge(null)
            navigateTo('/login')
          }}
          onOpenHelp={() => navigateTo('/help/sign-in')}
        />
      )
    }
    return (
      <SignInPage
        health={health}
        initialError={authError}
        onRequestOtp={handleRequestPasswordlessOtp}
        onVerifyOtp={handleVerifyPasswordlessOtp}
        onResendOtp={handleResendPasswordlessOtp}
      />
    )
  }

  if (view === 'welcome' && sessionData) {
    return (
      <WelcomeProfilePage
        session={sessionData}
        onSkipForNow={() => {
          setOnboardingDismissed(true)
          const landing = defaultDashboardView(roles, permissions)
          navigateTo(routeForView(landing), landing, true)
        }}
        onProfileCompleted={async redirectTo => {
          const updated = await api.session().catch(() => null)
          if (updated) setSessionData(updated)
          setOnboardingDismissed(true)
          const mapped = viewFromPath(redirectTo) || defaultDashboardView(roles, permissions)
          navigateTo(routeForView(mapped), mapped, true)
          setNotice('Workspace profile saved to database.')
        }}
      />
    )
  }

  return (
    <div className="app-shell">
      {displayedOverlay && (
        <ZoneEmergencyOverlay
          alert={displayedOverlay}
          ttsSpoken={ttsSpoken}
          onAcknowledge={handleAcknowledgeOverlayAlert}
          onDismissTest={() => {
            setLocalOverlay(null)
            dismissLocalAlert()
          }}
        />
      )}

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
            <strong>{plantId || 'PLANT-01'}</strong>
            <span>{tenantId ? `Tenant ${tenantId}` : 'Local Workspace'}</span>
          </div>
          <ChevronDown size={15} />
        </div>
        <span className="nav-label">{canonicalRoles[0]?.replaceAll('_', ' ').toUpperCase() || 'WORKSPACE'}</span>
        <nav className="side-nav" aria-label="Main navigation">
          {routeViewMap['super-admin'] && (
            <button
              className={view === 'super-admin' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/super-admin/control-plane', 'super-admin')}
            >
              <GlobeLock size={18} />
              Control Plane
            </button>
          )}
          {routeViewMap['create-role-user'] && (
            <button
              className={view === 'create-role-user' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/super-admin/users', 'create-role-user')}
            >
              <UserPlus size={18} />
              Users &amp; Roles
            </button>
          )}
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
          {routeViewMap['operator-hmi'] && !isSuperAdmin && (
            <button
              className={view === 'operator-hmi' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/operator/hmi', 'operator-hmi')}
            >
              <Radio size={18} />
              Operator HMI
            </button>
          )}
          {routeViewMap['quality-workbench'] && !isSuperAdmin && (
            <button
              className={view === 'quality-workbench' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/quality/workbench', 'quality-workbench')}
            >
              <ShieldCheck size={18} />
              Quality Workbench
            </button>
          )}
          {routeViewMap['maintenance-reliability'] && !isSuperAdmin && (
            <button
              className={view === 'maintenance-reliability' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/maintenance/reliability', 'maintenance-reliability')}
            >
              <Wrench size={18} />
              Maintenance &amp; Sim
            </button>
          )}
          {routeViewMap['plant-admin'] && !isSuperAdmin && (
            <button
              className={view === 'plant-admin' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/admin/plant', 'plant-admin')}
            >
              <Factory size={18} />
              Plant Config
            </button>
          )}
          {routeViewMap['ml-studio'] && !isSuperAdmin && (
            <button
              className={view === 'ml-studio' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/ml/studio', 'ml-studio')}
            >
              <BrainCircuit size={18} />
              ML Studio
            </button>
          )}
          {routeViewMap['compliance-ledger'] && (
            <button
              className={view === 'compliance-ledger' ? 'nav-item active' : 'nav-item'}
              onClick={() => navigateTo('/audit/ledger', 'compliance-ledger')}
            >
              <Lock size={18} />
              Audit Ledger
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
              Reports &amp; Audit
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
            <p>AI findings are advisory. Physical machine stops remain under operator &amp; safety interlock control.</p>
          </div>
        </div>
        <div className="profile-row">
          <button
            type="button"
            className="fs-avatar-button"
            title="View or edit user profile"
            style={{ flex: 1, justifyContent: 'flex-start', border: '1px solid #334155', background: 'rgba(15,23,42,0.45)', color: '#f8fafc' }}
            onClick={() => setProfileDrawerOpen(true)}
          >
            <span className="fs-avatar-circle" aria-hidden="true">{actorInitials || '—'}</span>
            <span style={{ display: 'grid', textAlign: 'left' }}>
              <strong>{actorLabel || 'Authenticated user'}</strong>
              <span style={{ fontSize: 'var(--text-meta)', color: '#cbd5e1' }}>
                {canonicalRoles[0] || 'signed-in'}
              </span>
            </span>
          </button>
          <button className="icon-button" aria-label="Sign out" title="Sign out" onClick={handleLogout}>
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>{plantId || 'ForgeSight AI'}</span>
            <span className="crumb-sep">/</span>
            <strong>{viewTitle[view]}</strong>
          </div>
          <div className="topbar-right">
            <span className={wsConnected ? 'connection-pill' : 'connection-pill disconnected'}>
              <span className="status-dot" />
              {wsConnected ? `Zone PA Live (${activeZoneId})` : `Zone WS Offline`}
            </span>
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
            <button
              type="button"
              className="fs-avatar-button"
              title="View or edit user profile"
              onClick={() => setProfileDrawerOpen(true)}
            >
              <span className="fs-avatar-circle" aria-hidden="true">{actorInitials || '—'}</span>
              <span>{actorLabel || 'Profile'}</span>
            </button>
          </div>
        </header>
        <div className="page-content">
          <ToastBanner tone="error" message={error} onDismiss={() => setError('')} />
          <ToastBanner tone="success" message={notice} onDismiss={() => setNotice('')} />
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
              {view === 'operator-hmi' && (
                <OperatorHmiPage
                  assets={assets}
                  wsConnected={wsConnected}
                  activeZoneId={activeZoneId}
                  onTriggerLocalOverlay={payload => setLocalOverlay(payload)}
                  onRefreshWorkspace={refresh}
                />
              )}
              {view === 'quality-workbench' && (
                <QualityWorkbenchPage
                  inspections={inspections}
                  onSelectInspection={row => setSelected(row)}
                  onRefreshWorkspace={refresh}
                />
              )}
              {view === 'maintenance-reliability' && (
                <MaintenanceReliabilityPage assets={assets} />
              )}
              {view === 'plant-admin' && (
                <PlantAdminPage assets={assets} onRefreshWorkspace={refresh} />
              )}
              {view === 'ml-studio' && (
                <MlStudioPage actor={actor} onNotice={setNotice} onError={setError} />
              )}
              {view === 'compliance-ledger' && (
                <ComplianceAuditorPage onError={setError} />
              )}
              {view === 'super-admin' && (
                <SuperAdminControlPlanePage
                  onOpenUserProvisioning={() => navigateTo('/super-admin/users', 'create-role-user')}
                  onNotice={setNotice}
                  onError={setError}
                />
              )}
              {view === 'create-role-user' && (
                <CreateRoleUserPage onNotice={setNotice} onError={setError} />
              )}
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
                        onClick={() =>
                          document
                            .getElementById('inspection-upload')
                            ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
                        }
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
                        <option value="desc">Newest / Z-A</option>
                        <option value="asc">Oldest / A-Z</option>
                      </select>
                    </label>
                  </div>
                  {listError && (
                    <div className="toast error-toast list-error" role="alert">
                      <AlertCircle size={17} />
                      <span>{listError}</span>
                      <button
                        type="button"
                        className="button outline"
                        onClick={() => setListRevision(value => value + 1)}
                      >
                        Retry
                      </button>
                    </div>
                  )}
                  <InspectionTable
                    rows={inspections}
                    selectedId={selected?.id}
                    onSelect={setSelected}
                    error={listError || undefined}
                  />
                  <div className="pagination-controls">
                    <span>
                      {listTotal
                        ? `Showing ${pageOffset + 1}–${lastVisible} of ${listTotal}`
                        : 'Showing 0 records'}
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
                </section>
              )}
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
                <OtpConfigView onNotice={setNotice} onError={setError} />
              )}
            </>
          )}
        </div>
        <footer className="page-footer">
          <span>
            ForgeSight AI <b>•</b> Local End-to-End Workspace (v2.0)
          </span>
          <span>
            <ShieldCheck size={14} /> Advisory mode · Human-in-the-loop safety boundary (ADR-0002)
          </span>
        </footer>
        <UserProfileDrawer
          open={profileDrawerOpen}
          session={sessionData}
          onClose={() => setProfileDrawerOpen(false)}
          onProfileSaved={refreshSessionProfile}
          onNotice={setNotice}
          onError={setError}
        />
      </main>
    </div>
  )
}
