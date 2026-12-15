import { useCallback, useEffect, useRef, useState } from 'react'
import type { ZoneWsAlertPayload } from '../types'

export function speakStopAnnouncement(text: string): boolean {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    return false
  }
  try {
    window.speechSynthesis.cancel()
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.rate = 0.95
    utterance.pitch = 1.0
    utterance.volume = 1.0
    window.speechSynthesis.speak(utterance)
    return true
  } catch {
    return false
  }
}

export function useZoneAlerts(zoneId: string | null, enabled: boolean) {
  const [activeAlert, setActiveAlert] = useState<ZoneWsAlertPayload | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [ttsSpoken, setTtsSpoken] = useState(false)
  const reconnectTimer = useRef<number | null>(null)

  const dismissLocalAlert = useCallback(() => {
    setActiveAlert(null)
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
  }, [])

  const triggerManualTestAlert = useCallback((payload: ZoneWsAlertPayload) => {
    setActiveAlert(payload)
    setTtsSpoken(speakStopAnnouncement(payload.tts_announcement))
  }, [])

  useEffect(() => {
    if (!enabled || !zoneId) return

    let disposed = false
    let ws: WebSocket | null = null

    const connect = () => {
      if (disposed) return
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/zones/${encodeURIComponent(zoneId)}/alerts`
      try {
        ws = new WebSocket(wsUrl)
      } catch {
        setWsConnected(false)
        return
      }

      ws.onopen = () => {
        if (!disposed) setWsConnected(true)
      }

      ws.onmessage = event => {
        try {
          const data = JSON.parse(String(event.data)) as ZoneWsAlertPayload & { type?: string }
          if (data.type === 'ping') {
            ws?.send('ping')
            return
          }
          if (data.event_type === 'CRITICAL_STOP_ALERT' || data.event_type === 'PA_TEST_CHIME') {
            setActiveAlert(data)
            setTtsSpoken(speakStopAnnouncement(data.tts_announcement))
          }
        } catch {
          /* ignore non-JSON heartbeat */
        }
      }

      ws.onclose = () => {
        if (disposed) return
        setWsConnected(false)
        reconnectTimer.current = window.setTimeout(connect, 3000)
      }

      ws.onerror = () => {
        ws?.close()
      }
    }

    connect()
    return () => {
      disposed = true
      if (reconnectTimer.current !== null) {
        window.clearTimeout(reconnectTimer.current)
      }
      ws?.close()
    }
  }, [enabled, zoneId])

  return {
    activeAlert,
    wsConnected,
    ttsSpoken,
    dismissLocalAlert,
    triggerManualTestAlert,
  }
}
