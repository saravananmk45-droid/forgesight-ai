import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { api } from '../api'
import { AdminView } from '../pages/AdminView'
import { OtpConfigView } from '../pages/OtpConfigView'

describe('Super Admin OTP Configuration View', () => {
  it('loads default OTP settings, applies presets, and saves updates dynamically', async () => {
    const getSpy = vi.spyOn(api, 'otpPolicy').mockResolvedValue({
      config: {
        otp_expiry_seconds: 300,
        resend_cooldown_seconds: 60,
        max_verification_attempts: 3,
        lockout_duration_seconds: 600,
        auto_unlock_enabled: true,
        updated_by: 'system',
        updated_at: '2026-12-14T10:00:00Z',
      },
      active_lockouts: [
        {
          email: 'locked.user@plant.local',
          failed_attempts_total: 3,
          locked_until: '2026-12-14T10:10:00Z',
          last_failed_at: '2026-12-14T10:00:00Z',
          unlocked_by: null,
          unlocked_at: null,
        },
      ],
    })
    const putSpy = vi.spyOn(api, 'updateOtpPolicy').mockResolvedValue({
      config: {
        otp_expiry_seconds: 240,
        resend_cooldown_seconds: 120,
        max_verification_attempts: 4,
        lockout_duration_seconds: 86400,
        auto_unlock_enabled: true,
        updated_by: 'saravananmk010@gmail.com',
        updated_at: '2026-12-14T10:05:00Z',
      },
      active_lockouts: [],
    })
    const unlockSpy = vi.spyOn(api, 'unlockOtpAccount').mockResolvedValue({
      email: 'locked.user@plant.local',
      failed_attempts_total: 0,
      locked_until: null,
      last_failed_at: null,
      unlocked_by: 'saravananmk010@gmail.com',
      unlocked_at: '2026-12-14T10:05:00Z',
    })

    const onNotice = vi.fn()
    const onError = vi.fn()
    render(<OtpConfigView onNotice={onNotice} onError={onError} />)

    await waitFor(() => expect(getSpy).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('locked.user@plant.local')).toBeInTheDocument()

    // Unlock locked user while visible, then update OTP policy
    fireEvent.click(screen.getByRole('button', { name: /Unlock/i }))
    await waitFor(() => expect(unlockSpy).toHaveBeenCalledWith('locked.user@plant.local'))

    fireEvent.change(screen.getByLabelText('OTP Expiry Preset'), { target: { value: '240' } })
    fireEvent.change(screen.getByLabelText('OTP Resend Cooldown Preset'), { target: { value: '120' } })
    fireEvent.change(screen.getByLabelText(/Maximum OTP Verification Attempts/i), {
      target: { value: '4' },
    })
    fireEvent.change(screen.getByLabelText('Account Lockout Duration Preset'), {
      target: { value: '86400' },
    })

    fireEvent.click(screen.getByRole('button', { name: /Save OTP Configuration/i }))
    await waitFor(() =>
      expect(putSpy).toHaveBeenCalledWith({
        otp_expiry_seconds: 240,
        resend_cooldown_seconds: 120,
        max_verification_attempts: 4,
        lockout_duration_seconds: 86400,
        auto_unlock_enabled: true,
      }),
    )
    expect(onNotice).toHaveBeenCalledWith('Email OTP security policy updated.')

    getSpy.mockRestore()
    putSpy.mockRestore()
    unlockSpy.mockRestore()
  })

  it('renders Super Admin Global Platform Dashboard with cross-tenant drilldown and no local password form', async () => {
    const ovSpy = vi.spyOn(api, 'adminOverview').mockResolvedValue({
      total_tenants: 2,
      active_tenants: 2,
      total_users: 4,
      active_users: 4,
      disabled_users: 0,
      total_assets: 3,
      total_inspections: 12,
      unresolved_inspections: 2,
      total_reviews: 5,
      open_workflows: 1,
      total_datasets: 1,
      total_models: 1,
      total_quality_memory_entries: 1,
      role_summaries: [
        {
          role_name: 'operator',
          description: 'Station evidence submission',
          user_count: 2,
          active_user_count: 2,
          tenant_count: 2,
        },
      ],
      tenant_summaries: [
        {
          tenant_id: 'plant-alpha',
          tenant_name: 'Plant Alpha',
          status: 'active',
          created_at: '2026-12-14T08:00:00Z',
          user_count: 2,
          active_user_count: 2,
          asset_count: 2,
          inspection_count: 8,
          anomaly_count: 1,
          unresolved_inspections: 1,
          review_count: 3,
          open_workflows: 1,
          dataset_count: 1,
          model_count: 1,
          quality_memory_count: 1,
          anomaly_rate: 12.5,
        },
      ],
      recent_activity: [],
    })
    const usersSpy = vi.spyOn(api, 'adminUsers').mockResolvedValue([])
    const drillSpy = vi.spyOn(api, 'adminTenantSummary').mockResolvedValue({
      summary: {
        tenant_id: 'plant-alpha',
        tenant_name: 'Plant Alpha',
        status: 'active',
        created_at: '2026-12-14T08:00:00Z',
        user_count: 2,
        active_user_count: 2,
        asset_count: 2,
        inspection_count: 8,
        anomaly_count: 1,
        unresolved_inspections: 1,
        review_count: 3,
        open_workflows: 1,
        dataset_count: 1,
        model_count: 1,
        quality_memory_count: 1,
        anomaly_rate: 12.5,
      },
      by_inspection_status: { normal_pattern_review: 7, anomaly_review: 1 },
      reviews_by_disposition: { confirmed_defect: 1 },
      role_counts: { operator: 2 },
      users: [
        {
          id: 'u-1',
          username: 'op.alpha@plant.local',
          email: 'op.alpha@plant.local',
          display_name: 'Alpha Operator',
          status: 'active',
          roles: ['operator'],
          created_at: '2026-12-14T08:00:00Z',
        },
      ],
      recent_activity: [],
    })

    render(
      <AdminView
        isSuperAdmin={true}
        canManageUsers={true}
        canManageTenants={true}
        onNotice={vi.fn()}
        onError={vi.fn()}
      />,
    )

    expect(await screen.findByRole('heading', { name: 'Global Platform Dashboard' })).toBeInTheDocument()
    expect(screen.queryByText(/Passwords are stored with salted scrypt/i)).not.toBeInTheDocument()
    expect(screen.getByText('Plant Alpha')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Inspect Account/i }))
    await waitFor(() => expect(drillSpy).toHaveBeenCalledWith('plant-alpha'))
    expect(await screen.findByText('Alpha Operator')).toBeInTheDocument()

    ovSpy.mockRestore()
    usersSpy.mockRestore()
    drillSpy.mockRestore()
  })
})
