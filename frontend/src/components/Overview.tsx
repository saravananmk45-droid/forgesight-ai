import { Activity, ArrowUpRight, Boxes, Clock3, Factory, FileImage, Plus, Radio, ShieldCheck, Sparkles, TriangleAlert } from 'lucide-react'
import type { Asset, Inspection, InspectionSummary, ModelStatus, ServiceHealth } from '../types'
import { EmptyState, InspectionTable, Metric, ReadinessRow } from './Common'

export function Overview({
  inspections,
  assets,
  assetsAvailable,
  model,
  summary,
  health,
  onNew,
  onSelect,
}: {
  inspections: Inspection[]
  assets: Asset[]
  assetsAvailable: boolean | null
  model: ModelStatus | null
  summary: InspectionSummary | null
  health: ServiceHealth | null
  onNew: () => void
  onSelect: (row: Inspection) => void
}) {
  return (
    <>
      <div className="welcome-row">
        <div>
          <span className="eyebrow">
            {new Intl.DateTimeFormat(undefined, {
              weekday: 'long',
              month: 'long',
              day: 'numeric',
              year: 'numeric',
            })
              .format(new Date())
              .toUpperCase()}
          </span>
          <h1>Quality overview</h1>
          <p>Here’s the latest activity from this workspace.</p>
        </div>
        <button className="button primary" onClick={onNew}>
          <Plus size={17} />
          New inspection
        </button>
      </div>
      <div className="prototype-banner">
        <div className="banner-icon">
          <Sparkles size={19} />
        </div>
        <div>
          <strong>Build your visual baseline</strong>
          <p>
            Register a workstation, then train and approve a fixed-view model with authorized normal images to enable
            advisory comparisons.
          </p>
        </div>
        <span className="beta-tag">LOCAL PLATFORM</span>
      </div>
      <div className="metric-grid">
        <Metric label="INSPECTIONS" value={summary?.total ?? '—'} icon={<FileImage size={18} />} accent="teal" foot="Persisted observations" />
        <Metric label="NEEDS REVIEW" value={summary?.needs_review ?? '—'} icon={<TriangleAlert size={18} />} accent="amber" foot="Includes unassessed results" />
        <Metric
          label="WORKSTATIONS"
          value={assetsAvailable ? assets.length : '—'}
          icon={<Factory size={18} />}
          accent="blue"
          foot={assetsAvailable ? 'Registered in this tenant' : 'Registry unavailable'}
        />
        <Metric
          label="MODEL STATUS"
          value={model === null ? '—' : model.available ? 'Active' : 'Not set'}
          icon={<Activity size={18} />}
          accent={model?.available ? 'green' : 'slate'}
          foot={model?.metadata?.model_version ?? (model ? 'No compatible baseline' : 'Service unavailable')}
        />
      </div>
      <div className="overview-grid">
        <section className="surface recent-panel">
          <div className="section-heading">
            <div>
              <h2>Recent inspection activity</h2>
              <span className="subtle">Latest observations</span>
            </div>
            <button className="text-button" onClick={onNew}>
              Add evidence <ArrowUpRight size={15} />
            </button>
          </div>
          {inspections.length ? (
            <InspectionTable rows={inspections.slice(0, 5)} onSelect={onSelect} compact />
          ) : (
            <EmptyState
              title="No inspection evidence yet"
              text="Register a workstation and upload authorized inspection evidence to begin."
              icon={<FileImage size={21} />}
            />
          )}
        </section>
        <section className="surface readiness-panel">
          <div className="section-heading">
            <div>
              <h2>System readiness</h2>
              <span className="subtle">{health?.environment ?? 'Environment unavailable'}</span>
            </div>
            <span className={health?.status === 'ok' ? 'ready-badge' : 'ready-badge unavailable'}>
              <span className="status-dot" />
              {health?.status === 'ok' ? 'Reachable' : 'Unavailable'}
            </span>
          </div>
          <ReadinessRow icon={<Radio size={17} />} label="API service" status={health?.status === 'ok' ? 'Reachable' : 'Unavailable'} good={health?.status === 'ok'} />
          <ReadinessRow
            icon={<Boxes size={17} />}
            label="Asset registry"
            status={assetsAvailable === null ? 'Loading' : assetsAvailable ? `${assets.length} workstations` : 'Unavailable'}
            good={assetsAvailable === true && assets.length > 0}
          />
          <ReadinessRow
            icon={<Sparkles size={17} />}
            label="Visual baseline"
            status={model === null ? 'Unavailable' : model.available ? (model.metadata?.model_version ?? 'Active') : 'Not configured'}
            good={Boolean(model?.available)}
          />
          <div className="readiness-note">
            <ShieldCheck size={16} />
            <p>Inspection results are advisory and do not replace required quality checks.</p>
          </div>
        </section>
      </div>
      <div className="footnote">
        <Clock3 size={14} />
        <span>Inspection outcomes remain advisory and do not control machines or replace required checks.</span>
      </div>
    </>
  )
}
