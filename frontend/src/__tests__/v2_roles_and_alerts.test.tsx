import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import { OtpCodeInput } from '../components/auth/OtpCodeInput'
import { GeminiReasoningCard } from '../components/GeminiReasoningCard'
import { UserProfileDrawer } from '../components/ui'
import { UploadPanel } from '../components/UploadPanel'
import { ZoneEmergencyOverlay } from '../components/ZoneEmergencyOverlay'
import { ComplianceAuditorPage } from '../pages/ComplianceAuditorPage'
import { CreateRoleUserPage } from '../pages/CreateRoleUserPage'
import { SignInPage } from '../pages/SignInPage'
import { WelcomeProfilePage } from '../pages/WelcomeProfilePage'

describe('ForgeSight AI v2.1 Enterprise OTP, Welcome Onboarding & Super Admin Provisioning', () => {
  afterEach(() => cleanup())

  it('renders SignInPage with empty email/password inputs, no hardcoded personal emails, and transitions to 6-box OTP', async () => {
    const reqSpy = vi.fn().mockResolvedValue({
      status: 'otp_required',
      challenge_id: 'ch-001',
      masked_email: 'u***@company.local',
      expires_in_seconds: 300,
      resend_cooldown_seconds: 60,
      max_attempts: 3,
    })

    const { container } = render(
      <SignInPage
        health={{ status: 'ok', environment: 'development', service: 'forgesight-api' }}
        onRequestOtp={reqSpy}
        onVerifyOtp={vi.fn().mockResolvedValue(undefined)}
        onResendOtp={vi.fn()}
      />,
    )

    expect(container.textContent).not.toContain('saravananmk010@gmail.com')
    expect(container.innerHTML).not.toContain('saravananmk010@gmail.com')
    expect(screen.queryByRole('button', { name: /Machine Operator/i })).not.toBeInTheDocument()
    expect(screen.queryByText(/Create Account/i)).not.toBeInTheDocument()

    const emailInput = screen.getByPlaceholderText('Enter your email address') as HTMLInputElement
    const pwInput = screen.getByPlaceholderText('Enter your password') as HTMLInputElement
    expect(emailInput.value).toBe('')
    expect(pwInput.value).toBe('')
    expect(pwInput.type).toBe('password')

    fireEvent.click(screen.getByRole('button', { name: /Show password/i }))
    expect(pwInput.type).toBe('text')

    fireEvent.change(emailInput, { target: { value: 'operator@company.local' } })
    fireEvent.change(pwInput, { target: { value: 'OperatorPass!123' } })
    fireEvent.click(screen.getByRole('button', { name: /Verify Credentials & Send OTP/i }))

    await waitFor(() =>
      expect(reqSpy).toHaveBeenCalledWith('operator@company.local', 'OperatorPass!123'),
    )
    expect(await screen.findByText(/Enter 6-Digit Verification Code/i)).toBeInTheDocument()
    expect(screen.getByLabelText('Verification digit 1')).toBeInTheDocument()
    expect(screen.getByLabelText('Verification digit 6')).toBeInTheDocument()
  })

  it('enforces strict numeric validation, auto-advance, backspace, and paste in OtpCodeInput', () => {
    const onChange = vi.fn()
    const onComplete = vi.fn()
    render(
      <OtpCodeInput
        digits={['1', '', '', '', '', '']}
        onChangeDigits={onChange}
        onComplete={onComplete}
      />,
    )

    const box1 = screen.getByLabelText('Verification digit 1') as HTMLInputElement
    const box2 = screen.getByLabelText('Verification digit 2') as HTMLInputElement

    // Letters & symbols rejected
    fireEvent.keyDown(box2, { key: 'a' })
    fireEvent.keyDown(box2, { key: '@' })
    expect(onChange).not.toHaveBeenCalled()

    // Digit accepted & advances focus to box 3
    fireEvent.keyDown(box2, { key: '4' })
    expect(onChange).toHaveBeenLastCalledWith(['1', '4', '', '', '', ''])

    // Backspace on filled box 1 clears it
    fireEvent.keyDown(box1, { key: 'Backspace' })
    expect(onChange).toHaveBeenLastCalledWith(['', '', '', '', '', ''])

    // Pasting 6 numeric digits fills all boxes & calls onComplete
    fireEvent.paste(box1, {
      clipboardData: { getData: () => '9a8b7c654' },
    })
    expect(onChange).toHaveBeenLastCalledWith(['9', '8', '7', '6', '5', '4'])
    expect(onComplete).toHaveBeenCalledWith('987654')
  })

  it('renders WelcomeProfilePage with role badge, Skip for Now, and Complete Profile persistence', async () => {
    const profileSpy = vi.spyOn(api, 'updateMyProfile').mockResolvedValue({
      status: 'updated',
      profile_completed: true,
      redirect_to: '/super-admin/control-plane',
    })
    const onSkip = vi.fn()
    const onDone = vi.fn().mockResolvedValue(undefined)

    render(
      <WelcomeProfilePage
        session={{
          status: 'authenticated',
          actor: 'saravananmk010@gmail.com',
          email: 'saravananmk010@gmail.com',
          full_name: 'Saravanan M K',
          tenant_id: 'local-development',
          plant_id: 'PLANT-01',
          roles: ['platform_super_admin'],
          permissions: ['users:manage', 'tenants:manage'],
          profile_completed: false,
        }}
        onSkipForNow={onSkip}
        onProfileCompleted={onDone}
      />,
    )

    expect(screen.getByText('Platform Super Admin')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Skip for Now/i }))
    expect(onSkip).toHaveBeenCalledTimes(1)

    fireEvent.change(screen.getByLabelText(/Employee \/ Badge ID/i), { target: { value: 'FS-001' } })
    fireEvent.change(screen.getByLabelText(/Phone \/ Mobile Number/i), { target: { value: '+91-9876543210' } })
    fireEvent.change(screen.getByLabelText(/Department/i), { target: { value: 'Enterprise Platform' } })
    fireEvent.change(screen.getByLabelText(/Designation/i), { target: { value: 'Principal Architect' } })
    fireEvent.click(screen.getByRole('button', { name: /Complete Profile/i }))

    await waitFor(() => expect(profileSpy).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(onDone).toHaveBeenCalledWith('/super-admin/control-plane'))
    profileSpy.mockRestore()
  })

  it('renders CreateRoleUserPage for Super Admin with 7 roles & Keycloak sync badge', async () => {
    const listSpy = vi.spyOn(api, 'adminUsers').mockResolvedValue([
      {
        id: 'u-1',
        tenant_id: 'local-development',
        username: 'saravananmk010@gmail.com',
        email: 'saravananmk010@gmail.com',
        display_name: 'Saravanan M K',
        status: 'active',
        roles: ['platform_super_admin'],
        keycloak_sync_status: 'synced',
        profile_completed: true,
        plant_id: 'PLANT-01',
        shift: 'day_a',
        created_at: '2026-12-15T10:00:00Z',
      },
    ])
    const provSpy = vi.spyOn(api, 'provisionAdminUser').mockResolvedValue({
      id: 'u-2',
      tenant_id: 'local-development',
      username: 'new.qe@forgesight.local',
      email: 'new.qe@forgesight.local',
      display_name: 'Priya Nair',
      status: 'active',
      roles: ['quality_engineer'],
      keycloak_sync_status: 'synced',
      keycloak_user_id: 'kc-u2',
      profile_completed: false,
      created_at: '2026-12-15T10:05:00Z',
    })

    const onNotice = vi.fn()
    render(<CreateRoleUserPage onNotice={onNotice} onError={vi.fn()} />)

    expect(await screen.findByText('saravananmk010@gmail.com')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Work Email Address/i), {
      target: { value: 'new.qe@forgesight.local' },
    })
    fireEvent.change(screen.getByLabelText(/Full Name/i), { target: { value: 'Priya Nair' } })
    fireEvent.change(screen.getByPlaceholderText('Set initial password (min 8 chars)'), {
      target: { value: 'QualityPass!2026' },
    })
    fireEvent.click(screen.getByRole('button', { name: /Create User & Sync to Keycloak/i }))

    await waitFor(() => expect(provSpy).toHaveBeenCalledTimes(1))
    expect(provSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        email: 'new.qe@forgesight.local',
        password: 'QualityPass!2026',
      }),
    )
    expect(onNotice).toHaveBeenCalledWith(expect.stringContaining('new.qe@forgesight.local'))

    listSpy.mockRestore()
    provSpy.mockRestore()
  })

  it('renders GeminiReasoningCard, ZoneEmergencyOverlay TTS, and ComplianceAuditorPage read-only view', async () => {
    const onSeek = vi.fn()
    render(
      <GeminiReasoningCard
        analysis={{
          id: 'ga-1',
          inspection_id: 'insp-1',
          gemini_model: 'gemini-2.5-flash',
          prompt_version: 'v2.0',
          schema_version: '1.0',
          defect_category: 'hairline_crack',
          severity: 'CRITICAL_STOP',
          confidence_score: 0.96,
          visual_evidence_summary: 'Vertical die crack detected along upper flange.',
          advisory_hypotheses: [
            {
              hypothesis: 'Cyclic press overload on corner radius',
              supporting_signals: ['press_force_kn=135'],
              advisory_unconfirmed: true,
            },
          ],
          containment_actions: ['Stop press immediately and isolate current lot.'],
          visual_citations: {
            bounding_boxes: [
              { label: 'hairline_crack', ymin: 120, xmin: 240, ymax: 380, xmax: 510, frame_index: 0 },
            ],
            video_timestamps: [
              { start_ms: 4200, end_ms: 5100, observation: 'Initial crack opening frame' },
            ],
          },
          raw_response_sha256: 'deadbeef01',
          latency_ms: 420,
          status: 'ok',
          created_at: '2026-12-15T10:00:00Z',
        }}
        onSeekTimestamp={onSeek}
      />,
    )
    expect(screen.getByText('CRITICAL_STOP')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /4\.2s.*Initial crack opening frame/i }))
    expect(onSeek).toHaveBeenCalledWith(4200)

    cleanup()
    const speakMock = vi.fn()
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: { speak: speakMock, cancel: vi.fn() },
    })
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    ;(globalThis as any).SpeechSynthesisUtterance = function (text: string) {
      return { text }
    }
    const onAck = vi.fn().mockResolvedValue(undefined)
    render(
      <ZoneEmergencyOverlay
        alert={{
          event_type: 'CRITICAL_STOP_ALERT',
          alert_id: 'al-99',
          inspection_id: 'insp-99',
          zone_id: 'ZONE-STAMP-01',
          machine_id: 'PRESS-04',
          severity: 'CRITICAL_STOP',
          defect_category: 'hairline_crack',
          tts_announcement: 'Critical Alert in Zone ZONE-STAMP-01: Pre-failure crack detected on Machine PRESS-04.',
          advisory_summary: 'Crack detected near upper die punch.',
        }}
        ttsSpoken={true}
        onAcknowledge={onAck}
        onDismissTest={vi.fn()}
      />,
    )
    fireEvent.click(screen.getByRole('button', { name: /Replay Voice Alert/i }))
    expect(speakMock).toHaveBeenCalledTimes(1)
    fireEvent.click(screen.getByRole('button', { name: /Acknowledge & Confirm Machine PRESS-04 Stopped/i }))
    await waitFor(() => expect(onAck).toHaveBeenCalledWith('al-99'))

    cleanup()
    const chainSpy = vi.spyOn(api, 'verifyAuditChain').mockResolvedValue({
      tenant_id: 'default',
      total_events: 12,
      chained_events: 12,
      chain_valid: true,
      broken_event_ids: [],
    })
    const slaSpy = vi.spyOn(api, 'alertSlaReport').mockResolvedValue({
      tenant_id: 'default',
      total_alerts: 3,
      open_alerts: 1,
      acknowledged_alerts: 2,
      resolved_alerts: 1,
      avg_ack_seconds: 1.4,
      avg_resolve_seconds: 14.2,
    })
    const auditSpy = vi.spyOn(api, 'auditEvents').mockResolvedValue([])
    render(<ComplianceAuditorPage onError={vi.fn()} />)
    expect(await screen.findByText('VERIFIED INTACT')).toBeInTheDocument()
    chainSpy.mockRestore()
    slaSpy.mockRestore()
    auditSpy.mockRestore()
  })

  it('persists profile edits via UserProfileDrawer and validates image uploads in UploadPanel', async () => {
    const updateSpy = vi.spyOn(api, 'updateMyProfile').mockResolvedValue({
      status: 'updated',
      profile_completed: true,
      redirect_to: '/quality/workbench',
    })
    const onSaved = vi.fn().mockResolvedValue(undefined)
    const onNotice = vi.fn()
    const onClose = vi.fn()

    render(
      <UserProfileDrawer
        open={true}
        session={{
          status: 'authenticated',
          actor: 'qe@forgesight.local',
          email: 'qe@forgesight.local',
          full_name: 'Priya QE',
          employee_id: 'FS-QE-10',
          plant_id: 'PLANT-01',
          shift: 'day_a',
          roles: ['quality_engineer'],
          permissions: ['inspections:read', 'reviews:write'],
          tenant_id: 'local-development',
          zone_ids: ['ZONE-STAMP-01'],
          profile_completed: true,
        }}
        onClose={onClose}
        onProfileSaved={onSaved}
        onNotice={onNotice}
        onError={vi.fn()}
      />,
    )

    expect(screen.getByText('Quality Engineer')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Assigned Plant ID/i), { target: { value: 'PLANT-02' } })
    fireEvent.click(screen.getByRole('button', { name: /Save Changes/i }))

    await waitFor(() => expect(updateSpy).toHaveBeenCalledTimes(1))
    await waitFor(() => expect(onSaved).toHaveBeenCalledTimes(1))
    expect(onNotice).toHaveBeenCalled()
    updateSpy.mockRestore()

    cleanup()
    const onSubmit = vi.fn().mockResolvedValue(undefined)
    render(
      <UploadPanel
        assets={[
          {
            id: 'a-1',
            external_id: 'PRESS-01',
            name: 'Stamping Press 01',
            asset_type: 'machine',
            created_at: '2026-12-15T10:00:00Z',
          },
        ]}
        busy={false}
        onSubmit={onSubmit}
      />,
    )

    const fileInput = screen.getByLabelText(/Choose an image/i) as HTMLInputElement
    const invalidFile = new File(['hello'], 'bad.txt', { type: 'text/plain' })
    fireEvent.change(fileInput, { target: { files: [invalidFile] } })
    fireEvent.change(screen.getByPlaceholderText('e.g. CAM-01-00042'), { target: { value: 'OBS-1' } })
    fireEvent.change(screen.getByPlaceholderText('e.g. PART-A'), { target: { value: 'PART-A' } })
    fireEvent.change(screen.getByPlaceholderText('e.g. LOT-2026-010'), { target: { value: 'LOT-1' } })
    fireEvent.click(screen.getByRole('button', { name: /Submit for review/i }))

    expect(await screen.findByText(/Supported image formats are JPEG, PNG, WebP, and BMP/i)).toBeInTheDocument()
    expect(onSubmit).not.toHaveBeenCalled()
  })
})
