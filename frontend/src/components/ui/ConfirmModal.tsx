import { useEffect } from 'react'
import { AlertTriangle, X } from 'lucide-react'
import { ActionButton } from './ActionButton'

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  tone = 'primary',
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean
  title: string
  description: string
  confirmLabel?: string
  cancelLabel?: string
  tone?: 'primary' | 'danger'
  busy?: boolean
  onConfirm: () => void | Promise<void>
  onCancel: () => void
}) {
  useEffect(() => {
    if (!open) return
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !busy) {
        onCancel()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [busy, onCancel, open])

  if (!open) return null

  return (
    <div className="fs-modal-backdrop" role="presentation">
      <section
        className="fs-modal-panel stack-form"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-modal-title"
      >
        <div className="panel-head">
          <div className="inline-actions">
            <AlertTriangle size={20} />
            <h3 id="confirm-modal-title">{title}</h3>
          </div>
          <ActionButton variant="ghost" aria-label="Close modal" disabled={busy} onClick={onCancel}>
            <X size={18} />
          </ActionButton>
        </div>
        <p className="muted-copy">{description}</p>
        <div className="inline-actions" style={{ justifyContent: 'flex-end' }}>
          <ActionButton variant="secondary" disabled={busy} onClick={onCancel}>
            {cancelLabel}
          </ActionButton>
          <ActionButton
            variant={tone === 'danger' ? 'danger' : 'primary'}
            disabled={busy}
            onClick={() => void onConfirm()}
          >
            {confirmLabel}
          </ActionButton>
        </div>
      </section>
    </div>
  )
}
