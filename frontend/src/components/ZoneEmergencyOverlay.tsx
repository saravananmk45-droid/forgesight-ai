import { AlertOctagon, CheckCircle2, Volume2, X } from 'lucide-react'
import { useState } from 'react'
import { speakStopAnnouncement } from '../hooks/useZoneAlerts'
import type { ZoneWsAlertPayload } from '../types'

export function ZoneEmergencyOverlay({
  alert,
  ttsSpoken,
  onAcknowledge,
  onDismissTest,
}: {
  alert: ZoneWsAlertPayload
  ttsSpoken: boolean
  onAcknowledge: (alertId: string) => Promise<void>
  onDismissTest: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const isCritical = alert.severity === 'CRITICAL_STOP'

  async function handleConfirmStop() {
    if (!alert.alert_id) {
      onDismissTest()
      return
    }
    setBusy(true)
    setError('')
    try {
      await onAcknowledge(alert.alert_id)
      onDismissTest()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Acknowledgement failed')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      className={isCritical ? 'zone-emergency-backdrop critical' : 'zone-emergency-backdrop info'}
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="zone-emergency-title"
    >
      <div className="zone-emergency-card">
        <div className="zone-emergency-header">
          <div className="zone-emergency-badge">
            <AlertOctagon size={28} />
            <span>{isCritical ? 'CRITICAL_STOP CONTAINMENT' : 'ZONE PA TEST ANNOUNCEMENT'}</span>
          </div>
          {!isCritical && (
            <button type="button" className="icon-button" onClick={onDismissTest} aria-label="Close test alert">
              <X size={20} />
            </button>
          )}
        </div>

        <h1 id="zone-emergency-title" className="zone-emergency-title">
          {alert.machine_id
            ? `STOP MACHINE ${alert.machine_id} IMMEDIATELY`
            : `ZONE ${alert.zone_id} PA AUDIO CHECK`}
        </h1>

        <p className="zone-emergency-subtitle">
          Zone: <strong>{alert.zone_id}</strong>
          {alert.defect_category ? ` • Category: ${alert.defect_category.replaceAll('_', ' ')}` : ''}
        </p>

        <div className="zone-tts-transcript" aria-live="assertive">
          <Volume2 size={22} />
          <div>
            <strong>Automated Voice Announcement ({ttsSpoken ? 'Audio Active' : 'Visual Caption'}):</strong>
            <p>{alert.tts_announcement}</p>
          </div>
        </div>

        {alert.advisory_summary && (
          <div className="zone-advisory-box">
            <strong>Gemini Diagnostic Summary (Advisory — Awaiting QE Verification):</strong>
            <p>{alert.advisory_summary}</p>
          </div>
        )}

        {error && (
          <div className="inline-error" role="alert">
            {error}
          </div>
        )}

        <div className="zone-emergency-actions">
          <button
            type="button"
            className="button secondary large"
            onClick={() => speakStopAnnouncement(alert.tts_announcement)}
          >
            <Volume2 size={18} />
            Replay Voice Alert
          </button>
          <button
            type="button"
            className="button confirm-stop large"
            disabled={busy}
            onClick={() => void handleConfirmStop()}
          >
            <CheckCircle2 size={20} />
            {busy
              ? 'Recording Machine Stop…'
              : alert.alert_id
                ? `Acknowledge & Confirm Machine ${alert.machine_id ?? ''} Stopped`
                : 'Dismiss PA Test'}
          </button>
        </div>
      </div>
    </div>
  )
}
