import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { Camera, Factory, Volume2 } from 'lucide-react'
import { api } from '../api'
import { FilterBar } from '../components/ui'
import type { Asset, CameraStreamRecord, ZoneTerminalRecord } from '../types'

export function PlantAdminPage({
  assets,
  onRefreshWorkspace,
}: {
  assets: Asset[]
  onRefreshWorkspace: () => Promise<void>
}) {
  const [streams, setStreams] = useState<CameraStreamRecord[]>([])
  const [terminals, setTerminals] = useState<ZoneTerminalRecord[]>([])
  const [extId, setExtId] = useState('')
  const [assetName, setAssetName] = useState('')
  const [assetType, setAssetType] = useState<'plant' | 'line' | 'zone' | 'machine'>('machine')
  const [parentExtId, setParentExtId] = useState('')
  const [stage, setStage] = useState('welding')

  const [streamMachine, setStreamMachine] = useState('')
  const [streamName, setStreamName] = useState('')
  const [streamProtocol, setStreamProtocol] = useState<'rtsp' | 'webcam' | 'mp4_simulator'>('mp4_simulator')
  const [streamUri, setStreamUri] = useState('./storage/samples/weld_loop.mp4')

  const [termZone, setTermZone] = useState('')
  const [termCode, setTermCode] = useState('')
  const [qeEmails, setQeEmails] = useState('qe@forgesight.local')
  const [maintEmails, setMaintEmails] = useState('maint@forgesight.local')

  const [streamSearch, setStreamSearch] = useState('')
  const [streamStatusFilter, setStreamStatusFilter] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  const loadConfig = useCallback(async () => {
    try {
      const [sRows, tRows] = await Promise.all([api.streams(), api.terminals()])
      setStreams(sRows)
      setTerminals(tRows)
    } catch {
      /* handled by parent */
    }
  }, [])

  useEffect(() => {
    void loadConfig()
  }, [loadConfig])

  async function handleCreateAsset(e: FormEvent) {
    e.preventDefault()
    setError('')
    setNotice('')
    try {
      await api.createAsset({
        external_id: extId.trim(),
        name: assetName.trim(),
        asset_type: assetType,
        parent_external_id: parentExtId.trim() || null,
        manufacturing_stage: stage,
      } as never)
      setNotice(`Registered ${assetType} ${extId.trim()}.`)
      setExtId('')
      setAssetName('')
      await onRefreshWorkspace()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Asset registration failed')
    }
  }

  async function handleCreateStream(e: FormEvent) {
    e.preventDefault()
    setError('')
    setNotice('')
    try {
      await api.createStream({
        machine_external_id: streamMachine,
        name: streamName.trim(),
        protocol: streamProtocol,
        stream_uri: streamUri.trim(),
        target_fps: 2.0,
      })
      setNotice(`Onboarded camera stream ${streamName.trim()}.`)
      setStreamName('')
      await loadConfig()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Stream onboarding failed')
    }
  }

  async function handleCreateTerminal(e: FormEvent) {
    e.preventDefault()
    setError('')
    setNotice('')
    try {
      await api.createTerminal({
        zone_external_id: termZone,
        terminal_code: termCode.trim(),
        qe_emails: qeEmails.split(',').map(x => x.trim()).filter(Boolean),
        maint_emails: maintEmails.split(',').map(x => x.trim()).filter(Boolean),
      })
      setNotice(`Bound Zone PA Terminal ${termCode.trim()} with shift email routing.`)
      setTermCode('')
      await loadConfig()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Terminal registration failed')
    }
  }

  const zones = assets.filter(a => a.asset_type === 'zone')
  const machines = assets.filter(a => a.asset_type === 'machine' || a.asset_type === 'workstation')
  const filteredStreams = useMemo(() => {
    const q = streamSearch.trim().toLowerCase()
    return streams.filter(s => {
      if (streamStatusFilter && s.status !== streamStatusFilter) return false
      if (q && !`${s.name} ${s.machine_external_id} ${s.protocol}`.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [streamSearch, streamStatusFilter, streams])

  return (
    <section className="workspace-stack">
      <div className="workspace-hero fs-card">
        <div>
          <span className="eyebrow">PLANT ADMIN CONSOLE</span>
          <h2>Plant Hierarchy, Live Streams, Zone Terminals &amp; Shift Alert Routing</h2>
          <p className="muted">
            Configure Plant &rarr; Line &rarr; Zone &rarr; Machine topology, onboard RTSP/Webcam/MP4 simulator
            feeds, and bind Zone PA terminals with Quality &amp; Maintenance shift emails.
          </p>
        </div>
      </div>

      {notice && <div className="inline-notice">{notice}</div>}
      {error && (
        <div className="inline-error" role="alert">
          {error}
        </div>
      )}

      <div className="split-grid-3">
        <form onSubmit={handleCreateAsset} className="fs-card stack-form">
          <div className="card-title-group">
            <Factory size={20} />
            <h3>1. Register Hierarchy Asset</h3>
          </div>
          <label htmlFor="pa-type">Asset Type</label>
          <select
            id="pa-type"
            value={assetType}
            onChange={e => setAssetType(e.target.value as 'plant' | 'line' | 'zone' | 'machine')}
          >
            <option value="plant">Plant</option>
            <option value="line">Production Line</option>
            <option value="zone">Shop-Floor Zone</option>
            <option value="machine">Machine / Station</option>
          </select>
          <label htmlFor="pa-id">External ID</label>
          <input id="pa-id" value={extId} onChange={e => setExtId(e.target.value)} placeholder="WELD-04" required />
          <label htmlFor="pa-name">Display Name</label>
          <input id="pa-name" value={assetName} onChange={e => setAssetName(e.target.value)} placeholder="Weld Cell 04" required />
          <label htmlFor="pa-parent">Parent External ID (optional)</label>
          <input id="pa-parent" value={parentExtId} onChange={e => setParentExtId(e.target.value)} placeholder="ZONE-WELD-02" />
          <label htmlFor="pa-stage">Manufacturing Stage</label>
          <select id="pa-stage" value={stage} onChange={e => setStage(e.target.value)}>
            <option value="stamping">Stamping / Forming</option>
            <option value="welding">Body-in-White Welding</option>
            <option value="cnc">CNC Machining</option>
            <option value="paint">Paint &amp; Coating</option>
            <option value="assembly">Assembly</option>
            <option value="eol">End-of-Line</option>
          </select>
          <button type="submit" className="button primary">
            Register Asset
          </button>
        </form>

        <form onSubmit={handleCreateStream} className="fs-card stack-form">
          <div className="card-title-group">
            <Camera size={20} />
            <h3>2. Onboard Camera Stream</h3>
          </div>
          <label htmlFor="st-mach">Target Machine</label>
          <select id="st-mach" value={streamMachine} onChange={e => setStreamMachine(e.target.value)} required>
            <option value="">Select machine…</option>
            {machines.map(m => (
              <option key={m.id} value={m.external_id}>
                {m.external_id}
              </option>
            ))}
          </select>
          <label htmlFor="st-name">Stream Name</label>
          <input id="st-name" value={streamName} onChange={e => setStreamName(e.target.value)} placeholder="Die Overhead Cam" required />
          <label htmlFor="st-proto">Protocol</label>
          <select
            id="st-proto"
            value={streamProtocol}
            onChange={e => setStreamProtocol(e.target.value as 'rtsp' | 'webcam' | 'mp4_simulator')}
          >
            <option value="mp4_simulator">Local MP4 Simulator</option>
            <option value="webcam">Local USB Webcam</option>
            <option value="rtsp">Industrial RTSP IP Camera</option>
          </select>
          <label htmlFor="st-uri">Stream URI</label>
          <input id="st-uri" value={streamUri} onChange={e => setStreamUri(e.target.value)} required />
          <button type="submit" className="button primary">
            Add Camera Stream
          </button>
        </form>

        <form onSubmit={handleCreateTerminal} className="fs-card stack-form">
          <div className="card-title-group">
            <Volume2 size={20} />
            <h3>3. Zone PA &amp; Shift Email Routing</h3>
          </div>
          <label htmlFor="tm-zone">Target Zone</label>
          <select id="tm-zone" value={termZone} onChange={e => setTermZone(e.target.value)} required>
            <option value="">Select zone…</option>
            {zones.map(z => (
              <option key={z.id} value={z.external_id}>
                {z.external_id}
              </option>
            ))}
          </select>
          <label htmlFor="tm-code">Terminal Code</label>
          <input id="tm-code" value={termCode} onChange={e => setTermCode(e.target.value)} placeholder="HMI-WELD-02" required />
          <label htmlFor="tm-qe">Shift Quality Engineer Emails</label>
          <input id="tm-qe" value={qeEmails} onChange={e => setQeEmails(e.target.value)} required />
          <label htmlFor="tm-me">Shift Maintenance Emails</label>
          <input id="tm-me" value={maintEmails} onChange={e => setMaintEmails(e.target.value)} required />
          <button type="submit" className="button primary">
            Bind Zone Terminal
          </button>
        </form>
      </div>

      <div className="split-grid-2">
        <div className="fs-card">
          <h3>Registered Camera Streams ({filteredStreams.length})</h3>
          <FilterBar
            searchValue={streamSearch}
            onSearchChange={setStreamSearch}
            searchLabel="Filter Streams"
            searchPlaceholder="Search stream or machine…"
            selects={[
              {
                id: 'pa-stream-status',
                label: 'Status',
                value: streamStatusFilter,
                onChange: setStreamStatusFilter,
                options: [
                  { value: '', label: 'All Statuses' },
                  { value: 'live', label: 'Live' },
                  { value: 'paused', label: 'Paused' },
                  { value: 'degraded', label: 'Degraded' },
                ],
              },
            ]}
            onReset={() => {
              setStreamSearch('')
              setStreamStatusFilter('')
            }}
          />
          {filteredStreams.map(s => (
            <div key={s.id} className="alert-row-card">
              <div>
                <strong>
                  {s.name} ({s.machine_external_id})
                </strong>
                <div className="meta-label">
                  {s.protocol} • {s.stream_uri_redacted} • {s.status}
                </div>
              </div>
              <div className="inline-actions">
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true)
                    setError('')
                    setNotice('')
                    try {
                      const nextStatus = s.status === 'paused' ? 'live' : 'paused'
                      await api.updateStream(s.id, { status: nextStatus })
                      setNotice(`Stream ${s.name} marked ${nextStatus}.`)
                      await loadConfig()
                    } catch (cause) {
                      setError(cause instanceof Error ? cause.message : 'Stream status update failed')
                    } finally {
                      setBusy(false)
                    }
                  }}
                >
                  {s.status === 'paused' ? 'Resume' : 'Pause'}
                </button>
                <button
                  type="button"
                  className="button secondary"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true)
                    setError('')
                    setNotice('')
                    try {
                      await api.probeStream(s.id)
                      setNotice(`Stream ${s.name} probe OK.`)
                      await loadConfig()
                    } catch (cause) {
                      setError(cause instanceof Error ? cause.message : 'Stream probe failed')
                    } finally {
                      setBusy(false)
                    }
                  }}
                >
                  Probe Stream
                </button>
              </div>
            </div>
          ))}
        </div>

        <div className="fs-card">
          <h3>Zone PA Terminals &amp; Alert Routing ({terminals.length})</h3>
          {terminals.map(t => (
            <div key={t.id} className="alert-row-card">
              <div>
                <strong>
                  {t.terminal_code} ({t.zone_external_id})
                </strong>
                <div className="meta-label">
                  QE: {t.qe_emails.join(', ')} | Maint: {t.maint_emails.join(', ')}
                </div>
              </div>
              <button
                type="button"
                className="button secondary"
                disabled={busy}
                onClick={async () => {
                  setBusy(true)
                  setError('')
                  setNotice('')
                  try {
                    await api.testTerminalPa(t.id)
                    setNotice(`Dispatched PA verification chime to ${t.zone_external_id}.`)
                  } catch (cause) {
                    setError(cause instanceof Error ? cause.message : 'PA terminal test failed')
                  } finally {
                    setBusy(false)
                  }
                }}
              >
                Test PA Chime
              </button>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}
