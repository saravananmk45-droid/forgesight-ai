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

test('shows a clear authentication error for a rejected key', async ({ page }) => {
  await page.goto('/')
  await expectAccessible(page)
  await page.getByLabel('Workspace API key').fill('incorrect-key-that-is-long-enough')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('Invalid credentials')).toBeVisible()
  await expectAccessible(page)
})

test('registers a workstation, submits live evidence, and records a human review', async ({ page }) => {
  const runId = Date.now()
  const assetId = `E2E-REVIEW-${runId}`
  await page.goto('/')
  await page.getByLabel('Workspace API key').fill(apiKey)
  await page.getByRole('button', { name: 'Sign in' }).click()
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
  await expect(page.getByText('Not evaluated', { exact: true })).toBeVisible()
  const details = page.getByRole('dialog', { name: 'Inspection details' })
  await expect(details.getByRole('heading', { name: 'Recent process readings' })).toBeVisible()
  await expect(details.getByText('No process readings are recorded for this workstation.')).toBeVisible()
  await page.getByRole('button', { name: 'Flag defect' }).click()
  await expect(page.getByText('Review recorded in the audit history.')).toBeVisible()
})

test('connects the browser to the real API through upload and audit review', async ({ page }) => {
  const runId = Date.now()
  const assetId = `E2E-${runId}`
  await page.goto('/')
  await page.getByLabel('Workspace API key').fill('playwright-local-test-key-0123456789abcdef')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Quality overview' })).toBeVisible()

  await page.getByRole('button', { name: /Workstations/ }).click()
  await page.getByLabel('External ID').fill(assetId)
  await page.getByLabel('Display name').fill('Browser integration workstation')
  await page.getByRole('button', { name: 'Add workstation' }).click()
  await expect(
    page.locator('.asset-list').getByText('Browser integration workstation', { exact: true }),
  ).toBeVisible()

  const measurementResponse = await page.evaluate(async ({ externalId, runId }) => {
    return fetch(`/api/v1/assets/${encodeURIComponent(externalId)}/measurements`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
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
  await expect(dialog.getByText('Not evaluated', { exact: true })).toBeVisible()
  await expect(dialog.getByText('7.5000')).toBeVisible()
  await expect(dialog.getByText(`E2E-MEASURE-${runId}`)).toBeVisible()
  await expect(dialog.getByText('unknown', { exact: true })).toBeVisible()
  await expect(dialog.getByText('Engineering assessment: not assessed')).toBeVisible()
  await dialog.getByRole('button', { name: 'Link to inspection' }).click()
  await dialog.getByLabel('Why does this reading relate to this inspection?').fill('Confirmed using the operator shift log')
  await dialog.getByRole('button', { name: 'Record operator assertion' }).click()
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
})

test('keeps the sign-in and workspace usable at a narrow mobile viewport', async ({ page }) => {
  const runId = Date.now()
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await expectAccessible(page)
  await expect(page.getByLabel('Workspace API key')).toBeVisible()
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 390)

  await page.getByLabel('Workspace API key').fill(apiKey)
  await page.getByRole('button', { name: 'Sign in' }).click()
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
