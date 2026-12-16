import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

const apiKey = 'playwright-local-test-key-0123456789abcdef'
const imagePng = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEklEQVR4nGOsaOphYGBgYgADABJeAYphkK9LAAAAAElFTkSuQmCC',
  'base64',
)

async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const violations = results.violations.map(violation => ({
      id: violation.id,
      description: violation.description,
      nodes: violation.nodes.map(node => ({ target: node.target, failure: node.failureSummary })),
    }))
  expect(violations).toEqual([])
}

async function authenticateE2ESession(page: Page) {
  await page.goto('/')
  const res = await page.request.post('/api/v1/auth/login', { data: { api_key: apiKey } })
  expect(res.ok()).toBe(true)
  await page.reload()
  const skipBtn = page.getByRole('button', { name: /Skip for Now/i })
  await skipBtn.waitFor({ state: 'visible', timeout: 10000 })
  await skipBtn.click()
  await page.getByRole('button', { name: /^Overview$/i }).click()
}

test('application entry opens /login Sign In cleanly without SSO, API key, or hardcoded emails', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/login$/)
  await expect(page.getByRole('heading', { name: 'Sign in to ForgeSight AI' })).toBeVisible()
  await expect(page.getByPlaceholder('Enter your email address')).toBeVisible()
  await expect(page.getByPlaceholder('Enter your password')).toBeVisible()
  await expect(page.getByRole('button', { name: /Verify Credentials & Send OTP/i })).toBeVisible()
  await expect(page.getByRole('button', { name: /Sign in with Keycloak/i })).toHaveCount(0)
  await expect(page.getByLabel(/Workspace API key/i)).toHaveCount(0)
  await expect(page.getByText('saravananmk010@gmail.com')).toHaveCount(0)
  await expectAccessible(page)

  await page.getByPlaceholder('Enter your email address').fill('unknown.operator@plant.local')
  await page.getByPlaceholder('Enter your password').fill('WrongPassword123!')
  await page.getByRole('button', { name: /Verify Credentials & Send OTP/i }).click()
  await expect(page.getByRole('alert')).toContainText('Invalid email or password')
  await expectAccessible(page)
})

test('registers a workstation, submits live evidence, and records a human review', async ({ page }) => {
  const runId = Date.now()
  const assetId = `E2E-REVIEW-${runId}`
  await authenticateE2ESession(page)
  await expect(page.getByRole('heading', { name: 'Quality overview' })).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: /Workstations/ }).click()
  await expectAccessible(page)
  await page.getByLabel('External ID').fill(assetId)
  await page.getByLabel('Display name').fill('Final visual inspection')
  await page.getByRole('button', { name: 'Add workstation' }).click()
  await expect(page.getByText('Final visual inspection')).toBeVisible()

  await page.getByRole('button', { name: /Inspections/ }).click()
  await expectAccessible(page)
  await page.getByLabel('Source observation ID').fill(`CAM-${runId}`)
  await page.getByLabel('Product code').fill('PART-A')
  await page.getByLabel('Batch / lot').fill(`LOT-${runId}`)
  await page.locator('#image-file').setInputFiles({
    name: 'inspection.png',
    mimeType: 'image/png',
    buffer: imagePng,
  })
  await page.getByRole('button', { name: 'Submit for review' }).click()
  await expect(page.getByRole('dialog', { name: 'Inspection details' })).toBeVisible()
  await expectAccessible(page)
  const details = page.getByRole('dialog', { name: 'Inspection details' })
  await expect(details.getByText('Not evaluated', { exact: true })).toBeVisible()
  await expect(details.getByRole('heading', { name: 'Recent process readings' })).toBeVisible()
  await expect(details.getByText('No process readings are recorded for this workstation.')).toBeVisible()
  await page.getByRole('button', { name: 'Flag defect' }).click()
  await expect(page.getByText('Review recorded in the audit history.')).toBeVisible()
})

