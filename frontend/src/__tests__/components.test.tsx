import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { InspectionDetail } from '../components/InspectionDetail'
import { Login } from '../components/Login'
import { Overview } from '../components/Overview'
import { SignInHelpView } from '../pages/SignInHelpView'
import { VerifyOtpPage } from '../pages/VerifyOtpPage'
import type { Inspection } from '../types'
import { hasAnyPermission, statusLabel } from '../utils/format'

describe('ForgeSight UI components', () => {
  afterEach(() => {
    cleanup()
  })

  it('renders Email Address + Password + Sign In and How to Sign In link without SSO button or Workspace API key', async () => {
    const onStartOtp = vi.fn().mockResolvedValue(undefined)
    const onOpenHelp = vi.fn()
    render(<Login onStartOtp={onStartOtp} onOpenHelp={onOpenHelp} />)

    expect(screen.queryByRole('button', { name: /Sign in with Keycloak/i })).not.toBeInTheDocument()
    expect(screen.queryByLabelText(/Workspace API key/i)).not.toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Email Address'), { target: { value: 'qe.carol@plant.local' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'SecretPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))

    await waitFor(() =>
      expect(onStartOtp).toHaveBeenCalledWith('qe.carol@plant.local', 'SecretPass123!'),
    )

    fireEvent.click(screen.getByRole('button', { name: 'How to Sign In?' }))
    expect(onOpenHelp).toHaveBeenCalledTimes(1)
  })

  it('renders dedicated VerifyOtpPage with expiry timer, Resend OTP, and Verify OTP submission', async () => {
    const onVerifyOtp = vi.fn().mockResolvedValue(undefined)
    const onResendOtp = vi.fn().mockResolvedValue({
      status: 'otp_required' as const,
      challenge_id: 'ch-999',
      masked_email: 'q***l@plant.local',
      expires_in_seconds: 300,
      resend_cooldown_seconds: 60,
      max_attempts: 3,
    })
    render(
      <VerifyOtpPage
        challenge={{
          status: 'otp_required',
          challenge_id: 'ch-123',
          masked_email: 'q***l@plant.local',
          expires_in_seconds: 300,
          resend_cooldown_seconds: 0,
          max_attempts: 3,
        }}
        onVerifyOtp={onVerifyOtp}
        onResendOtp={onResendOtp}
        onBackToSignIn={vi.fn()}
        onOpenHelp={vi.fn()}
      />,
    )

    expect(screen.getByText('5:00')).toBeInTheDocument()
    expect(screen.getAllByText(/q\*\*\*l@plant\.local/).length).toBeGreaterThanOrEqual(1)

    fireEvent.change(screen.getByLabelText('6-digit Email OTP'), { target: { value: '482910' } })
    fireEvent.click(screen.getByRole('button', { name: /Verify OTP/i }))
    await waitFor(() => expect(onVerifyOtp).toHaveBeenCalledWith('ch-123', '482910'))

    fireEvent.click(screen.getByRole('button', { name: /Resend OTP/i }))
    await waitFor(() => expect(onResendOtp).toHaveBeenCalledWith('ch-123'))
  })

  it('renders public SignInHelpView explaining /admin, Email OTP, and role dashboards without secrets', () => {
    const onBack = vi.fn()
    render(<SignInHelpView onBackToSignIn={onBack} />)
    expect(screen.getByRole('heading', { name: 'How to Sign In to ForgeSight AI' })).toBeInTheDocument()
    expect(screen.getByText(/Credential Entry at \/admin/i)).toBeInTheDocument()
    expect(screen.getByText('2. Email OTP Verification')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Back to Sign In/i }))
    expect(onBack).toHaveBeenCalledTimes(1)
  })

  it('renders honest overview states with zero fake counts when unavailable', () => {
    render(
      <Overview
        inspections={[]}
        assets={[]}
        assetsAvailable={false}
        model={null}
        summary={null}
        health={null}
        onNew={vi.fn()}
        onSelect={vi.fn()}
      />,
    )
    expect(screen.getByText('Quality overview')).toBeInTheDocument()
    expect(screen.getByText('No inspection evidence yet')).toBeInTheDocument()
    expect(screen.getByText('Registry unavailable')).toBeInTheDocument()
    expect(screen.getAllByText('Unavailable').length).toBeGreaterThanOrEqual(2)
  })

  it('renders InspectionDetail with escalation disposition and Flag defect as final action', async () => {
    const onReview = vi.fn().mockResolvedValue(undefined)
    const inspection: Inspection = {
      id: 'insp-1',
      source_id: 'CAM-100',
      asset_id: 'asset-1',
      asset_external_id: 'STN-01',
      product_code: 'PN-1',
      batch_id: 'B-1',
      image_sha256: '0'.repeat(64),
      image_width: 64,
      image_height: 64,
      status: 'not_evaluated',
      created_at: '2026-12-11T10:00:00Z',
      prediction: {
        status: 'not_evaluated',
        model_version: null,
        score: null,
        threshold: null,
        evidence: [],
        limitation: 'No compatible model is active; this observation was not evaluated.',
        latency_ms: null,
      },
    }

    render(
      <InspectionDetail
        row={inspection}
        busy={false}
        reviews={[
          {
            id: 'rev-1',
            inspection_id: 'insp-1',
            disposition: 'escalation_requested',
            reason: 'Initial line lead escalation',
            reviewer: 'op.alice',
            created_at: '2026-12-11T10:05:00Z',
          },
        ]}
        processMeasurements={[]}
        processAssociations={[]}
        measurementsLoading={false}
        measurementsError=""
        onRefreshProcessContext={vi.fn().mockResolvedValue(undefined)}
        onMeasurementAssociationAction={vi.fn().mockResolvedValue(true)}
        onReview={onReview}
        onClose={vi.fn()}
      />,
    )

    expect(screen.getByText('Recorded human reviews')).toBeInTheDocument()
    expect(screen.getByText(/Initial line lead escalation/)).toBeInTheDocument()

    const dialog = screen.getByRole('dialog', { name: 'Inspection details' })
    const buttons = dialog.querySelectorAll('button:not(:disabled)')
    expect(buttons[0]).toHaveAccessibleName('Close details')
    expect(buttons[buttons.length - 1]).toHaveTextContent('Flag defect')

    fireEvent.click(screen.getByRole('button', { name: 'Escalate' }))
    await waitFor(() =>
      expect(onReview).toHaveBeenCalledWith(inspection, 'escalation_requested', 'Reviewed in ForgeSight workspace'),
    )
  })

  it('evaluates permission helpers accurately', () => {
    expect(hasAnyPermission(['assets:read'], ['users:manage', 'tenants:manage'])).toBe(false)
    expect(hasAnyPermission(['assets:read', 'reports:read'], ['reports:read'])).toBe(true)
    expect(statusLabel('normal_pattern_review')).toBe('normal pattern review')
  })
})
