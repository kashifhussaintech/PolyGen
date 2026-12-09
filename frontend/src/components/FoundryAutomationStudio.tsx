import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { authenticatedFetch } from '../lib/auth'
import './FoundryAutomationStudio.css'

type Workflow = {
  id: string
  name: string
  description: string
  trigger_type: 'manual' | 'event' | 'schedule'
  trigger_config: Record<string, unknown>
  steps: Array<{ id: string; action: string; inputs: Record<string, unknown> }>
  enabled: boolean
  next_run_at?: string | null
}

type AutomationRun = {
  id: string
  status: string
  trigger_type: string
  created_at: string
  error?: string | null
  steps?: Array<{ step_id: string; status: string; action: string; error?: string | null }>
}

type Props = { apiBase: string; projectId: string }

async function readJson(response: Response) {
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : 'Request failed (' + response.status + ')'
    throw new Error(detail)
  }
  return body
}

export default function FoundryAutomationStudio({ apiBase, projectId }: Props) {
  const [workflows, setWorkflows] = useState<Workflow[]>([])
  const [selectedId, setSelectedId] = useState('')
  const [runs, setRuns] = useState<AutomationRun[]>([])
  const [prompt, setPrompt] = useState('')
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const apiUrl = (path: string) => apiBase.replace(/\/$/, '') + path

  async function request(path: string, init: RequestInit = {}) {
    const response = await authenticatedFetch(apiUrl(path), init, apiBase)
    return readJson(response)
  }

  async function loadWorkflows() {
    if (!projectId) {
      setWorkflows([])
      setSelectedId('')
      setRuns([])
      return
    }
    setLoading(true)
    try {
      const result = await request('/foundry/projects/' + encodeURIComponent(projectId) + '/automations')
      setWorkflows(result.items ?? [])
      setSelectedId(current => result.items?.some((item: Workflow) => item.id === current) ? current : result.items?.[0]?.id ?? '')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load automations')
    } finally {
      setLoading(false)
    }
  }

  async function loadRuns(workflowId: string) {
    if (!workflowId) {
      setRuns([])
      return
    }
    try {
      const result = await request('/foundry/automations/' + encodeURIComponent(workflowId) + '/runs')
      setRuns(result.items ?? [])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load automation history')
    }
  }

  useEffect(() => {
    let active = true
    setError('')
    setNotice('')
    setRuns([])
    if (!projectId) {
      setWorkflows([])
      setSelectedId('')
      return
    }
    setLoading(true)
    void request('/foundry/projects/' + encodeURIComponent(projectId) + '/automations')
      .then(result => {
        if (!active) return
        setWorkflows(result.items ?? [])
        setSelectedId(current => result.items?.some((item: Workflow) => item.id === current) ? current : result.items?.[0]?.id ?? '')
      })
      .catch(cause => {
        if (active) setError(cause instanceof Error ? cause.message : 'Could not load automations')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [apiBase, projectId])

  useEffect(() => {
    let active = true
    if (!selectedId) {
      setRuns([])
      return
    }
    void request('/foundry/automations/' + encodeURIComponent(selectedId) + '/runs')
      .then(result => { if (active) setRuns(result.items ?? []) })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load automation history') })
    return () => { active = false }
  }, [selectedId, apiBase])

  async function draftWithAI(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await request('/foundry/projects/' + encodeURIComponent(projectId) + '/automations/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt }),
      })
      setDraft(JSON.stringify(result.proposal, null, 2))
      setNotice('AI proposal ready. Review and edit the JSON before saving.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not generate workflow proposal')
    } finally {
      setBusy(false)
    }
  }

  async function saveDraft() {
    if (!projectId || busy || !draft.trim()) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const proposal = JSON.parse(draft)
      const created = await request('/foundry/projects/' + encodeURIComponent(projectId) + '/automations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(proposal),
      })
      setWorkflows(current => [created, ...current.filter(item => item.id !== created.id)])
      setSelectedId(created.id)
      setNotice('Workflow saved. It has not been run yet.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Workflow JSON is invalid')
    } finally {
      setBusy(false)
    }
  }

  async function runNow(workflow: Workflow) {
    if (busy || workflow.trigger_type !== 'manual') return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await request('/foundry/automations/' + encodeURIComponent(workflow.id) + '/runs', {
        method: 'POST',
      })
      setNotice('Automation queued. A connected PolyGen worker must claim it to execute the steps.')
      await loadRuns(workflow.id)
      setSelectedId(workflow.id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not queue automation')
    } finally {
      setBusy(false)
    }
  }

  async function toggleWorkflow(workflow: Workflow) {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const updated = await request('/foundry/automations/' + encodeURIComponent(workflow.id), {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !workflow.enabled }),
      })
      setWorkflows(current => current.map(item => item.id === updated.id ? updated : item))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update workflow')
    } finally {
      setBusy(false)
    }
  }

  async function refresh() {
    await loadWorkflows()
    if (selectedId) await loadRuns(selectedId)
  }

  return (
    <section className="foundry-panel foundry-automation-panel">
      <div className="foundry-automation-heading">
        <div>
          <span className="foundry-automation-kicker">POLYGEN AI AUTOMATION</span>
          <h2>Workflow Studio</h2>
          <p>Describe a workflow, review the AI-generated plan, then save and run approved steps.</p>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={loading || busy}>Refresh</button>
      </div>

      <form className="foundry-automation-prompt" onSubmit={draftWithAI}>
        <label htmlFor="foundry-automation-prompt">What should PolyGen automate?</label>
        <textarea
          id="foundry-automation-prompt"
          value={prompt}
          onChange={event => setPrompt(event.target.value)}
          maxLength={2000}
          minLength={8}
          rows={3}
          placeholder="Example: When a dataset is ready, validate it and queue a classification experiment using my selected model."
          disabled={!projectId || busy}
          required
        />
        <div className="foundry-automation-prompt-footer">
          <span>AI produces a proposal only. Nothing is saved or executed automatically.</span>
          <button type="submit" disabled={!projectId || busy || prompt.trim().length < 8}>
            {busy ? 'Working…' : 'Draft with AI'}
          </button>
        </div>
      </form>

      {draft && (
        <div className="foundry-automation-draft">
          <div><strong>Review workflow proposal</strong><span>Edit the JSON to replace placeholder model or dataset IDs.</span></div>
          <textarea value={draft} onChange={event => setDraft(event.target.value)} rows={12} spellCheck={false} disabled={busy} />
          <div className="foundry-automation-actions">
            <button type="button" onClick={() => setDraft('')} disabled={busy}>Discard</button>
            <button type="button" onClick={() => void saveDraft()} disabled={busy}>Approve and save workflow</button>
          </div>
        </div>
      )}

      {error && <div className="foundry-automation-error" role="alert">{error}</div>}
      {notice && <div className="foundry-automation-notice" role="status">{notice}</div>}

      <div className="foundry-automation-content">
        <div className="foundry-automation-list">
          <div className="foundry-automation-list-title"><strong>Project workflows</strong><span>{workflows.length}</span></div>
          {loading && <small>Loading workflows…</small>}
          {!loading && workflows.length === 0 && <p className="foundry-automation-empty">No workflows saved for this project.</p>}
          {workflows.map(workflow => (
            <div key={workflow.id} className={'foundry-automation-item ' + (selectedId === workflow.id ? 'active' : '')}>
              <button type="button" className="foundry-automation-select" onClick={() => setSelectedId(workflow.id)}>
                <strong>{workflow.name}</strong>
                <small>{workflow.trigger_type} · {workflow.steps.length} steps</small>
              </button>
              <span className={'foundry-automation-enabled ' + (workflow.enabled ? 'on' : 'off')}>{workflow.enabled ? 'On' : 'Off'}</span>
            </div>
          ))}
        </div>
        <div className="foundry-automation-detail">
          {!selectedId ? <p className="foundry-automation-empty">Select a workflow to inspect its history.</p> : (
            <>
              {workflows.filter(item => item.id === selectedId).map(workflow => (
                <div key={workflow.id} className="foundry-automation-selected">
                  <div><h3>{workflow.name}</h3><p>{workflow.description}</p></div>
                  <div className="foundry-automation-selected-actions">
                    {workflow.trigger_type === 'manual' && <button type="button" onClick={() => void runNow(workflow)} disabled={busy || !workflow.enabled}>Run now</button>}
                    <button type="button" onClick={() => void toggleWorkflow(workflow)} disabled={busy}>{workflow.enabled ? 'Disable' : 'Enable'}</button>
                  </div>
                  <small>Trigger: {workflow.trigger_type} · {JSON.stringify(workflow.trigger_config)}</small>
                  <div className="foundry-automation-steps">
                    {workflow.steps.map((step, index) => (
                      <div key={step.id}><span>{index + 1}</span><strong>{step.action}</strong><small>{step.id}</small></div>
                    ))}
                  </div>
                </div>
              ))}
              <div className="foundry-automation-history">
                <div><strong>Execution history</strong><span>{runs.length} recent</span></div>
                {runs.length === 0 ? <p className="foundry-automation-empty">No execution history yet.</p> : runs.map(run => (
                  <div key={run.id} className="foundry-automation-run">
                    <div><strong>{run.trigger_type} run</strong><small>{new Date(run.created_at).toLocaleString()}</small></div>
                    <span className={'foundry-automation-run-status ' + run.status}>{run.status}</span>
                    {run.error && <small className="foundry-automation-run-error">{run.error}</small>}
                    {run.steps?.map(step => <small key={step.step_id}>{step.step_id}: {step.status}{step.error ? ' · ' + step.error : ''}</small>)}
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
      <p className="foundry-automation-boundary">
        Safe actions only: validate a dataset, queue an experiment, or write a project activity event.
        Arbitrary shell/Python execution and external side-effect connectors are disabled.
      </p>
    </section>
  )
}