test('connects the browser to the real API through upload and audit review', async ({ page }) => {
  const runId = Date.now()
  const assetId = `E2E-${runId}`
  await authenticateE2ESession(page)
  await expect(page.getByRole('heading', { name: 'Quality overview' })).toBeVisible()

  await page.getByRole('button', { name: /Workstations/ }).click()
  await page.getByLabel('External ID').fill(assetId)
  await page.getByLabel('Display name').fill('Browser integration workstation')
  await page.getByRole('button', { name: 'Add workstation' }).click()
  await expect(
    page.locator('.asset-list').getByText('Browser integration workstation', { exact: true }),
  ).toBeVisible()

  const measurementResponse = await page.evaluate(async ({ externalId, runId }) => {
    const csrfCookie = document.cookie.split('; ').find(cookie => cookie.startsWith('forgesight_csrf='))
    return fetch(`/api/v1/assets/${encodeURIComponent(externalId)}/measurements`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-ForgeSight-CSRF': csrfCookie?.slice('forgesight_csrf='.length) || '',
      },
      body: JSON.stringify({
        source_system: 'browser-plc',
        source_id: `E2E-MEASURE-${runId}`,
        parameter: 'hydraulic_pressure',
        value: '7.5000',
        unit: 'bar',
        observed_at: new Date().toISOString(),
        quality_flag: 'unknown',
      }),
    }).then(async response => ({ ok: response.ok, status: response.status, body: await response.json() }))
  }, { externalId: assetId, runId })
  expect(measurementResponse.ok).toBe(true)
  expect(measurementResponse.status).toBe(201)
  expect(measurementResponse.body.assessment_status).toBe('not_assessed')
  const measurementId = measurementResponse.body.id as string

  await page.getByRole('button', { name: /Inspections/ }).click()
  await page.getByLabel('Workstation').selectOption(assetId)
  const inspectionSourceId = `CAM-${runId}`
  await page.getByLabel('Source observation ID').fill(inspectionSourceId)
  await page.getByLabel('Product code').fill('E2E-PART')
  await page.getByLabel('Batch / lot').fill('E2E-LOT')
  await page.locator('#image-file').setInputFiles({
    name: 'real-api-inspection.png',
    mimeType: 'image/png',
    buffer: imagePng,
  })
  await page.getByRole('button', { name: 'Submit for review' }).click()
  const dialog = page.getByRole('dialog', { name: 'Inspection details' })
  const inspectionsResponse = await page.evaluate(async () => {
    const response = await fetch('/api/v1/inspections?limit=100')
    return { ok: response.ok, rows: await response.json() as Array<{ id: string; source_id: string }> }
  })
  expect(inspectionsResponse.ok).toBe(true)
  const inspectionId = inspectionsResponse.rows.find(row => row.source_id === inspectionSourceId)?.id
  if (!inspectionId) throw new Error(`Inspection ${inspectionSourceId} was not returned by the API`)
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('button', { name: 'Close details' })).toBeFocused()
  await expect(dialog.getByText('Not evaluated', { exact: true })).toBeVisible()
  await expect(dialog.getByText('7.5000')).toBeVisible()
  await expect(dialog.getByText(`E2E-MEASURE-${runId}`)).toBeVisible()
  await expect(dialog.getByText('unknown', { exact: true })).toBeVisible()
  await expect(dialog.getByText('Engineering assessment: not assessed')).toBeVisible()
  await dialog.getByRole('button', { name: 'Link to inspection' }).click()
  await dialog.getByLabel('Why does this reading relate to this inspection?').fill('Confirmed using the operator shift log')
  const associationReads = new RegExp(`/api/v1/inspections/${inspectionId}/measurement-associations(?:\\?.*)?$`)
  const failAssociationRead = (route: import('@playwright/test').Route) =>
    route.request().method() === 'GET' ? route.abort() : route.continue()
  await page.route(associationReads, failAssociationRead)
  await dialog.getByRole('button', { name: 'Record operator assertion' }).click()
  await expect(dialog.getByRole('alert')).toContainText('The association was saved, but process context could not be refreshed')
  await expectAccessible(page)
  await page.unroute(associationReads, failAssociationRead)
  const retryProcessContext = dialog.getByRole('button', { name: 'Retry' })
  await retryProcessContext.focus()
  await expect(retryProcessContext).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(dialog.locator('.association-history').getByText('Operator asserted', { exact: true })).toBeVisible()
  await expect(dialog.locator('.association-history').getByText('Reason: Confirmed using the operator shift log')).toBeVisible()
  const activeAssociations = await page.evaluate(async (id) => {
    const response = await fetch(`/api/v1/inspections/${encodeURIComponent(id)}/measurement-associations`)
    return response.json() as Promise<Array<{ basis: string; status: string; reason: string; measurement: { id: string } }>>
  }, inspectionId)
  expect(activeAssociations).toHaveLength(1)
  expect(activeAssociations[0]?.basis).toBe('operator_asserted')
  expect(activeAssociations[0]?.status).toBe('active')
  expect(activeAssociations[0]?.measurement.id).toBe(measurementId)
  await dialog.getByRole('button', { name: 'Retract' }).click()
  await dialog.getByLabel('Why is this association being retracted?').fill('The wrong inspection was selected')
  await dialog.getByRole('button', { name: 'Record retraction' }).click()
  await expect(dialog.getByText('Retraction: The wrong inspection was selected')).toBeVisible()
  const retractedAssociations = await page.evaluate(async (id) => {
    const response = await fetch(`/api/v1/inspections/${encodeURIComponent(id)}/measurement-associations`)
    return response.json() as Promise<Array<{ status: string; retracted_reason: string | null }>>
  }, inspectionId)
  expect(retractedAssociations[0]?.status).toBe('retracted')
  expect(retractedAssociations[0]?.retracted_reason).toBe('The wrong inspection was selected')
  await page.getByRole('button', { name: 'Flag defect' }).click()
  await expect(page.getByText('Review recorded in the audit history.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Close details' }).click()
  await page.getByLabel('Search inspections').fill(inspectionSourceId)
  await expect(page.locator('.data-table tbody tr')).toHaveCount(1)
  await expect(page.getByText('1 matching records')).toBeVisible()
  await page.getByLabel('Filter by result status').selectOption('not_evaluated')
  await expect(page.locator('.data-table tbody tr')).toHaveCount(1)
  await page.getByLabel('Sort inspections').selectOption('source_id')
  await page.getByLabel('Sort order').selectOption('asc')
  await expect(page.getByText(/Showing 1/)).toBeVisible()

  const inspectionRow = page.locator('.data-table tbody tr').filter({ hasText: inspectionSourceId })
  await inspectionRow.click()
  await expect(dialog).toBeVisible()
  const closeDetails = dialog.getByRole('button', { name: 'Close details' })
  await expect(closeDetails).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(dialog.getByRole('button', { name: 'Flag defect' })).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(closeDetails).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()
  await expect(inspectionRow).toBeFocused()

  const failInspectionReads = (route: { abort: () => Promise<void> }) => route.abort()
  await page.route(/\/api\/v1\/inspections\?/, failInspectionReads)
  await page.getByLabel('Search inspections').fill(`${inspectionSourceId} `)
  const listAlert = page.getByRole('alert').filter({ hasText: 'Cannot reach the ForgeSight API' })
  await expect(listAlert).toBeVisible()
  await expect(page.locator('.data-table tbody tr')).toHaveCount(0)
  await expect(page.getByText('Inspection records unavailable')).toBeVisible()
  await expectAccessible(page)
  await page.unroute(/\/api\/v1\/inspections\?/, failInspectionReads)
  await listAlert.getByRole('button', { name: 'Retry' }).click()
  await expect(page.locator('.data-table tbody tr')).toHaveCount(1)
})

