import { useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, ArrowUpRight, Check, ShieldCheck, Upload } from 'lucide-react'
import type { Asset } from '../types'

export function UploadPanel({
  assets,
  busy,
  onSubmit,
}: {
  assets: Asset[]
  busy: boolean
  onSubmit: (form: FormData) => Promise<void>
}) {
  const [file, setFile] = useState<File | null>(null)
  const [assetId, setAssetId] = useState(assets[0]?.external_id ?? '')
  const [sourceId, setSourceId] = useState('')
  const [productCode, setProductCode] = useState('')
  const [batchId, setBatchId] = useState('')
  const [formError, setFormError] = useState('')

  useEffect(() => {
    if (!assetId && assets[0]) setAssetId(assets[0].external_id)
  }, [assets, assetId])

  async function submit(event: FormEvent) {
    event.preventDefault()
    setFormError('')
    if (!file) {
      setFormError('Choose an image file to continue.')
      return
    }
    const maxBytes = 20 * 1024 * 1024
    const lowerName = file.name.toLowerCase()
    if (file.size === 0 || file.size > maxBytes) {
      setFormError('Image must be non-empty and at most 20 MiB.')
      return
    }
    if (!/\.(jpe?g|png|webp|bmp)$/.test(lowerName)) {
      setFormError('Supported image formats are JPEG, PNG, WebP, and BMP.')
      return
    }
    if (!assetId) {
      setFormError('Register a workstation before uploading inspection evidence.')
      return
    }
    const data = new FormData()
    data.append('image', file)
    data.append('asset_external_id', assetId)
    data.append('source_id', sourceId)
    data.append('product_code', productCode)
    data.append('batch_id', batchId)
    await onSubmit(data)
  }

  return (
    <form id="inspection-upload" className="surface upload-panel" onSubmit={submit}>
      <div className="upload-panel-head">
        <div className="upload-icon">
          <Upload size={19} />
        </div>
        <div>
          <h2>Submit inspection evidence</h2>
          <p>Upload one image with its production context. Maximum size: 20 MiB.</p>
        </div>
        <span className="advisory-chip">
          <ShieldCheck size={14} />
          Review required
        </span>
      </div>
      <div className="upload-fields">
        <label>
          Workstation
          <select value={assetId} onChange={event => setAssetId(event.target.value)} required>
            <option value="">Select workstation</option>
            {assets.map(asset => (
              <option key={asset.id} value={asset.external_id}>
                {asset.name} · {asset.external_id}
              </option>
            ))}
          </select>
        </label>
        <label>
          Source observation ID
          <input
            value={sourceId}
            onChange={event => setSourceId(event.target.value)}
            placeholder="e.g. CAM-01-00042"
            required
            maxLength={200}
          />
        </label>
        <label>
          Product code
          <input
            value={productCode}
            onChange={event => setProductCode(event.target.value)}
            placeholder="e.g. PART-A"
            required
            maxLength={100}
          />
        </label>
        <label>
          Batch / lot ID
          <input
            value={batchId}
            onChange={event => setBatchId(event.target.value)}
            placeholder="e.g. LOT-2026-010"
            required
            maxLength={100}
          />
        </label>
      </div>
      <label
        className={file ? 'drop-zone file-chosen' : 'drop-zone'}
        htmlFor="image-file"
        onDragOver={event => event.preventDefault()}
        onDrop={event => {
          event.preventDefault()
          const dropped = event.dataTransfer.files.item(0)
          if (dropped) setFile(dropped)
        }}
      >
        <input
          id="image-file"
          type="file"
          accept="image/jpeg,image/png,image/webp,image/bmp"
          onChange={event => setFile(event.target.files?.[0] ?? null)}
        />
        <span className="drop-icon">{file ? <Check size={19} /> : <Upload size={19} />}</span>
        <span>
          <strong>{file ? file.name : 'Choose an image or drop it here'}</strong>
          <small>
            {file
              ? `${(file.size / 1024 / 1024).toFixed(2)} MiB · ${file.type || 'image'}`
              : 'JPEG, PNG, WebP or BMP · up to 20 MiB'}
          </small>
        </span>
        <span className="browse-button">Browse files</span>
      </label>
      {formError && (
        <div className="inline-error">
          <AlertCircle size={15} />
          {formError}
        </div>
      )}
      <div className="upload-footer">
        <p>
          <ShieldCheck size={15} />
          The image is stored locally and linked to its inspection record.
        </p>
        <button className="button primary" disabled={busy || !assets.length}>
          {busy ? 'Submitting…' : 'Submit for review'}
          <ArrowUpRight size={16} />
        </button>
      </div>
    </form>
  )
}
