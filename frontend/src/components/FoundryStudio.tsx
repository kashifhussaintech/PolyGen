import { useEffect, useMemo, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  Activity,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  FolderPlus,
  Play,
  RefreshCw,
  Upload,
} from 'lucide-react'
import './FoundryStudio.css'
import ServingStudio from './ServingStudio'

import FoundryAutomationStudio from './FoundryAutomationStudio'
import { authenticatedFetch } from '../lib/auth'

type Project = { id: string; name: string; description?: string }
type Model = { id: string; name: string; task_type: string; framework: string; project_id: string | null; lifecycle_status?: string; configuration?: { target_column?: string } }
type DatasetColumn = {
  name: string
  inferred_type: string
  missing_count: number
  missing_percent: number
}
type Dataset = {
  id: string
  project_id: string
  model_id?: string | null
  original_filename: string
  format: string
  size_bytes: number
  row_count: number
  column_count: number
  status: string
  created_at: string
  schema: { columns: DatasetColumn[]; column_count: number; row_count: number }
  validation: {
    is_valid: boolean
    checked_rows: number
    missing_value_count: number
    duplicate_row_count: number
    warnings: string[]
  }
  preview?: Record<string, unknown>[]
}
type Preview = { rows: Record<string, unknown>[]; limit: number; row_count: number }
type TrackingHistory = {
  run_id: string
  events: Array<{ id: number; level: string; message: string; metadata: Record<string, unknown>; created_at: string }>
  metrics: Array<{ id: number; step: number; metrics: Record<string, number>; created_at: string }>
  checkpoints: Array<{ id: number; name: string; step: number; artifact_uri: string; metrics: Record<string, number>; created_at: string }>
}
type ExperimentRun = {
  local?: boolean
  id: string
  model_id: string
  dataset_id: string
  status: 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'
  parameters: Record<string, unknown>
  metrics?: Record<string, number> | null
  error?: string | null
  artifact_uri?: string | null
  created_at: string
  attempt: number
}

const FOUNDRY_VIEWS = ['Overview', 'Models', 'Datasets', 'Experiments', 'Serving', 'Automations'] as const
type FoundryView = typeof FOUNDRY_VIEWS[number]

const MAX_UPLOAD_BYTES = 20 * 1024 * 1024
const ACCEPTED_EXTENSIONS = ['.csv', '.json', '.jsonl']

async function readResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = typeof body?.detail === 'string' ? body.detail : 'Request failed (' + response.status + ')'
    throw new Error(detail)
  }
  return body as T
}

function formatBytes(size: number) {
  if (size < 1024) return size + ' B'
  if (size < 1024 * 1024) return (size / 1024).toFixed(1) + ' KB'
  return (size / (1024 * 1024)).toFixed(2) + ' MB'
}

