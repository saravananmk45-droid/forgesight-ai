import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import { GeminiReasoningCard } from '../components/GeminiReasoningCard'
import { ZoneEmergencyOverlay } from '../components/ZoneEmergencyOverlay'
import { ComplianceAuditorPage } from '../pages/ComplianceAuditorPage'
import { RegisterPage } from '../pages/RegisterPage'
import { SignInPage } from '../pages/SignInPage'

describe('ForgeSight AI v2.0 Auth, Multimodal Gemini & Zone Alert UI', () => {
  afterEach(() => cleanup())
  it('renders SignInPage with Keycloak SSO, quick role switcher, and self-registration trigger', async () => {
    const onQuick = vi.fn().mockResolvedValue(undefined)
    const onRegister = vi.fn()
    render(
      <SignInPage
        health={{ status: 'ok', environment: 'development', service: 'forgesight-api' }}
        oidcConfig={{
          auth_mode: 'hybrid',
          oidc_enabled: true,
          issuer_url: 'http://localhost:8080/realms/forgesight-prod',
          client_id: 'forgesight-web',
        }}
        onLocalCredentialLogin={vi.fn().mockResolvedValue(undefined)}
        onStartOtp={vi.fn().mockResolvedValue(undefined)}
        onQuickRoleLogin={onQuick}
        onOpenRegister={onRegister}
      />,
    )

    expect(screen.getByRole('button', { name: /Sign In with Keycloak SSO/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Machine Operator/i }))
    await waitFor(() => expect(onQuick).toHaveBeenCalledWith('machine_operator'))

    fireEvent.click(screen.getByRole('button', { name: /New Personnel\? Create Account/i }))
    expect(onRegister).toHaveBeenCalledTimes(1)
  })

  it('submits self-service account registration with plant and zone scope', async () => {
    const regSpy = vi.spyOn(api, 'registerAccount').mockResolvedValue({
      id: 'u-201',
      tenant_id: 'default',
      username: 'new.qe@forgesight.local',
      email: 'new.qe@forgesight.local',
      display_name: 'New QE',
      status: 'active',
      roles: ['quality_engineer'],
      created_at: '2026-12-15T10:00:00Z',
    })

    render(<RegisterPage onBackToSignIn={vi.fn()} />)

    fireEvent.change(screen.getByLabelText(/Full Name/i), { target: { value: 'New QE' } })
    fireEvent.change(screen.getByLabelText(/Work Email/i), { target: { value: 'new.qe@forgesight.local' } })
    fireEvent.change(screen.getByLabelText(/Employee ID \(Username\)/i), { target: { value: 'EMP-900' } })
    fireEvent.change(screen.getByLabelText(/Password \(min 12 chars\)/i), { target: { value: 'ForgeSight!2026' } })
    fireEvent.change(screen.getByLabelText(/Requested Industry Role/i), { target: { value: 'quality_engineer' } })

    fireEvent.click(screen.getByRole('button', { name: /Register Account/i }))
    await waitFor(() => expect(regSpy).toHaveBeenCalledTimes(1))
    expect(await screen.findByText(/new.qe@forgesight.local/)).toBeInTheDocument()
    regSpy.mockRestore()
  })

  it('renders GeminiReasoningCard with advisory tag and clickable video timestamps', () => {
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

    expect(screen.getByText(/ADVISORY \/ UNCONFIRMED/i)).toBeInTheDocument()
    expect(screen.getByText('CRITICAL_STOP')).toBeInTheDocument()
    expect(screen.getByText(/96.0%/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /4\.2s.*Initial crack opening frame/i }))
    expect(onSeek).toHaveBeenCalledWith(4200)
  })

  it('renders ZoneEmergencyOverlay, replays TTS voice prompt, and acknowledges stop', async () => {
    const speakMock = vi.fn()
    const cancelMock = vi.fn()
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      value: { speak: speakMock, cancel: cancelMock },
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

    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    expect(screen.getByText('STOP MACHINE PRESS-04 IMMEDIATELY')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Replay Voice Alert/i }))
    expect(speakMock).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /Acknowledge & Confirm Machine PRESS-04 Stopped/i }))
    await waitFor(() => expect(onAck).toHaveBeenCalledWith('al-99'))
  })

  it('renders ComplianceAuditorPage in read-only mode with SHA-256 chain integrity', async () => {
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
    const auditSpy = vi.spyOn(api, 'auditEvents').mockResolvedValue([
      {
        id: 'ev-1',
        actor: 'op.weld',
        action: 'alert.acknowledge',
        target_id: 'al-99',
        created_at: '2026-12-15T10:01:00Z',
      },
    ])

    render(<ComplianceAuditorPage onError={vi.fn()} />)

    expect(await screen.findByText('VERIFIED INTACT')).toBeInTheDocument()
    expect(screen.getByText('op.weld')).toBeInTheDocument()
    expect(screen.getByText('1.4s')).toBeInTheDocument()

    chainSpy.mockRestore()
    slaSpy.mockRestore()
    auditSpy.mockRestore()
  })
})