test('keeps the sign-in and workspace usable at a narrow mobile viewport', async ({ page }) => {
  const runId = Date.now()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expectAccessible(page)
  await expect(page.getByPlaceholder('Enter your email address')).toBeVisible()
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390)

  await authenticateE2ESession(page)
  await expect(page.getByRole('heading', { name: 'Quality overview' })).toBeVisible()
  await expectAccessible(page)
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390)

  await page.getByRole('button', { name: /Workstations/ }).click()
  await expect(page.getByRole('heading', { name: 'Workstations' })).toBeVisible()
  await expectAccessible(page)
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390)

  await page.getByLabel('External ID').fill(`MOBILE-WS-${runId}`)
  await page.getByLabel('Display name').fill('Mobile workstation')
  await page.getByRole('button', { name: 'Add workstation' }).click()
  await page.getByRole('button', { name: /Inspections/ }).click()
  await page.getByLabel('Workstation').selectOption(`MOBILE-WS-${runId}`)
  await page.getByLabel('Source observation ID').fill(`MOBILE-CAM-${runId}`)
  await page.getByLabel('Product code').fill('MOBILE-PART')
  await page.getByLabel('Batch / lot').fill(`MOBILE-LOT-${runId}`)
  await page.locator('#image-file').setInputFiles({ name: 'mobile-inspection.png', mimeType: 'image/png', buffer: imagePng })
  await page.getByRole('button', { name: 'Submit for review' }).click()
  const detail = page.getByRole('dialog', { name: 'Inspection details' })
  await expect(detail.getByRole('heading', { name: 'Recent process readings' })).toBeVisible()
  await expect(detail.getByText('No process readings are recorded for this workstation.')).toBeVisible()
  await expectAccessible(page)
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390)
})

test('navigates Stage 3 governance, workflows, reports, and user admin views with axe compliance', async ({ page }) => {
  const runId = Date.now()
  await authenticateE2ESession(page)
  await expect(page.getByRole('heading', { name: 'Quality overview' })).toBeVisible()

  await page.getByRole('button', { name: /AI Governance/ }).click()
  await expect(page.getByRole('heading', { name: 'AI Governance' })).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: /Intelligence/ }).click()
  await expect(page.getByRole('heading', { name: 'Platform Intelligence' })).toBeVisible()
  await expectAccessible(page)
  await page.getByRole('button', { name: /AI Governance/ }).click()
  await page.getByPlaceholder('visa-pcb-2026').fill(`ds-e2e-${runId}`)
  await page.getByRole('button', { name: 'Register dataset' }).click()
  await expect(page.getByText(`ds-e2e-${runId}`)).toBeVisible()

  await page.getByRole('button', { name: /Workflows/ }).click()
  await expect(page.getByRole('heading', { name: 'Workflows & Notifications' })).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: /Reports & Audit/ }).click()
  await expect(page.getByRole('heading', { name: 'Reports & Audit Trail' })).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: /Workspace Users/ }).click()
  await expect(page.getByRole('heading', { name: /Workspace Users/i })).toBeVisible()
  await expectAccessible(page)
})
