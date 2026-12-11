import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, Bell, Check, ClipboardList, Plus } from 'lucide-react'
import { api } from '../api'
import type { NotificationRecord, WorkflowDef, WorkflowExecutionRecord } from '../types'
import { formatDate } from '../utils/format'
import { EmptyState, StatusBadge } from '../components/Common'

export function WorkflowsView({
  canWrite,
  onNotice,
  onError,
}: {
  canWrite: boolean
  onNotice: (message: string) => void
  onError: (message: string) => void
}) {
  const [workflows, setWorkflows] = useState<WorkflowDef[]>([])
  const [executions, setExecutions] = useState<WorkflowExecutionRecord[]>([])
  const [notifications, setNotifications] = useState<NotificationRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const [title, setTitle] = useState('')
  const [targetType, setTargetType] = useState('inspection')
  const [targetId, setTargetId] = useState('')
  const [priority, setPriority] = useState<'low' | 'medium' | 'high' | 'critical'>('high')
  const [assignee, setAssignee] = useState('')
  const [workflowId, setWorkflowId] = useState('')

  const refresh = useCallback(async () => {
    setLoading(true)
    setLoadError('')
    try {
      const [wfDefs, execList, noteList] = await Promise.all([
        api.workflows(),
        api.workflowExecutions(),
        api.notifications(),
      ])
      setWorkflows(wfDefs)
      setExecutions(execList)
      setNotifications(noteList)
    } catch (cause) {
      setLoadError(cause instanceof Error ? cause.message : 'Could not load workflows or notifications')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  async function submitExecution(event: FormEvent) {
    event.preventDefault()
    onError('')
    try {
      await api.createWorkflowExecution({
        workflow_id: workflowId || null,
        target_type: targetType,
        target_id: targetId,
        title,
        priority,
        assignee_username: assignee.trim() || null,
      })
      setTitle('')
      setTargetId('')
      setAssignee('')
      onNotice('Investigation / workflow execution opened.')
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not open workflow')
    }
  }

  async function transition(execId: string, targetStatus: string) {
    onError('')
    try {
      await api.transitionWorkflowExecution(execId, {
        target_status: targetStatus,
        reason: `Transitioned to ${targetStatus} in QA workspace`,
      })
      onNotice(`Workflow transitioned to ${targetStatus}.`)
      await refresh()
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Workflow transition failed')
    }
  }

  async function acknowledge(noteId: string) {
    onError('')
    try {
      await api.acknowledgeNotification(noteId)
      onNotice('Notification acknowledged.')
      setNotifications(await api.notifications())
    } catch (cause) {
      onError(cause instanceof Error ? cause.message : 'Could not acknowledge alert')
    }
  }

  return (
    <section>
      <div className="page-heading">
        <div>
          <span className="eyebrow">ESCALATIONS & ALERTS</span>
          <h1>Workflows & Notifications</h1>
          <p>Manage quality investigations, CAPA escalations, and live delivery acknowledgments.</p>
        </div>
      </div>

      {loadError && (
        <div className="toast error-toast" role="alert">
          <AlertCircle size={16} />
          {loadError}
        </div>
      )}

      {loading ? (
        <div className="screen-loading">
          <span className="spinner" />
          Loading workflows…
        </div>
      ) : (
        <div className="assets-layout">
          <form className="surface asset-form" onSubmit={submitExecution}>
            <div className="form-icon">
              <ClipboardList size={19} />
            </div>
            <h2>Open investigation</h2>
            <p>Launch a trackable quality workflow with SLA priority and owner assignment.</p>
            <label>
              Title
              <input value={title} onChange={e => setTitle(e.target.value)} required placeholder="Investigate edge scratch drift" minLength={3} />
            </label>
            <label>
              Target entity type
              <select value={targetType} onChange={e => setTargetType(e.target.value)}>
                <option value="inspection">Inspection</option>
                <option value="asset">Asset / Station</option>
                <option value="batch">Production Batch</option>
                <option value="model_version">Model Version</option>
              </select>
            </label>
            <label>
              Target ID
              <input value={targetId} onChange={e => setTargetId(e.target.value)} required placeholder="Inspection or Batch ID" />
            </label>
            <label>
              Priority
              <select value={priority} onChange={e => setPriority(e.target.value as typeof priority)}>
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </label>
            {workflows.length > 0 && (
              <label>
                Workflow template
                <select value={workflowId} onChange={e => setWorkflowId(e.target.value)}>
                  <option value="">Ad-hoc workflow</option>
                  {workflows.map(w => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.escalation_minutes}m SLA)
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              Assignee username (optional)
              <input value={assignee} onChange={e => setAssignee(e.target.value)} placeholder="e.g. qe.carol" />
            </label>
            <button className="button primary full" disabled={!canWrite}>
              <Plus size={16} />
              Open workflow
            </button>
          </form>

          <div className="workflow-columns">
            <div className="surface asset-list">
              <div className="section-heading">
                <div>
                  <h2>Active & closed investigations</h2>
                  <span className="subtle">{executions.length} workflows</span>
                </div>
                <span className="local-tag">SLA TRACKED</span>
              </div>
              {executions.length === 0 ? (
                <EmptyState title="No workflows opened" text="Open an investigation when escalating anomalous runs." icon={<ClipboardList size={21} />} />
              ) : (
                executions.map(exec => (
                  <article className="association-record" key={exec.id}>
                    <div>
                      <strong>
                        {exec.title} · {exec.priority.toUpperCase()}
                      </strong>
                      <StatusBadge status={exec.status} />
                    </div>
                    <p>
                      Target {exec.target_type} ({exec.target_id.slice(0, 14)}) · Opened by {exec.created_by} ·{' '}
                      {formatDate(exec.created_at)}
                    </p>
                    {canWrite && !['closed', 'rejected'].includes(exec.status) && (
                      <div className="inline-actions">
                        {exec.status !== 'investigating' && (
                          <button className="button outline association-button" onClick={() => void transition(exec.id, 'investigating')}>
                            Start investigation
                          </button>
                        )}
                        {exec.status !== 'escalated' && (
                          <button className="button outline association-button" onClick={() => void transition(exec.id, 'escalated')}>
                            Escalate
                          </button>
                        )}
                        <button className="button secondary association-button" onClick={() => void transition(exec.id, 'closed')}>
                          Close
                        </button>
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>

            <div className="surface asset-list">
              <div className="section-heading">
                <div>
                  <h2>Notifications inbox</h2>
                  <span className="subtle">{notifications.filter(n => n.delivery_status !== 'acknowledged').length} unread</span>
                </div>
                <Bell size={16} />
              </div>
              {notifications.length === 0 ? (
                <EmptyState title="No notifications" text="Assignments and escalation alerts appear here." icon={<Bell size={21} />} />
              ) : (
                notifications.map(note => (
                  <article className="association-record" key={note.id}>
                    <div>
                      <strong>{note.event_type}</strong>
                      <StatusBadge status={note.delivery_status} />
                    </div>
                    <p>{note.message}</p>
                    {note.delivery_status !== 'acknowledged' && (
                      <div className="inline-actions">
                        <button className="button outline association-button" onClick={() => void acknowledge(note.id)}>
                          <Check size={13} /> Acknowledge
                        </button>
                      </div>
                    )}
                  </article>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
