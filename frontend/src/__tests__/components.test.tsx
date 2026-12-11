import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { InspectionDetail } from '../components/InspectionDetail'
import { Login } from '../components/Login'
import { Overview } from '../components/Overview'
import type { Inspection } from '../types'
import { hasAnyPermission, statusLabel } from '../utils/format'

describe('ForgeSight UI components', () => {
  it('supports API key default and username/password login toggle', async () => {
    const onLoginKey = vi.fn().mockResolvedValue(undefined)
    const onLoginUser = vi.fn().mockResolvedValue(undefined)
    render(<Login onLoginKey={onLoginKey} onLoginUser={onLoginUser} />)

    const keyInput = screen.getByLabelText('Workspace API key')
    expect(keyInput).toBeInTheDocument()
    fireEvent.change(keyInput, { target: { value: 'a'.repeat(32) } })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))
    await waitFor(() => expect(onLoginKey).toHaveBeenCalledWith('a'.repeat(32)))

    fireEvent.click(screen.getByRole('tab', { name: 'User account' }))
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'qe.carol' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'SecretPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))
    await waitFor(() => expect(onLoginUser).toHaveBeenCalledWith('qe.carol', 'SecretPass123!'))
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
