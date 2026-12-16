import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react'

export function ToastBanner({
  tone = 'info',
  message,
  onDismiss,
}: {
  tone?: 'success' | 'error' | 'info'
  message: string
  onDismiss?: () => void
}) {
  if (!message) return null

  const icon =
    tone === 'error' ? (
      <AlertCircle size={18} />
    ) : tone === 'success' ? (
      <CheckCircle2 size={18} />
    ) : (
      <Info size={18} />
    )

  const className =
    tone === 'error' ? 'toast error-toast' : tone === 'success' ? 'toast success-toast' : 'toast'

  return (
    <div className={className} role={tone === 'error' ? 'alert' : 'status'}>
      {icon}
      <span>{message}</span>
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss message">
          <X size={16} />
        </button>
      )}
    </div>
  )
}