function displayValue(value: unknown) {
  if (value === null || value === undefined || value === '') return '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function FoundryWorkspace({ apiBase }: { apiBase: string }) {
  const apiFetch = (input: RequestInfo | URL, init: RequestInit = {}) => authenticatedFetch(input, init, apiBase)
  const [view, setView] = useState<FoundryView>('Overview')
  const [projects, setProjects] = useState<Project[]>([])
  const [models, setModels] = useState<Model[]>([])
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [projectId, setProjectId] = useState('')
  const [modelId, setModelId] = useState('')
  const [projectName, setProjectName] = useState('')
  const [newModelName, setNewModelName] = useState('')
  const [newModelTaskType, setNewModelTaskType] = useState('classification')
  const [newModelFramework, setNewModelFramework] = useState('scikit-learn')
  const [newModelBase, setNewModelBase] = useState('')
  const [newModelDescription, setNewModelDescription] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [selectedDatasetId, setSelectedDatasetId] = useState('')
  const [activeDataset, setActiveDataset] = useState<Dataset | null>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [runs, setRuns] = useState<ExperimentRun[]>([])
  const [localWorker, setLocalWorker] = useState(false)
  const [trackingRunId, setTrackingRunId] = useState('')
  const [tracking, setTracking] = useState<TrackingHistory | null>(null)
  const [trackingLoading, setTrackingLoading] = useState(false)
  const [runModelId, setRunModelId] = useState('')
  const [runDatasetId, setRunDatasetId] = useState('')
  const [runParameters, setRunParameters] = useState('{}')
  const [serveTree, setServeTree] = useState(false)
  const [target, setTarget] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const hasActiveRuns = runs.some(run => run.status === 'queued' || run.status === 'running')
  const projectLoadSequenceRef = useRef(0)
  const previewRequestSequenceRef = useRef(0)
  const trackingRequestSequenceRef = useRef(0)

  const runModel = models.find(model => model.id === runModelId)
  const supportsServingTree = runModel?.framework === 'scikit-learn'
    && ['regression', 'classification'].includes(runModel.task_type)

  const selectedProject = useMemo(
    () => projects.find(project => project.id === projectId) ?? null,
    [projects, projectId],
  )

  function selectProject(nextProjectId: string) {
    projectLoadSequenceRef.current += 1
    previewRequestSequenceRef.current += 1
    trackingRequestSequenceRef.current += 1
    setProjectId(nextProjectId)
    setModelId('')
    setSelectedFile(null)
    setModels([])
    setDatasets([])
    setRuns([])
    setActiveDataset(null)
    setSelectedDatasetId('')
    setRunModelId('')
    setRunDatasetId('')
    setPreview(null)
    setTracking(null)
    setTrackingRunId('')
    setNotice('')
  }

  async function loadProjects() {
    setLoading(true)
    setError('')
    try {
      const response = await apiFetch(apiBase + '/foundry/projects')
      const result = await readResponse<{ items: Project[] }>(response)
      setProjects(result.items ?? [])
      setProjectId(current => current || result.items?.[0]?.id || '')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load Foundry projects')
    } finally {
      setLoading(false)
    }
  }

  async function loadProjectData(targetProjectId: string) {
    const requestSequence = ++projectLoadSequenceRef.current
    previewRequestSequenceRef.current += 1
    trackingRequestSequenceRef.current += 1
    setTrackingLoading(false)
    if (!targetProjectId) {
      setModels([])
      setDatasets([])
      setActiveDataset(null)
      setSelectedDatasetId('')
      setPreview(null)
      setRuns([])
      setTrackingRunId('')
      setTracking(null)
      setRunModelId('')
      setRunDatasetId('')
      return
    }
    setError('')
    try {
      const [modelResponse, datasetResponse, runResponse] = await Promise.all([
        apiFetch(apiBase + '/foundry/models?project_id=' + encodeURIComponent(targetProjectId)),
        apiFetch(apiBase + '/foundry/datasets?project_id=' + encodeURIComponent(targetProjectId)),
        apiFetch(apiBase + '/foundry/runs?project_id=' + encodeURIComponent(targetProjectId)),
      ])
      const [modelResult, datasetResult, runResult] = await Promise.all([
        readResponse<{ items: Model[] }>(modelResponse),
        readResponse<{ items: Dataset[] }>(datasetResponse),
        readResponse<{ items: ExperimentRun[], local?: boolean }>(runResponse),
      ])
      if (requestSequence !== projectLoadSequenceRef.current) return
      const nextDatasets = datasetResult.items ?? []
      setModels(modelResult.items ?? [])
      setDatasets(nextDatasets)
      setRuns(runResult.items ?? [])
      setLocalWorker(Boolean(runResult.local))
      setTrackingRunId('')
      setTracking(null)
      setRunModelId(current => modelResult.items?.some(model => model.id === current) ? current : modelResult.items?.[0]?.id ?? '')
      setRunDatasetId(current => nextDatasets.some(dataset => dataset.id === current && dataset.status === 'ready') ? current : nextDatasets.find(dataset => dataset.status === 'ready')?.id ?? '')
      setSelectedDatasetId(current =>
        nextDatasets.some(dataset => dataset.id === current) ? current : nextDatasets[0]?.id ?? '',
      )
      setActiveDataset(current =>
        nextDatasets.find(dataset => dataset.id === current?.id) ?? nextDatasets[0] ?? null,
      )
      setPreview(null)
    } catch (cause) {
      if (requestSequence === projectLoadSequenceRef.current) {
        setError(cause instanceof Error ? cause.message : 'Could not load project datasets')
      }
    }
  }

  useEffect(() => { void loadProjects() }, [])
  useEffect(() => { void loadProjectData(projectId) }, [projectId])
  useEffect(() => {
    if (view !== 'Experiments' || !projectId || !hasActiveRuns) return
    const controller = new AbortController()
    const url = apiBase + '/foundry/runs?project_id=' + encodeURIComponent(projectId)
    let timer: ReturnType<typeof setTimeout>

    let polling = false
    async function poll() {
      if (polling || document.hidden || controller.signal.aborted) return
      polling = true
      try {
        const response = await authenticatedFetch(url, { signal: controller.signal }, apiBase)
        const result = await readResponse<{ items: ExperimentRun[] }>(response)
        if (controller.signal.aborted) return
        const updates = new Map(result.items.map(run => [run.id, run]))
        setRuns(current => current.map(run =>
          run.status === 'queued' || run.status === 'running' ? updates.get(run.id) ?? run : run,
        ))
      } catch {
        // A temporary connection failure should not discard the last known statuses.
      } finally {
        polling = false
        if (!controller.signal.aborted && !document.hidden) timer = setTimeout(() => void poll(), 2500)
      }
    }

    const onVisibility = () => {
      clearTimeout(timer)
      if (!polling && !document.hidden) timer = setTimeout(() => void poll(), 50)
    }
    document.addEventListener('visibilitychange', onVisibility)
    timer = setTimeout(() => void poll(), 2500)
    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      controller.abort()
      clearTimeout(timer)
    }
  }, [apiBase, hasActiveRuns, projectId, view])

  async function createProject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = projectName.trim()
    if (!name || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(apiBase + '/foundry/projects', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      })
      const project = await readResponse<Project>(response)
      setProjects(current => [project, ...current.filter(item => item.id !== project.id)])
      selectProject(project.id)
      setProjectName('')
      setNotice('Workspace "' + project.name + '" created.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not create workspace')
    } finally {
      setBusy(false)
    }
  }

  async function createModel(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = newModelName.trim()
    if (!projectId || !name || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(apiBase + '/foundry/models', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          task_type: newModelTaskType,
          framework: newModelFramework,
          project_id: projectId,
          base_model: newModelBase.trim() || null,
          description: newModelDescription.trim(),
        }),
      })
      const model = await readResponse<Model>(response)
      setModels(current => [model, ...current.filter(item => item.id !== model.id)])
      setModelId(model.id)
      setRunModelId(model.id)
      setNewModelName('')
      setNewModelBase('')
      setNewModelDescription('')
      setNotice('Model "' + model.name + '" registered. It is a configuration record; training starts only through a configured worker.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not register model')
    } finally {
      setBusy(false)
    }
  }

  function chooseFile(file: File | null) {
    setError('')
    setNotice('')
    if (!file) {
      setSelectedFile(null)
      return
    }
    const extension = '.' + (file.name.split('.').pop()?.toLowerCase() ?? '')
    if (!ACCEPTED_EXTENSIONS.includes(extension)) {
      setSelectedFile(null)
      setError('Choose a CSV, JSON or JSONL dataset.')
      return
    }
    if (file.size === 0) {
      setSelectedFile(null)
      setError('The selected file is empty.')
      return
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setSelectedFile(null)
      setError('The maximum dataset upload size is 20 MB.')
      return
    }
    setSelectedFile(file)
  }

  async function uploadDataset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selectedFile || !projectId || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const form = new FormData()
      form.append('project_id', projectId)
      if (modelId) form.append('model_id', modelId)
      form.append('file', selectedFile)
      const response = await apiFetch(apiBase + '/foundry/datasets', { method: 'POST', body: form })
      const dataset = await readResponse<Dataset>(response)
      setDatasets(current => [dataset, ...current.filter(item => item.id !== dataset.id)])
      setSelectedDatasetId(dataset.id)
      setActiveDataset(dataset)
      if (dataset.status === 'ready') {
        setRunDatasetId(current => current || dataset.id)
      }
      setPreview({
        rows: dataset.preview ?? [],
        limit: dataset.preview?.length ?? 20,
        row_count: dataset.row_count,
      })
      setSelectedFile(null)
      setModelId('')
      setNotice('Registered ' + dataset.original_filename + ' successfully.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Dataset upload failed')
    } finally {
      setBusy(false)
    }
  }

  async function createExperiment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!projectId || !runModelId || !runDatasetId || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const parameters = JSON.parse(runParameters || '{}')
      if (!parameters || typeof parameters !== 'object' || Array.isArray(parameters)) {
        throw new Error('Experiment parameters must be a JSON object.')
      }
      if (supportsServingTree && serveTree) parameters.serve_tree = true
      if (supportsServingTree && (serveTree || localWorker)) {
        if (target.trim()) parameters.target_column = target.trim()
        if (!parameters.target_column && !runModel?.configuration?.target_column) {
          throw new Error('Enter the CSV target column before starting training.')
        }
      }
      const response = await apiFetch(apiBase + '/foundry/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model_id: runModelId, dataset_id: runDatasetId, parameters }),
      })
      const run = await readResponse<ExperimentRun>(response)
      setRuns(current => [run, ...current.filter(item => item.id !== run.id)])
      setNotice(run.local ? 'Tabular worker running locally. Experiment queued.' : 'Experiment submitted to the worker queue.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not queue experiment')
    } finally {
      setBusy(false)
    }
  }

  async function promoteExperiment(runId: string) {
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(apiBase + '/foundry/runs/' + encodeURIComponent(runId) + '/promote', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notes: 'Promoted from a verified successful experiment.' }),
      })
      const version = await readResponse<{ id: string; model_id: string; version: number }>(response)
      setModels(current => current.map(item => item.id === version.model_id ? { ...item, lifecycle_status: 'ready' } : item))
      setNotice('Verified model artifact promoted as version v' + version.version + '.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not promote the verified model artifact')
    } finally {
      setBusy(false)
    }
  }

  async function cancelExperiment(runId: string) {
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const response = await apiFetch(apiBase + '/foundry/runs/' + encodeURIComponent(runId) + '/cancel', { method: 'POST' })
      const run = await readResponse<ExperimentRun>(response)
      setRuns(current => current.map(item => item.id === run.id ? run : item))
      setNotice('Queued experiment cancelled.')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not cancel experiment')
    } finally {
      setBusy(false)
    }
  }

  async function loadTracking(runId: string) {
    if (trackingRunId === runId && tracking) {
      setTrackingRunId('')
      setTracking(null)
      return
    }
    const requestSequence = ++trackingRequestSequenceRef.current
    setTrackingRunId(runId)
    setTracking(null)
    setTrackingLoading(true)
    setError('')
    try {
      const response = await apiFetch(apiBase + '/foundry/runs/' + encodeURIComponent(runId) + '/tracking')
      const result = await readResponse<TrackingHistory>(response)
      if (requestSequence === trackingRequestSequenceRef.current) setTracking(result)
    } catch (cause) {
      if (requestSequence === trackingRequestSequenceRef.current) {
        setError(cause instanceof Error ? cause.message : 'Could not load experiment tracking history')
      }
    } finally {
      if (requestSequence === trackingRequestSequenceRef.current) setTrackingLoading(false)
    }
  }

  async function selectDataset(dataset: Dataset) {
    const requestSequence = ++previewRequestSequenceRef.current
    setSelectedDatasetId(dataset.id)
    setActiveDataset(dataset)
    setPreview(null)
    setError('')
    try {
      const response = await apiFetch(
        apiBase + '/foundry/datasets/' + encodeURIComponent(dataset.id) + '/preview?limit=20',
      )
      const result = await readResponse<Preview & { dataset_id: string }>(response)
      if (requestSequence === previewRequestSequenceRef.current) setPreview(result)
    } catch (cause) {
      if (requestSequence === previewRequestSequenceRef.current) {
        setError(cause instanceof Error ? cause.message : 'Could not load dataset preview')
      }
    }
  }

  return (
    <div className="content foundry-content">
      <section className="foundry-heading">
        <div>
          <div className="eyebrow"><Database size={13} /> AI MODEL FOUNDRY</div>
          <h1>AI Model <span>Foundry</span></h1>
          <p>Manage models, training data, experiments and automations in one workspace.</p>
        </div>
        <button className="foundry-refresh" type="button" onClick={() => { void loadProjects(); if (projectId) void loadProjectData(projectId) }} disabled={loading || busy}>
          <RefreshCw size={15} /> Refresh
        </button>
      </section>

      <section className="foundry-panel foundry-project-bar" aria-label="Workspace controls">
          <label className="foundry-field">
            <span>Project workspace</span>
            <select value={projectId} onChange={event => selectProject(event.target.value)} disabled={loading || busy}>
              <option value="">Select a workspace</option>
              {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
            </select>
          </label>

          <form className="foundry-create-project" onSubmit={createProject}>
            <input
              value={projectName}
              onChange={event => setProjectName(event.target.value)}
              maxLength={120}
              placeholder="New workspace name"
              aria-label="New workspace name"
            />
            <button type="submit" disabled={!projectName.trim() || busy}><FolderPlus size={14} /> Create</button>
          </form>
      </section>
      <nav className="foundry-navigation" aria-label="Foundry views">
        {FOUNDRY_VIEWS.map(item => (
          <button key={item} type="button" aria-current={view === item ? 'page' : undefined} onClick={() => setView(item)}>
            {item}
          </button>
        ))}
      </nav>

      {error && <div className="foundry-alert error" role="alert"><AlertCircle size={16} />{error}</div>}
      {notice && <div className="foundry-alert success" role="status"><CheckCircle2 size={16} />{notice}</div>}

      <section hidden={view !== 'Overview'} aria-label="Overview">
        <div className="foundry-panel foundry-overview-panel">
          <div className="foundry-panel-title">
            <div className="foundry-icon"><Database size={17} /></div>
            <div><h2>Workspace overview</h2><p>{selectedProject?.name ?? 'Select or create a project workspace'}</p></div>
          </div>
          <div className="foundry-stats">
            <div><strong>{datasets.length}</strong><span>Datasets</span></div>
            <div><strong>{models.length}</strong><span>Models</span></div>
            <div><strong>{runs.length}</strong><span>Experiments</span></div>
          </div>

        </div>
      </section>

      <section hidden={view !== 'Models'} className="foundry-panel foundry-registry" aria-label="Models">
          <div className="foundry-model-create">
            <div className="foundry-model-create-heading">
              <strong>Register a model</strong>
              <span>Create the model configuration used by your experiments.</span>
            </div>
            <form className="foundry-model-form" onSubmit={createModel}>
              <label className="foundry-field foundry-model-name">
                <span>Model name</span>
                <input value={newModelName} onChange={event => setNewModelName(event.target.value)} maxLength={120} placeholder="e.g. Customer churn baseline" required disabled={!projectId || busy} />
              </label>
              <label className="foundry-field">
                <span>Task type</span>
                <select value={newModelTaskType} onChange={event => setNewModelTaskType(event.target.value)} disabled={!projectId || busy}>
                  <option value="classification">Classification</option>
                  <option value="regression">Regression</option>
                  <option value="anomaly-detection">Anomaly detection</option>
                  <option value="text-generation">Text generation</option>
                  <option value="text-classification">Text classification</option>
                  <option value="embeddings">Embeddings</option>
                  <option value="image-classification">Image classification</option>
                  <option value="object-detection">Object detection</option>
                  <option value="segmentation">Segmentation</option>
                  <option value="text-to-image">Text to image</option>
                  <option value="image-to-image">Image to image</option>
                  <option value="speech-to-text">Speech to text</option>
                  <option value="text-to-speech">Text to speech</option>
                  <option value="audio-classification">Audio classification</option>
                  <option value="text-to-3d">Text to 3D</option>
                  <option value="image-to-3d">Image to 3D</option>
                  <option value="3d-processing">3D processing</option>
                </select>
              </label>
              <label className="foundry-field">
                <span>Framework</span>
                <select value={newModelFramework} onChange={event => setNewModelFramework(event.target.value)} disabled={!projectId || busy}>
                  <option value="scikit-learn">scikit-learn</option>
                  <option value="pytorch">PyTorch</option>
                  <option value="transformers">Transformers</option>
                  <option value="torchvision">TorchVision</option>
                  <option value="diffusers">Diffusers</option>
                  <option value="custom">Custom</option>
                </select>
              </label>
              <label className="foundry-field">
                <span>Base model <em>Optional</em></span>
                <input value={newModelBase} onChange={event => setNewModelBase(event.target.value)} maxLength={300} placeholder="e.g. Qwen/Qwen2.5-1.5B-Instruct" disabled={!projectId || busy} />
              </label>
              <label className="foundry-field foundry-model-description">
                <span>Description <em>Optional</em></span>
                <input value={newModelDescription} onChange={event => setNewModelDescription(event.target.value)} maxLength={2000} placeholder="What this model is intended to do" disabled={!projectId || busy} />
              </label>
              <button className="foundry-run-submit foundry-model-submit" type="submit" disabled={!projectId || !newModelName.trim() || busy}>
                {busy ? 'Registering…' : 'Register model'}
              </button>
            </form>
            {!projectId && <small className="foundry-model-hint">Create or select a workspace before registering a model.</small>}
          </div>
        <h2>Registered models</h2>
        {models.length ? (
          <ul className="foundry-model-list">
            {models.map(model => (
              <li key={model.id}>
                <strong>{model.name}</strong>
                <span>{model.task_type} · {model.framework}</span>
                <span>{model.lifecycle_status ?? 'draft'}</span>
              </li>
            ))}
          </ul>
        ) : <p className="foundry-empty-inline">No models registered in this workspace.</p>}
      </section>

      <section hidden={view !== 'Datasets'} aria-label="Datasets">
        <div className="foundry-workspace-grid">
          <div className="foundry-panel foundry-upload-panel">
            <div className="foundry-panel-title">
              <div className="foundry-icon"><Upload size={17} /></div>
              <div><h2>Register a dataset</h2><p>Upload structured data and inspect it before training.</p></div>
            </div>

            <label className="foundry-field">
              <span>Link to model <em>Optional</em></span>
              <select value={modelId} onChange={event => setModelId(event.target.value)} disabled={!projectId || busy}>
                <option value="">No model selected</option>
                {models.map(model => <option key={model.id} value={model.id}>{model.name} · {model.task_type}</option>)}
              </select>
            </label>

            <form onSubmit={uploadDataset}>
              <label className={'foundry-file-drop ' + (selectedFile ? 'has-file' : '')}>
                <FileSpreadsheet size={25} />
                <strong>{selectedFile?.name ?? 'Choose a dataset file'}</strong>
                <span>{selectedFile ? formatBytes(selectedFile.size) + ' · ' + selectedFile.name.split('.').pop()?.toUpperCase() : 'CSV, JSON or JSONL · Maximum 20 MB'}</span>
                <input
                  type="file"
                  key={projectId}
                  accept=".csv,.json,.jsonl,text/csv,application/json"
                  onChange={event => chooseFile(event.target.files?.[0] ?? null)}
                  disabled={!projectId || busy}
                />
              </label>
              <div className="foundry-upload-footer">
                <small>Files are stored separately from generated 3D assets. Original filenames are never used as storage paths.</small>
                <button type="submit" disabled={!selectedFile || !projectId || busy}>
                  {busy ? 'Processing…' : 'Upload and inspect'}
                </button>
              </div>
            </form>
            {!projects.length && !loading && (
              <div className="foundry-empty-inline">Create a workspace to register datasets.</div>
            )}
          </div>

        </div>

        <section className="foundry-panel foundry-datasets-panel">
          <div className="foundry-list-heading">
            <div><h2>Registered datasets</h2><p>{selectedProject ? 'Datasets in ' + selectedProject.name : 'Choose a project to view its datasets'}</p></div>
            <span>{datasets.length} total</span>
          </div>
          {loading ? (
            <div className="foundry-empty-inline">Loading workspaces…</div>
          ) : datasets.length === 0 ? (
            <div className="foundry-empty-state"><Database size={25} /><strong>No datasets registered yet</strong><span>Upload CSV, JSON or JSONL data to start your first dataset workspace.</span></div>
          ) : (
            <div className="foundry-dataset-layout">
              <div className="foundry-dataset-list">
                {datasets.map(dataset => (
                  <button
                    type="button"
                    key={dataset.id}
                    className={'foundry-dataset-item ' + (selectedDatasetId === dataset.id ? 'selected' : '')}
                    onClick={() => void selectDataset(dataset)}
                  >
                    <div className="foundry-dataset-file"><FileSpreadsheet size={17} /></div>
                    <div className="foundry-dataset-name"><strong>{dataset.original_filename}</strong><span>{dataset.format.toUpperCase()} · {dataset.row_count.toLocaleString()} rows · {formatBytes(dataset.size_bytes)}</span></div>
                    <span className={'foundry-status ' + dataset.status}>{dataset.status === 'ready' ? 'Ready' : 'Review'}</span>
                  </button>
                ))}
              </div>

              {activeDataset && (
                <div className="foundry-dataset-detail">
                  <div className="foundry-detail-heading">
                    <div><strong>{activeDataset.original_filename}</strong><span>{activeDataset.row_count.toLocaleString()} rows · {activeDataset.column_count} columns</span></div>
                    <span className={'foundry-status ' + activeDataset.status}>{activeDataset.status === 'ready' ? 'Ready' : 'Needs review'}</span>
                  </div>

                  {!!activeDataset.validation?.warnings?.length && (
                    <div className="foundry-validation-warning">
                      <AlertTriangle size={15} />
                      <div>{activeDataset.validation.warnings.map(warning => <span key={warning}>{warning}</span>)}</div>
                    </div>
                  )}

                  <div className="foundry-schema-table-wrap">
                    <table className="foundry-schema-table">
                      <thead><tr><th>Column</th><th>Type</th><th>Missing</th></tr></thead>
                      <tbody>
                        {activeDataset.schema.columns.map(column => (
                          <tr key={column.name}><td>{column.name}</td><td>{column.inferred_type}</td><td>{column.missing_count.toLocaleString()} ({column.missing_percent}%)</td></tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  {preview && (
                    <div className="foundry-preview">
                      <div className="foundry-preview-title"><strong>Data preview</strong><span>Showing {preview.rows.length} of {preview.row_count.toLocaleString()} rows</span></div>
                      <div className="foundry-preview-table-wrap">
                        <table className="foundry-preview-table">
                          <thead><tr>{activeDataset.schema.columns.map(column => <th key={column.name}>{column.name}</th>)}</tr></thead>
                          <tbody>
                            {preview.rows.map((row, index) => (
                              <tr key={activeDataset.id + '-' + index}>
                                {activeDataset.schema.columns.map(column => <td key={column.name}>{displayValue(row[column.name])}</td>)}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </section>

      </section>

      <section hidden={view !== 'Experiments'} className="foundry-panel foundry-runs-panel">
        <div className="foundry-list-heading">
          <div><h2><Activity size={15} /> Experiment runs</h2><p>Queue and inspect experiments for validated datasets.</p></div>
          <span>{runs.length} total</span>
        </div>
        <form className="foundry-run-form" onSubmit={createExperiment}>
          <label className="foundry-field">
            <span>Model</span>
            <select value={runModelId} onChange={event => setRunModelId(event.target.value)} disabled={!models.length || busy}>
              <option value="">Select a model</option>
              {models.map(model => <option key={model.id} value={model.id}>{model.name} · {model.task_type}</option>)}
            </select>
          </label>
          <label className="foundry-field">
            <span>Validated dataset</span>
            <select value={runDatasetId} onChange={event => setRunDatasetId(event.target.value)} disabled={busy}>
              <option value="">Select a ready dataset</option>
              {datasets.filter(dataset => dataset.status === 'ready').map(dataset => <option key={dataset.id} value={dataset.id}>{dataset.original_filename} · {dataset.row_count.toLocaleString()} rows</option>)}
            </select>
          </label>
          {supportsServingTree && <label><input type="checkbox" checked={serveTree} onChange={event => setServeTree(event.target.checked)} /> Train a serving tree with numeric features</label>}
          {supportsServingTree && (serveTree || localWorker) && <label className="foundry-field"><span>Target column</span><input value={target} onChange={event => setTarget(event.target.value)} /></label>}
          <label className="foundry-field foundry-run-parameters">
            <span>Experiment parameters <em>JSON object · max 50 KB</em></span>
            <textarea value={runParameters} onChange={event => setRunParameters(event.target.value)} rows={3} spellCheck={false} disabled={busy} />
          </label>
          <button className="foundry-run-submit" type="submit" disabled={!projectId || !runModelId || !runDatasetId || busy}>
            <Play size={14} /> Queue experiment
          </button>
        </form>
        <div className="foundry-run-boundary"><AlertTriangle size={14} /> {localWorker
          ? 'Tabular experiments running locally · Models saved on the API host. Other tasks need a compatible worker.'
          : 'Queued experiments run when a connected worker supports the selected model framework and task.'}</div>
        {runs.length === 0 ? (
          <div className="foundry-empty-inline">No experiments queued for this workspace.</div>
        ) : (
          <div className="foundry-run-list">
            {runs.map(run => {
              const model = models.find(item => item.id === run.model_id)
              const dataset = datasets.find(item => item.id === run.dataset_id)
              return (
                <div className="foundry-run-item" key={run.id}>
                  <div className="foundry-run-main">
                    <strong>{model?.name ?? 'Model'} <span>×</span> {dataset?.original_filename ?? 'Dataset'}</strong>
                    <small>{new Date(run.created_at).toLocaleString()} · Attempt {run.attempt}</small>
                    {run.error && <small className="foundry-run-error">{run.error}</small>}
                    {run.metrics && <small>Metrics: {JSON.stringify(run.metrics)}</small>}
                  </div>
                  <span className={'foundry-run-status ' + run.status}>{run.status}</span>
                  {run.status === 'queued' && <button type="button" className="foundry-run-cancel" onClick={() => void cancelExperiment(run.id)} disabled={busy}>Cancel</button>}
                  {run.status === 'succeeded' && run.artifact_uri && <button type="button" className="foundry-run-tracking-toggle" onClick={() => void promoteExperiment(run.id)} disabled={busy}>Promote version</button>}
                  <button type="button" className="foundry-run-tracking-toggle" onClick={() => void loadTracking(run.id)} disabled={trackingLoading}>{trackingRunId === run.id ? 'Hide tracking' : 'View tracking'}</button>
                  {trackingRunId === run.id && <div className="foundry-tracking-detail">
                    {trackingLoading && <small>Loading tracking history…</small>}
                    {!trackingLoading && tracking && <>
                      <div className="foundry-tracking-grid">
                        <div><strong>{tracking.events.length}</strong><span>Log events</span></div>
                        <div><strong>{tracking.metrics.length}</strong><span>Metric points</span></div>
                        <div><strong>{tracking.checkpoints.length}</strong><span>Checkpoints</span></div>
                      </div>
                      <section><b>Logs</b>{tracking.events.length ? tracking.events.map(event => <p key={event.id} className={'foundry-tracking-event ' + event.level}><span>{event.level.toUpperCase()}</span> {event.message} <small>{new Date(event.created_at).toLocaleString()}</small></p>) : <small>No log events recorded.</small>}</section>
                      <section><b>Metric history</b>{tracking.metrics.length ? tracking.metrics.map(point => <p key={point.id}><strong>Step {point.step}</strong> {Object.entries(point.metrics).map(([key, value]) => key + ': ' + value).join(' · ')}</p>) : <small>No metrics recorded.</small>}</section>
                      <section><b>Checkpoints</b>{tracking.checkpoints.length ? tracking.checkpoints.map(checkpoint => <p key={checkpoint.id}><strong>{checkpoint.name}</strong> · step {checkpoint.step}<small>{checkpoint.artifact_uri}</small></p>) : <small>No checkpoint references recorded.</small>}</section>
                      <small className="foundry-tracking-note">Checkpoint entries are references; they do not verify that the remote artifact still exists.</small>
                    </>}
                  </div>}
                </div>
              )
            })}
          </div>
        )}
      </section>

      {view === 'Serving' && <ServingStudio key={projectId} api={apiBase} models={models} />}
      <section hidden={view !== 'Automations'} aria-label="Automations">
        <FoundryAutomationStudio key={projectId} apiBase={apiBase} projectId={projectId} />
      </section>
    </div>
  )
}


export default function FoundryStudio({ apiBase }: { apiBase: string }) {
  return (

      <FoundryWorkspace apiBase={apiBase} />

  )
}
