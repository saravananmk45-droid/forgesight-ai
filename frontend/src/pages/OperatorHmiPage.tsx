import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Camera, Film, Play, Radio, ShieldAlert, UploadCloud } from 'lucide-react'
import { api } from '../api'
import { GeminiReasoningCard } from '../components/GeminiReasoningCard'
import { FilterBar } from '../components/ui'
import type {
  AlertEventRecord,
  Asset,
  CameraStreamRecord,
  GeminiAnalysisRecord,
  Inspection,
  MediaArtifactRecord,
  ZoneWsAlertPayload,
} from '../types'
import { formatDate } from '../utils/format'

export function OperatorHmiPage({
  assets,
  wsConnected,
  activeZoneId,
  onTriggerLocalOverlay,
  onRefreshWorkspace,
}: {
  assets: Asset[]
  wsConnected: boolean
  activeZoneId: string
  onTriggerLocalOverlay: (payload: ZoneWsAlertPayload) => void
  onRefreshWorkspace: () => Promise<void>
}) {
  const [streams, setStreams] = useState<CameraStreamRecord[]>([])
  const [alerts, setAlerts] = useState<AlertEventRecord[]>([])
  const [selectedInsp, setSelectedInsp] = useState<Inspection | null>(null)
  const [artifacts, setArtifacts] = useState<MediaArtifactRecord[]>([])
  const [gemini, setGemini] = useState<GeminiAnalysisRecord | null>(null)
  const [uploadKind, setUploadKind] = useState<'image' | 'video'>('image')
  const [assetExtId, setAssetExtId] = useState('')
  const [sourceId, setSourceId] = useState('')
  const [productCode, setProductCode] = useState('STAMP-BODY-A')
  const [batchId, setBatchId] = useState('SHIFT-A-01')
  const [file, setFile] = useState<File | null>(null)
  const [streamSearch, setStreamSearch] = useState('')
  const [protocolFilter, setProtocolFilter] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const machines = assets.filter(a => a.asset_type === 'machine' || a.asset_type === 'workstation')

  const filteredStreams = useMemo(() => {
    const q = streamSearch.trim().toLowerCase()
    return streams.filter(s => {
      if (protocolFilter && s.protocol !== protocolFilter) return false
      if (
        q &&
        !`${s.name} ${s.machine_external_id} ${s.zone_external_id || ''}`
          .toLowerCase()
          .includes(q)
      ) {
        return false
      }
      return true
    })
  }, [protocolFilter, streamSearch, streams])

  const loadData = useCallback(async () => {
    try {
      const [sRows, aRows] = await Promise.all([api.streams(), api.alerts({ status: 'open' })])
      setStreams(sRows)
      setAlerts(aRows)
    } catch {
      /* handled by workspace shell */
    }
  }, [])

  useEffect(() => {
    void loadData()
  }, [loadData])

  useEffect(() => {
    if (!assetExtId && machines.length > 0) {
      setAssetExtId(machines[0].external_id)
    }
  }, [assetExtId, machines])

  async function inspectResult(insp: Inspection) {
    setSelectedInsp(insp)
    try {
      const [arts, gem] = await Promise.all([
        api.inspectionArtifacts(insp.id),
        api.geminiAnalysis(insp.id).catch(() => null),
      ])
      setArtifacts(arts)
      setGemini(gem)
    } catch {
      setArtifacts([])
      setGemini(null)
    }
  }

  async function handleSimulateCrack(stream: CameraStreamRecord) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await api.simulateStreamDetection(stream.id, 'hairline_crack_critical')
      setNotice(`Detected ${res.defect_category} (${res.severity}) — Alert ${res.alert_id ?? 'logged'}`)
      onTriggerLocalOverlay({
        event_type: 'CRITICAL_STOP_ALERT',
        alert_id: res.alert_id ?? undefined,
        zone_id: stream.zone_external_id || activeZoneId,
        machine_id: stream.machine_external_id,
        inspection_id: res.inspection_id,
        defect_category: res.defect_category,
        severity: 'CRITICAL_STOP',
        tts_announcement: `Critical Alert in Zone ${stream.zone_external_id || activeZoneId}: Pre-failure crack detected on Machine ${stream.machine_external_id}. Stop Machine ${stream.machine_external_id} immediately and await Quality inspection.`,
        advisory_summary: 'Advisory live stream detection triggered from Zone HMI.',
      })
      await Promise.all([loadData(), onRefreshWorkspace()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Simulation failed')
    } finally {
      setBusy(false)
    }
  }

  async function handleUpload(event: FormEvent) {
    event.preventDefault()
    if (!file || !assetExtId) return
    setError('')
    setNotice('')
    const lowerName = file.name.toLowerCase()
    if (file.size === 0) {
      setError('Uploaded media file cannot be empty.')
      return
    }
    if (uploadKind === 'video') {
      if (file.size > 250 * 1024 * 1024) {
        setError('Video exceeds the 250 MiB upload limit.')
        return
      }
      if (!/\.(mp4|mov|avi|webm)$/.test(lowerName)) {
        setError('Supported video formats are MP4, MOV, AVI, and WebM.')
        return
      }
    } else {
      if (file.size > 20 * 1024 * 1024) {
        setError('Image exceeds the 20 MiB upload limit.')
        return
      }
      if (!/\.(jpe?g|png|webp|bmp)$/.test(lowerName)) {
        setError('Supported image formats are JPEG, PNG, WebP, and BMP.')
        return
      }
    }
    setBusy(true)
    try {
      const form = new FormData()
      form.append('asset_external_id', assetExtId)
      form.append('source_id', sourceId.trim() || `HMI-${Date.now()}`)
      form.append('product_code', productCode.trim() || 'PART-01')
      form.append('batch_id', batchId.trim() || 'BATCH-01')
      let created: Inspection
      if (uploadKind === 'video') {
        form.append('video', file)
        created = await api.uploadVideoInspection(form)
      } else {
        form.append('image', file)
        created = await api.createInspection(form)
      }
      setNotice(`Uploaded ${uploadKind} inspection ${created.id.slice(0, 8)} (${created.status})`)
      setSourceId('')
      setFile(null)
      await inspectResult(created)
      await Promise.all([loadData(), onRefreshWorkspace()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Upload failed')
    } finally {
      setBusy(false)
    }
  }

  const videoArtifact = artifacts.find(a => a.artifact_type === 'raw_video')
  const keyframeArtifacts = artifacts.filter(a => a.artifact_type === 'keyframe')

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="eyebrow">MACHINE OPERATOR ZONE HMI • {activeZoneId}</span>
          <h2>Live Workstation Monitoring &amp; Containment Console</h2>
          <p className="muted">
            Monitors continuous zone camera streams, receives sub-2s voice stop alerts, and uploads manual
            photos or inspection videos for Google Gemini multimodal analysis.
          </p>
        </div>
        <div className="hmi-status-badges">
          <span className={`live-pill ${wsConnected ? 'connected' : 'reconnecting'}`}>
            <Radio size={16} />
            Zone Socket: {wsConnected ? 'LIVE CONNECTED' : 'RECONNECTING'}
          </span>
          <span className="severity-pill sev-warning">
            <ShieldAlert size={16} />
            Open Alerts: {alerts.length}
          </span>
        </div>
      </div>

      {notice && <div className="inline-notice">{notice}</div>}
      {error && (
        <div className="inline-error" role="alert">
          {error}
        </div>
      )}

      <div className="fs-card">
        <div className="card-header-row">
          <div className="card-title-group">
            <Camera size={22} />
            <h3>Live Zone Camera Wall</h3>
          </div>
          <span className="meta-chip">{filteredStreams.length} active feed(s)</span>
        </div>

        <FilterBar
          searchValue={streamSearch}
          onSearchChange={setStreamSearch}
          searchLabel="Search Streams"
          searchPlaceholder="Search camera, machine, or zone…"
          selects={[
            {
              id: 'hmi-proto-filter',
              label: 'Protocol',
              value: protocolFilter,
              onChange: setProtocolFilter,
              options: [
                { value: '', label: 'All Protocols' },
                { value: 'mp4_simulator', label: 'MP4 Simulator' },
                { value: 'webcam', label: 'USB Webcam' },
                { value: 'rtsp', label: 'RTSP IP Camera' },
              ],
            },
          ]}
          onReset={() => {
            setStreamSearch('')
            setProtocolFilter('')
          }}
        />

        {filteredStreams.length === 0 ? (
          <p className="muted">
            {streams.length === 0
              ? 'No camera streams registered yet. Ask your Plant Admin to onboard a CameraStream in the Plant Admin Console.'
              : 'No camera feeds matched the active search or protocol filter.'}
          </p>
        ) : (
          <div className="camera-wall-grid">
            {filteredStreams.map(stream => (
              <article key={stream.id} className="camera-tile fs-card">
                <div className="camera-tile-head">
                  <div>
                    <strong>{stream.name}</strong>
                    <span className="meta-label">
                      {stream.machine_external_id} • {stream.protocol.toUpperCase()} • {stream.target_fps} FPS
                    </span>
                  </div>
                  <span className={`live-pill ${stream.status === 'live' ? 'connected' : 'reconnecting'}`}>
                    {stream.status.toUpperCase()}
                  </span>
                </div>
                <img
                  src={api.streamPreviewUrl(stream.id)}
                  alt={`Live camera feed for ${stream.machine_external_id}`}
                  className="camera-preview-img"
                />
                <div className="camera-tile-actions">
                  <button
                    type="button"
                    className="button danger small"
                    disabled={busy}
                    onClick={() => void handleSimulateCrack(stream)}
                  >
                    <Play size={16} />
                    Simulate Crack Stop Alert
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </div>

      <div className="split-grid-2">
        <form onSubmit={handleUpload} className="fs-card stack-form">
          <div className="card-header-row">
            <div className="card-title-group">
              <UploadCloud size={22} />
              <h3>Manual Photo &amp; Video Inspection Upload</h3>
            </div>
            <div className="auth-mode-tabs">
              <button
                type="button"
                className={`tab-pill ${uploadKind === 'image' ? 'active' : ''}`}
                onClick={() => setUploadKind('image')}
              >
                Image (&le;20 MiB)
              </button>
              <button
                type="button"
                className={`tab-pill ${uploadKind === 'video' ? 'active' : ''}`}
                onClick={() => setUploadKind('video')}
              >
                <Film size={15} />
                Video (&le;250 MiB)
              </button>
            </div>
          </div>

          <label htmlFor="op-asset">Target Machine / Workstation</label>
          <select id="op-asset" value={assetExtId} onChange={e => setAssetExtId(e.target.value)} required>
            {machines.length === 0 && <option value="">No machines registered</option>}
            {machines.map(m => (
              <option key={m.id} value={m.external_id}>
                {m.external_id} — {m.name}
              </option>
            ))}
          </select>

          <div className="form-row-2">
            <div>
              <label htmlFor="op-source">Source Observation ID</label>
              <input
                id="op-source"
                value={sourceId}
                onChange={e => setSourceId(e.target.value)}
                placeholder="CAM-OP-001"
              />
            </div>
            <div>
              <label htmlFor="op-product">Product Code</label>
              <input
                id="op-product"
                value={productCode}
                onChange={e => setProductCode(e.target.value)}
                required
              />
            </div>
          </div>

          <label htmlFor="op-batch">Production Batch ID</label>
          <input id="op-batch" value={batchId} onChange={e => setBatchId(e.target.value)} required />

          <label htmlFor="op-file">
            Select {uploadKind === 'video' ? 'Video (MP4, MOV, AVI, WebM)' : 'Image (JPEG, PNG, WebP, BMP)'}
          </label>
          <input
            id="op-file"
            type="file"
            accept={
              uploadKind === 'video'
                ? '.mp4,.mov,.avi,.webm,video/*'
                : '.jpg,.jpeg,.png,.webp,.bmp,image/*'
            }
            onChange={e => setFile(e.target.files?.[0] ?? null)}
            required
          />

          <button type="submit" className="button primary large" disabled={busy || !file || !assetExtId}>
            {busy ? 'Analyzing with Vision + Gemini…' : `Upload & Analyze ${uploadKind.toUpperCase()}`}
          </button>
        </form>

        <div className="fs-card">
          <h3>Active Zone Alerts ({alerts.length})</h3>
          {alerts.length === 0 ? (
            <p className="muted">No unacknowledged alerts in this zone.</p>
          ) : (
            <div className="alert-stack">
              {alerts.map(a => (
                <div key={a.id} className="alert-row-card">
                  <div>
                    <strong>
                      {a.machine_external_id} • {a.defect_category.replaceAll('_', ' ')}
                    </strong>
                    <div className="meta-label">
                      {a.severity} • {formatDate(a.detected_at)}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="button danger small"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true)
                      setError('')
                      try {
                        await api.acknowledgeAlert(a.id, true, 'Operator acknowledged from Zone HMI')
                        setNotice(`Acknowledged machine stop for ${a.machine_external_id}.`)
                        await Promise.all([loadData(), onRefreshWorkspace()])
                      } catch (cause) {
                        setError(cause instanceof Error ? cause.message : 'Alert acknowledgement failed')
                      } finally {
                        setBusy(false)
                      }
                    }}
                  >
                    Acknowledge Stop
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {selectedInsp && (
        <div className="split-grid-2">
          <div className="fs-card">
            <h3>Uploaded Media &amp; Keyframe Timeline</h3>
            {videoArtifact ? (
              <div className="video-scrubber-box">
                <video
                  controls
                  className="media-preview-player"
                  src={api.artifactUrl(selectedInsp.id, videoArtifact.id)}
                />
                {keyframeArtifacts.length > 0 && (
                  <div className="keyframe-strip">
                    {keyframeArtifacts.map(kf => (
                      <div key={kf.id} className="keyframe-thumb">
                        <img src={api.artifactUrl(selectedInsp.id, kf.id)} alt="Extracted video keyframe" />
                        <span>{((kf.frame_timestamp_ms ?? 0) / 1000).toFixed(1)}s</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <img
                src={`/api/v1/inspections/${encodeURIComponent(selectedInsp.id)}/image`}
                alt="Uploaded inspection evidence"
                className="media-preview-player"
              />
            )}
          </div>
          <GeminiReasoningCard analysis={gemini} />
        </div>
      )}
    </section>
  )
}
