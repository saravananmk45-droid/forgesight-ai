import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, Factory, Layers, Plus, Sparkles, Trash2, Wrench } from 'lucide-react'
import { api } from '../api'
import type { Asset, ComponentRecord, MaintenanceRecord, Product, ProductionBatch } from '../types'
import { formatDate, statusLabel } from '../utils/format'
import { EmptyState, StatusBadge } from '../components/Common'

export function AssetsView({
  assets,
  assetsAvailable,
  canWriteAssets,
  canWriteProducts,
  busy,
  onCreate,
  onDelete,
  onRefresh,
  onNotice,
  onError,
}: {
  assets: Asset[]
  assetsAvailable: boolean | null
  canWriteAssets: boolean
  canWriteProducts: boolean
  busy: boolean
  onCreate: (payload: {
    external_id: string
    name: string
    asset_type: string
    parent_external_id?: string | null
  }) => Promise<boolean>
  onDelete: (externalId: string) => Promise<void>
  onRefresh: () => void
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [tab, setTab] = useState<'assets' | 'products' | 'batches' | 'maintenance'>('assets')
  const [externalId, setExternalId] = useState('')
  const [name, setName] = useState('')
  const [assetType, setAssetType] = useState('workstation')
  const [parentExternalId, setParentExternalId] = useState('')

  const [products, setProducts] = useState<Product[]>([])
  const [selectedProductId, setSelectedProductId] = useState('')
  const [components, setComponents] = useState<ComponentRecord[]>([])
  const [batches, setBatches] = useState<ProductionBatch[]>([])
  const [maintenanceAssetId, setMaintenanceAssetId] = useState('')
  const [maintenanceRows, setMaintenanceRows] = useState<MaintenanceRecord[]>([])
  const [subError, setSubError] = useState('')

  const [productCode, setProductCode] = useState('')
  const [variantCode, setVariantCode] = useState('default')
  const [revision, setRevision] = useState('1.0')
  const [productName, setProductName] = useState('')

  const [compCode, setCompCode] = useState('')
  const [compName, setCompName] = useState('')
  const [compRev, setCompRev] = useState('1.0')

  const [batchCode, setBatchCode] = useState('')
  const [batchAsset, setBatchAsset] = useState('')
  const [batchProduct, setBatchProduct] = useState('')

  const [maintSource, setMaintSource] = useState('cmms')
  const [maintSourceId, setMaintSourceId] = useState('')
  const [maintCategory, setMaintCategory] = useState('calibration')
  const [maintSummary, setMaintSummary] = useState('')

  const loadManufacturingData = useCallback(async () => {
    setSubError('')
    try {
      const [prodList, batchList] = await Promise.all([api.products(), api.batches()])
      setProducts(prodList)
      setBatches(batchList)
      if (!selectedProductId && prodList[0]) setSelectedProductId(prodList[0].id)
      if (!batchAsset && assets[0]) setBatchAsset(assets[0].external_id)
      if (!maintenanceAssetId && assets[0]) setMaintenanceAssetId(assets[0].external_id)
    } catch (cause) {
      setSubError(cause instanceof Error ? cause.message : 'Could not load manufacturing catalog')
    }
  }, [assets, batchAsset, maintenanceAssetId, selectedProductId])

  useEffect(() => {
    if (tab !== 'assets') {
      void loadManufacturingData()
    }
  }, [tab, loadManufacturingData])

  useEffect(() => {
    if (tab === 'products' && selectedProductId) {
      api.components(selectedProductId).then(setComponents).catch(() => setComponents([]))
    }
  }, [tab, selectedProductId])

  useEffect(() => {
    if (tab === 'maintenance' && maintenanceAssetId) {
      api
        .maintenanceRecords(maintenanceAssetId)
        .then(setMaintenanceRows)
        .catch(() => setMaintenanceRows([]))
    }
  }, [tab, maintenanceAssetId])

  async function submitAsset(event: FormEvent) {
    event.preventDefault()
    const created = await onCreate({
      external_id: externalId,
      name,
      asset_type: assetType,
      parent_external_id: parentExternalId || null,
    })
    if (created) {
      setExternalId('')
      setName('')
      setParentExternalId('')
    }
  }

  async function submitProduct(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      const created = await api.createProduct({
        product_code: productCode,
        variant_code: variantCode,
        revision,
        name: productName,
      })
      setProductCode('')
      setProductName('')
      onNotice(`Product ${created.product_code} registered.`)
      await loadManufacturingData()
      setSelectedProductId(created.id)
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create product')
    }
  }

  async function submitComponent(event: FormEvent) {
    event.preventDefault()
    if (!selectedProductId) return
    onError('')
    try {
      await api.createComponent(selectedProductId, {
        component_code: compCode,
        name: compName,
        revision: compRev,
      })
      setCompCode('')
      setCompName('')
      onNotice('Component revision added.')
      setComponents(await api.components(selectedProductId))
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create component')
    }
  }

  async function submitBatch(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createBatch({
        asset_external_id: batchAsset,
        product_id: batchProduct || null,
        batch_code: batchCode,
      })
      setBatchCode('')
      onNotice('Production batch opened.')
      setBatches(await api.batches())
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create production batch')
    }
  }

  async function handleBatchStatus(batchId: string, status: string) {
    onError('')
    try {
      await api.transitionBatch(batchId, status)
      onNotice(`Batch status updated to ${statusLabel(status)}.`)
      setBatches(await api.batches())
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not transition batch')
    }
  }

  async function submitMaintenance(event: FormEvent) {
    event.preventDefault()
    if (!maintenanceAssetId) return
    onError('')
    try {
      await api.createMaintenanceRecord(maintenanceAssetId, {
        source_system: maintSource,
        source_id: maintSourceId,
        category: maintCategory,
        summary: maintSummary,
        occurred_at: new Date().toISOString(),
      })
      setMaintSourceId('')
      setMaintSummary('')
      onNotice('Maintenance record recorded.')
      setMaintenanceRows(await api.maintenanceRecords(maintenanceAssetId))
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not create maintenance record')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">PLANT CONFIGURATION</span>
          <h1>Workstations</h1>
          <p>Scope plant assets, product revisions, production batches, and maintenance logs.</p>
        </div>
      </div>

      <div className="subnav-tabs" role="tablist" aria-label="Plant and manufacturing sections">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'assets'}
          className={tab === 'assets' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('assets')}
        >
          Assets & hierarchy
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'products'}
          className={tab === 'products' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('products')}
        >
          Products & components
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'batches'}
          className={tab === 'batches' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('batches')}
        >
          Production batches
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'maintenance'}
          className={tab === 'maintenance' ? 'tab-pill active' : 'tab-pill'}
          onClick={() => setTab('maintenance')}
        >
          Maintenance log
        </button>
      </div>

      {subError && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {subError}
        </div>
      )}

      {tab === 'assets' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitAsset}>
            <div className="form-icon">
              <Factory size={19} />
            </div>
            <h2>Register a workstation</h2>
            <p>Asset identifiers are unique within this local workspace.</p>
            <label>
              External ID
              <input
                value={externalId}
                onChange={event => setExternalId(event.target.value)}
                placeholder="e.g. LINE-01-INSPECT-02"
                required
                maxLength={100}
              />
            </label>
            <label>
              Display name
              <input
                value={name}
                onChange={event => setName(event.target.value)}
                placeholder="Final visual inspection"
                required
                maxLength={200}
              />
            </label>
            <label>
              Asset type
              <select value={assetType} onChange={event => setAssetType(event.target.value)}>
                <option value="workstation">Workstation</option>
                <option value="machine">Machine</option>
                <option value="line">Production line</option>
                <option value="plant">Plant</option>
              </select>
            </label>
            <label>
              Parent asset (optional)
              <select value={parentExternalId} onChange={event => setParentExternalId(event.target.value)}>
                <option value="">None (top-level)</option>
                {assets.map(asset => (
                  <option key={asset.id} value={asset.external_id}>
                    {asset.external_id} ({statusLabel(asset.asset_type)})
                  </option>
                ))}
              </select>
            </label>
            <button className="button primary full" disabled={busy || !canWriteAssets}>
              <Plus size={16} />
              {busy ? 'Saving…' : 'Add workstation'}
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Registered assets</h2>
                <span className="subtle">
                  {assetsAvailable === true ? `${assets.length} total` : assetsAvailable === false ? 'Unavailable' : 'Loading'}
                </span>
              </div>
              <span className="local-tag">API DATA</span>
            </div>
            {assetsAvailable === null ? (
              <div className="screen-loading">
                <span className="spinner" />
                Loading workstations…
              </div>
            ) : assetsAvailable === false ? (
              <div className="inline-error" role="alert">
                <AlertCircle size={15} />
                <span>Workstation records could not be loaded.</span>
                <button className="button outline" onClick={onRefresh}>
                  Retry
                </button>
              </div>
            ) : assets.length ? (
              assets.map(asset => (
                <div className="asset-row" key={asset.id}>
                  <span className="asset-symbol">
                    <Factory size={18} />
                  </span>
                  <div className="asset-copy">
                    <strong>{asset.name}</strong>
                    <span>{asset.external_id}</span>
                  </div>
                  <span className="asset-type">{statusLabel(asset.asset_type)}</span>
                  {canWriteAssets && (
                    <button
                      type="button"
                      className="icon-button"
                      title={`Delete ${asset.external_id}`}
                      aria-label={`Delete ${asset.external_id}`}
                      onClick={() => void onDelete(asset.external_id)}
                    >
                      <Trash2 size={15} />
                    </button>
                  )}
                </div>
              ))
            ) : (
              <EmptyState
                title="No assets registered"
                text="Add a workstation before sending inspection images."
                icon={<Factory size={21} />}
              />
            )}
          </div>
        </div>
      )}

      {tab === 'products' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitProduct}>
            <div className="form-icon">
              <Layers size={19} />
            </div>
            <h2>Register product revision</h2>
            <p>Track product codes, variants, and non-overlapping active revisions.</p>
            <label>
              Product code
              <input value={productCode} onChange={e => setProductCode(e.target.value)} required placeholder="PN-700" />
            </label>
            <label>
              Variant
              <input value={variantCode} onChange={e => setVariantCode(e.target.value)} required />
            </label>
            <label>
              Revision
              <input value={revision} onChange={e => setRevision(e.target.value)} required />
            </label>
            <label>
              Product name
              <input value={productName} onChange={e => setProductName(e.target.value)} required placeholder="Housing flange" />
            </label>
            <button className="button primary full" disabled={!canWriteProducts}>
              <Plus size={16} />
              Register product
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Products & BOM components</h2>
                <span className="subtle">{products.length} products</span>
              </div>
              <span className="local-tag">API DATA</span>
            </div>
            {products.length === 0 ? (
              <EmptyState title="No products registered" text="Register a product revision to link components and batches." icon={<Layers size={21} />} />
            ) : (
              <>
                {products.map(prod => (
                  <div
                    className={`asset-row selectable ${selectedProductId === prod.id ? 'selected-row' : ''}`}
                    key={prod.id}
                    onClick={() => setSelectedProductId(prod.id)}
                  >
                    <div className="asset-copy">
                      <strong>
                        {prod.product_code} ({prod.variant_code} · Rev {prod.revision})
                      </strong>
                      <span>{prod.name}</span>
                    </div>
                    <StatusBadge status={prod.status} />
                  </div>
                ))}
                {selectedProductId && (
                  <div className="detail-section">
                    <h3>Components for selected product</h3>
                    {components.map(comp => (
                      <div className="detail-value" key={comp.id}>
                        <span>
                          {comp.component_code} (Rev {comp.revision})
                        </span>
                        <strong>{comp.name}</strong>
                      </div>
                    ))}
                    {canWriteProducts && (
                      <form className="inline-subform" onSubmit={submitComponent}>
                        <input value={compCode} onChange={e => setCompCode(e.target.value)} placeholder="Component code" required />
                        <input value={compName} onChange={e => setCompName(e.target.value)} placeholder="Component name" required />
                        <input value={compRev} onChange={e => setCompRev(e.target.value)} placeholder="Rev" required />
                        <button className="button secondary">Add component</button>
                      </form>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {tab === 'batches' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitBatch}>
            <div className="form-icon">
              <Layers size={19} />
            </div>
            <h2>Open production batch</h2>
            <p>Associate production lots with stations and track state transitions.</p>
            <label>
              Batch code
              <input value={batchCode} onChange={e => setBatchCode(e.target.value)} required placeholder="LOT-2026-014" />
            </label>
            <label>
              Workstation / line
              <select value={batchAsset} onChange={e => setBatchAsset(e.target.value)} required>
                <option value="">Select asset</option>
                {assets.map(a => (
                  <option key={a.id} value={a.external_id}>
                    {a.name} · {a.external_id}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Product (optional)
              <select value={batchProduct} onChange={e => setBatchProduct(e.target.value)}>
                <option value="">Unspecified</option>
                {products.map(p => (
                  <option key={p.id} value={p.id}>
                    {p.product_code} Rev {p.revision}
                  </option>
                ))}
              </select>
            </label>
            <button className="button primary full" disabled={!canWriteProducts || !assets.length}>
              <Plus size={16} />
              Open batch
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Production batches</h2>
                <span className="subtle">{batches.length} batches</span>
              </div>
              <span className="local-tag">API DATA</span>
            </div>
            {batches.length === 0 ? (
              <EmptyState title="No production batches" text="Open a batch to track run status and holds." icon={<Layers size={21} />} />
            ) : (
              batches.map(batch => (
                <div className="asset-row" key={batch.id}>
                  <div className="asset-copy">
                    <strong>{batch.batch_code}</strong>
                    <span>Started {formatDate(batch.started_at)}</span>
                  </div>
                  <StatusBadge status={batch.status} />
                  {canWriteProducts && batch.status === 'open' && (
                    <button className="button outline association-button" onClick={() => void handleBatchStatus(batch.id, 'on_hold')}>
                      Hold
                    </button>
                  )}
                  {canWriteProducts && (batch.status === 'open' || batch.status === 'on_hold') && (
                    <button className="button secondary association-button" onClick={() => void handleBatchStatus(batch.id, 'closed')}>
                      Close
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {tab === 'maintenance' && (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitMaintenance}>
            <div className="form-icon">
              <Wrench size={19} />
            </div>
            <h2>Log maintenance event</h2>
            <p>Record calibration, tooling swaps, and optic cleaning for RCA context.</p>
            <label>
              Asset
              <select value={maintenanceAssetId} onChange={e => setMaintenanceAssetId(e.target.value)} required>
                <option value="">Select asset</option>
                {assets.map(a => (
                  <option key={a.id} value={a.external_id}>
                    {a.name} · {a.external_id}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Source system
              <input value={maintSource} onChange={e => setMaintSource(e.target.value)} required />
            </label>
            <label>
              Work order ID
              <input value={maintSourceId} onChange={e => setMaintSourceId(e.target.value)} required placeholder="WO-2041" />
            </label>
            <label>
              Category
              <input value={maintCategory} onChange={e => setMaintCategory(e.target.value)} required />
            </label>
            <label>
              Summary
              <input value={maintSummary} onChange={e => setMaintSummary(e.target.value)} required minLength={3} placeholder="Cleaned optical diffuser" />
            </label>
            <button className="button primary full" disabled={!canWriteAssets || !maintenanceAssetId}>
              <Plus size={16} />
              Record maintenance
            </button>
          </form>
          <div className="surface asset-list">
            <div className="section-heading">
              <div>
                <h2>Asset maintenance log</h2>
                <span className="subtle">{maintenanceRows.length} entries</span>
              </div>
              <span className="local-tag">API DATA</span>
            </div>
            {maintenanceRows.length === 0 ? (
              <EmptyState title="No maintenance records" text="Select an asset or record a work order event." icon={<Wrench size={21} />} />
            ) : (
              maintenanceRows.map(rec => (
                <div className="asset-row" key={rec.id}>
                  <div className="asset-copy">
                    <strong>
                      {rec.category} · {rec.source_id}
                    </strong>
                    <span>
                      {rec.summary} ({formatDate(rec.occurred_at)})
                    </span>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      <div className="tip-card">
        <Sparkles size={17} />
        <p>
          <strong>Why scope matters</strong> — the baseline compares images from a single capture setup. Different products
          or workstations require separate validation and models.
        </p>
      </div>
    </section>
  )
}
