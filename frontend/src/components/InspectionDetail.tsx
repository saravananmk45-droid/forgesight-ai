import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Sparkles, X } from 'lucide-react'
import { api } from '../api'
import type {
  Inspection,
  ProcessMeasurement,
  ProcessMeasurementAssociation,
  ReviewRecord,
} from '../types'
import { formatDate, statusLabel } from '../utils/format'
import { StatusBadge } from './Common'

function DetailValue({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="detail-value">
      <span>{label}</span>
      <strong className={mono ? 'mono' : ''}>{value}</strong>
    </div>
  )
}

function ProcessContext({
  inspectionId,
  measurements,
  associations,
  loading,
  busy,
  error,
  onAction,
  onRefresh,
}: {
  inspectionId: string
  measurements: ProcessMeasurement[]
  associations: ProcessMeasurementAssociation[]
  loading: boolean
  busy: boolean
  error: string
  onAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
  onRefresh: () => Promise<void>
}) {
  const [pendingAction, setPendingAction] = useState<{ type: 'link' | 'retract'; targetId: string } | null>(null)
  const [associationReason, setAssociationReason] = useState('')
  const [actionNotice, setActionNotice] = useState('')

  async function submitAssociationAction(event: FormEvent) {
    event.preventDefault()
    if (!pendingAction || associationReason.trim().length < 5) return
    const succeeded = await onAction(pendingAction.type, pendingAction.targetId, associationReason.trim())
    if (succeeded) {
      setActionNotice(
        pendingAction.type === 'link'
          ? 'Operator assertion recorded.'
          : 'Association retracted and retained in history.',
      )
      setPendingAction(null)
      setAssociationReason('')
    }
  }

  return (
    <section className="detail-section process-context" aria-labelledby="process-context-title">
      <h3 id="process-context-title">Recent process readings</h3>
      <p className="process-context-note">
        Asset-level context only. Readings have not been matched to this product, batch, or inspection time window.
      </p>
      <p className="process-context-note">
        Linking requires an operator assertion and rationale. It records context only; it does not validate or score the
        reading.
      </p>
      {loading ? (
        <div className="process-context-state" role="status">
          Loading process readings…
        </div>
      ) : error ? (
        <div className="process-context-state process-context-error" role="alert">
          <span>Process context unavailable: {error}</span>
          <button className="button outline" disabled={busy || loading} onClick={() => void onRefresh()}>
            Retry
          </button>
        </div>
      ) : measurements.length === 0 ? (
        <div className="process-context-state">No process readings are recorded for this workstation.</div>
      ) : (
        <div className="measurement-table-wrap" role="region" aria-label="Process readings table" tabIndex={0}>
          <table className="measurement-table">
            <thead>
              <tr>
                <th>Parameter</th>
                <th>Reading</th>
                <th>Source time</th>
                <th>Source</th>
                <th>Source flag</th>
                <th>Inspection link</th>
              </tr>
            </thead>
            <tbody>
              {measurements.map(item => (
                <tr key={item.id}>
                  <th scope="row">{item.parameter}</th>
                  <td>
                    <strong>{item.value}</strong> {item.unit}
                  </td>
                  <td>
                    <time dateTime={item.observed_at}>{item.observed_at}</time>
                  </td>
                  <td>
                    <strong>{item.source_system}</strong>
                    <small>{item.source_id}</small>
                  </td>
                  <td>
                    <span className="measurement-quality">{statusLabel(item.quality_flag)}</span>
                    {item.arrival_status === 'late_arrival' && (
                      <small className="measurement-late">Late arrival</small>
                    )}
                  </td>
                  <td>
                    {(() => {
                      const link = associations.find(entry => entry.measurement.id === item.id)
                      if (!link) {
                        return (
                          <button
                            className="button outline association-button"
                            disabled={busy}
                            onClick={() => {
                              setActionNotice('')
                              setAssociationReason('')
                              setPendingAction({ type: 'link', targetId: item.id })
                            }}
                          >
                            Link to inspection
                          </button>
                        )
                      }
                      return (
                        <div className="association-cell">
                          <span className={`association-state ${link.status}`}>
                            {link.status === 'active' ? 'Operator asserted' : 'Retracted'}
                          </span>
                          {link.status === 'active' && (
                            <button
                              className="button outline association-button"
                              disabled={busy}
                              onClick={() => {
                                setActionNotice('')
                                setAssociationReason('')
                                setPendingAction({ type: 'retract', targetId: link.id })
                              }}
                            >
                              Retract
                            </button>
                          )}
                        </div>
                      )
                    })()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="measurement-assessment" aria-label="Measurement validation status">
            <span>Unit: unverified</span>
            <span>Clock: not assessed</span>
            <span>Range: not assessed</span>
            <span>Engineering assessment: not assessed</span>
          </div>
        </div>
      )}
      {!loading && !error && associations.length > 0 && (
        <div className="association-history">
          <h4>Inspection association history</h4>
          {associations.map(link => (
            <article className="association-record" key={link.id}>
              <div>
                <strong>{link.measurement.parameter}</strong>
                <span className={`association-state ${link.status}`}>
                  {link.status === 'active' ? 'Operator asserted' : 'Retracted'}
                </span>
              </div>
              <p>
                Basis: operator assertion · Recorded by {link.actor} · {formatDate(link.created_at)}
              </p>
              <p>Reason: {link.reason}</p>
              {link.status === 'retracted' && (
                <p>
                  Retraction: {link.retracted_reason} · {link.retracted_by ? `by ${link.retracted_by}` : ''}
                </p>
              )}
            </article>
          ))}
        </div>
      )}
      {pendingAction && (
        <form className="association-editor" onSubmit={submitAssociationAction}>
          <label htmlFor={`association-reason-${inspectionId}`}>
            {pendingAction.type === 'link'
              ? 'Why does this reading relate to this inspection?'
              : 'Why is this association being retracted?'}
          </label>
          <textarea
            id={`association-reason-${inspectionId}`}
            value={associationReason}
            onChange={event => setAssociationReason(event.target.value)}
            minLength={5}
            maxLength={1000}
            required
            rows={2}
          />
          <div>
            <button className="button primary" disabled={busy || associationReason.trim().length < 5}>
              {busy
                ? 'Saving…'
                : pendingAction.type === 'link'
                  ? 'Record operator assertion'
                  : 'Record retraction'}
            </button>
            <button
              className="button secondary"
              type="button"
              disabled={busy}
              onClick={() => setPendingAction(null)}
            >
              Cancel
            </button>
          </div>
        </form>
      )}
      {actionNotice && (
        <p className="association-notice" role="status">
          {actionNotice}
        </p>
      )}
    </section>
  )
}

export function InspectionDetail({
  row,
  busy,
  reviews,
  processMeasurements,
  processAssociations,
  measurementsLoading,
  measurementsError,
  onRefreshProcessContext,
  onMeasurementAssociationAction,
  onReview,
  onClose,
}: {
  row: Inspection
  busy: boolean
  reviews: ReviewRecord[]
  processMeasurements: ProcessMeasurement[]
  processAssociations: ProcessMeasurementAssociation[]
  measurementsLoading: boolean
  measurementsError: string
  onRefreshProcessContext: () => Promise<void>
  onMeasurementAssociationAction: (action: 'link' | 'retract', targetId: string, reason: string) => Promise<boolean>
  onReview: (row: Inspection, disposition: string, reason: string) => Promise<void>
  onClose: () => void
}) {
  const [reason, setReason] = useState('Reviewed in ForgeSight workspace')
  const dialogRef = useRef<HTMLElement>(null)

  useEffect(() => {
    const dialog = dialogRef.current
    const previouslyFocused =
      document.activeElement instanceof HTMLElement ? document.activeElement : null
    const closeButton = dialog?.querySelector<HTMLButtonElement>('.drawer-head button')
    closeButton?.focus()

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key !== 'Tab' || !dialog) return
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(
          'a[href],button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),[tabindex]:not([tabindex="-1"])',
        ),
      ).filter(element => element.getAttribute('aria-hidden') !== 'true' && element.getClientRects().length > 0)
      if (!focusable.length) {
        event.preventDefault()
        dialog.focus()
        return
      }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        last?.focus()
      } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
        event.preventDefault()
        first?.focus()
      }
    }

    dialog?.addEventListener('keydown', handleKeyDown)
    return () => {
      dialog?.removeEventListener('keydown', handleKeyDown)
      if (previouslyFocused?.isConnected) previouslyFocused.focus()
    }
  }, [onClose])

  return (
    <div className="detail-backdrop" role="presentation" onClick={onClose}>
      <aside
        ref={dialogRef}
        tabIndex={-1}
        className="detail-drawer"
        role="dialog"
        aria-modal="true"
        aria-label="Inspection details"
        onClick={event => event.stopPropagation()}
      >
        <div className="drawer-head">
          <div>
            <span className="eyebrow">INSPECTION RECORD</span>
            <h2>{row.source_id}</h2>
          </div>
          <button className="icon-button" aria-label="Close details" onClick={onClose}>
            <X size={18} />
          </button>
        </div>
        <div className="drawer-scroll">
          <div className="inspection-image">
            <img src={api.imageUrl(row.id)} alt={`Inspection evidence for ${row.source_id}`} />
            <span className="image-size">
              {row.image_width} × {row.image_height}
            </span>
          </div>
          <div className="detail-status-line">
            <StatusBadge status={row.status} />
            <span>{formatDate(row.created_at)}</span>
          </div>
          <div className="detail-section">
            <h3>Model assessment</h3>
            <div className="assessment-card">
              <div className="assessment-heading">
                <span className="assessment-symbol">
                  <Sparkles size={16} />
                </span>
                <strong>
                  {row.prediction?.status === 'not_evaluated'
                    ? 'Not evaluated'
                    : row.prediction?.status === 'inference_error'
                      ? 'Assessment unavailable'
                      : row.prediction?.status === 'anomaly_review'
                        ? 'Pattern deviation flagged'
                        : row.prediction?.status === 'normal_pattern_review'
                          ? 'Within baseline pattern'
                          : 'Assessment unavailable'}
                </strong>
              </div>
              {row.prediction?.score !== null && row.prediction?.score !== undefined && (
                <div className="score-row">
                  <span>Deviation score</span>
                  <strong>{(row.prediction.score * 100).toFixed(1)}%</strong>
                </div>
              )}
              <p>{row.prediction?.limitation ?? 'No model assessment is available. Follow the approved inspection plan.'}</p>
              {row.prediction?.model_version && (
                <small>
                  Model · {row.prediction.model_version}
                  {row.prediction.latency_ms !== null ? ` · ${row.prediction.latency_ms} ms` : ''}
                </small>
              )}
            </div>
          </div>
          {!!row.prediction?.evidence?.length && (
            <div className="detail-section">
              <h3>Highest deviation regions</h3>
              <div className="evidence-list">
                {row.prediction.evidence.map((item, index) => (
                  <div className="evidence-item" key={`${item.x}-${item.y}`}>
                    <span>Region {index + 1}</span>
                    <span>
                      {item.x}, {item.y} · {item.width}×{item.height}
                    </span>
                    <strong>{(item.score * 100).toFixed(1)}%</strong>
                  </div>
                ))}
              </div>
              <p className="microcopy">
                Coordinates refer to the model’s 64 × 64 resized input. They are not calibrated defect boundaries.
              </p>
            </div>
          )}
          <div className="detail-section">
            <h3>Production context</h3>
            <DetailValue label="Workstation" value={row.asset_external_id} />
            <DetailValue label="Product code" value={row.product_code} />
            <DetailValue label="Batch / lot" value={row.batch_id} />
            <DetailValue label="Image SHA-256" value={row.image_sha256} mono />
          </div>
          <ProcessContext
            inspectionId={row.id}
            measurements={processMeasurements}
            associations={processAssociations}
            loading={measurementsLoading}
            busy={busy}
            error={measurementsError}
            onRefresh={onRefreshProcessContext}
            onAction={onMeasurementAssociationAction}
          />
          {reviews.length > 0 && (
            <div className="detail-section association-history">
              <h4>Recorded human reviews</h4>
              {reviews.map(review => (
                <article className="association-record" key={review.id}>
                  <div>
                    <strong>{statusLabel(review.disposition)}</strong>
                    <span className="association-state">{review.reviewer}</span>
                  </div>
                  <p>
                    {review.reason} · {formatDate(review.created_at)}
                  </p>
                </article>
              ))}
            </div>
          )}
          <div className="detail-section review-section">
            <h3>Record a human review</h3>
            <label htmlFor="review-reason">Review note</label>
            <textarea
              id="review-reason"
              value={reason}
              onChange={event => setReason(event.target.value)}
              rows={2}
              minLength={3}
            />
            <div className="review-actions review-actions-4">
              <button
                className="button secondary"
                disabled={busy || reason.trim().length < 3}
                onClick={() => onReview(row, 'inconclusive', reason)}
              >
                Inconclusive
              </button>
              <button
                className="button outline"
                disabled={busy || reason.trim().length < 3}
                onClick={() => onReview(row, 'false_positive', reason)}
              >
                False positive
              </button>
              <button
                className="button outline"
                disabled={busy || reason.trim().length < 3}
                onClick={() => onReview(row, 'escalation_requested', reason)}
              >
                Escalate
              </button>
              <button
                className="button review-primary"
                disabled={busy || reason.trim().length < 3}
                onClick={() => onReview(row, 'confirmed_defect', reason)}
              >
                Flag defect
              </button>
            </div>
            <p>These labels are reviewer feedback, not a production disposition.</p>
          </div>
        </div>
      </aside>
    </div>
  )
}
