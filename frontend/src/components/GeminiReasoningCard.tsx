import { AlertTriangle, Cpu, ShieldAlert } from 'lucide-react'
import type { GeminiAnalysisRecord } from '../types'

export function GeminiReasoningCard({
  analysis,
  onSeekTimestamp,
}: {
  analysis: GeminiAnalysisRecord | null
  onSeekTimestamp?: (ms: number) => void
}) {
  if (!analysis) {
    return (
      <div className="fs-card">
        <h3>Stage 2 Gemini Multimodal Reasoning</h3>
        <p className="muted">
          No Gemini diagnostic record is attached to this inspection yet. Upload a high-resolution photo,
          video clip, or run a live stream trigger to generate structured VLM evidence.
        </p>
      </div>
    )
  }

  const boxes = analysis.visual_citations.bounding_boxes ?? []
  const timestamps = analysis.visual_citations.video_timestamps ?? []

  return (
    <div className="fs-card gemini-card">
      <div className="card-header-row">
        <div className="card-title-group">
          <Cpu size={20} />
          <h3>Gemini Multimodal Reasoning</h3>
        </div>
        <span className={`severity-pill sev-${analysis.severity.toLowerCase()}`}>
          {analysis.severity}
        </span>
      </div>

      <div className="advisory-epistemic-banner">
        <ShieldAlert size={18} />
        <span>
          <strong>ADVISORY / UNCONFIRMED (AI-03):</strong> Visual &amp; telemetry synthesis does not establish
          physical root cause. Human Quality Engineer verification is mandatory.
        </span>
      </div>

      <div className="gemini-meta-grid">
        <div>
          <span className="meta-label">Category</span>
          <strong>{analysis.defect_category.replaceAll('_', ' ')}</strong>
        </div>
        <div>
          <span className="meta-label">Confidence</span>
          <strong>{(analysis.confidence_score * 100).toFixed(1)}%</strong>
        </div>
        <div>
          <span className="meta-label">Model / Status</span>
          <strong>
            {analysis.gemini_model} ({analysis.status})
          </strong>
        </div>
        <div>
          <span className="meta-label">Latency</span>
          <strong>{analysis.latency_ms.toFixed(0)} ms</strong>
        </div>
      </div>

      <div className="gemini-section">
        <h4>Visual Evidence Summary</h4>
        <p>{analysis.visual_evidence_summary}</p>
      </div>

      {boxes.length > 0 && (
        <div className="gemini-section">
          <h4>Bounding-Box Citations (0–1000 Normalized)</h4>
          <div className="chip-row">
            {boxes.map((box, idx) => (
              <span key={idx} className="meta-chip">
                {box.label} [{box.ymin}, {box.xmin}, {box.ymax}, {box.xmax}]
              </span>
            ))}
          </div>
        </div>
      )}

      {timestamps.length > 0 && (
        <div className="gemini-section">
          <h4>Video Timestamp Citations</h4>
          <div className="chip-row">
            {timestamps.map((ts, idx) => (
              <button
                key={idx}
                type="button"
                className="meta-chip interactive"
                onClick={() => onSeekTimestamp?.(ts.start_ms)}
              >
                {(ts.start_ms / 1000).toFixed(1)}s–{(ts.end_ms / 1000).toFixed(1)}s: {ts.observation}
              </button>
            ))}
          </div>
        </div>
      )}

      {analysis.advisory_hypotheses.length > 0 && (
        <div className="gemini-section">
          <h4>Advisory Root-Cause Hypotheses (Unconfirmed)</h4>
          <ul className="advisory-list">
            {analysis.advisory_hypotheses.map((item, idx) => (
              <li key={idx}>
                <AlertTriangle size={16} />
                <span>{item.hypothesis}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {analysis.containment_actions.length > 0 && (
        <div className="gemini-section">
          <h4>Recommended Containment Steps</h4>
          <ol className="containment-list">
            {analysis.containment_actions.map((step, idx) => (
              <li key={idx}>{step}</li>
            ))}
          </ol>
        </div>
      )}
    </div>
  )
}
