import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  Box,
  Camera,
  CircleHelp,
  Download,
  FolderOpen,
  ImagePlus,
  Layers3,
  LoaderCircle,
  Plus,
  RefreshCw,
  Search,
  Type,
  X,
  LampDesk,
  Armchair,
} from 'lucide-react'
import { AccountMenu, Wordmark } from './components/Account'
import type { Sample } from './components/SampleModels'
const Scene = lazy(() => import('./components/Scene'))
const FoundryStudio = lazy(() => import('./components/FoundryStudio'))
import type { Asset, Job } from './types'
import { findNewlyCompletedJob, snapshotJobStatuses } from './job-completion'
import { isPromptValid } from './prompt'
import { scheduleRefresh } from './performance'
import { authenticatedFetch } from './lib/auth'
import { optimizeReference } from './optimize'
import { validateImageFile } from './image'
import { filterAndSortAssets } from './asset-library'
import type { AssetQualityFilter, AssetSort } from './asset-library'

import { API, isAndroid } from './apiBase'
import { registerPlugin } from '@capacitor/core'
import { App as CapacitorApp } from '@capacitor/app'
import { readSession } from './lib/auth'
const saver = registerPlugin<{
  save(options: { endpoint: string; token: string; asset: string; share?: boolean }): Promise<void>
}>('ModelExport')
const website = import.meta.env.VITE_PUBLIC_SITE_URL as string | undefined
const apiFetch = (input: string, init?: RequestInit) => authenticatedFetch(input, init, API)
const examples = {
  camera: {
    title: 'Film camera',
    icon: Camera,
    text: 'A vintage 35 mm rangefinder camera with burgundy leather, a cream top plate and a black lens.',
  },
  lamp: {
    title: 'Table lamp',
    icon: LampDesk,
    text: 'A mid-century table lamp with a deep red dome shade, a slender brass stem and a round base.',
  },
  stool: {
    title: 'Oak stool',
    icon: Armchair,
    text: 'A round oak stool with four tapered legs, a brass footrest and a red upholstered seat.',
  },
}
const tabs = [
  { key: 'create', title: 'Create', icon: Box },
  { key: 'library', title: 'Library', icon: FolderOpen },
  { key: 'foundry', title: 'Foundry', icon: Layers3 },
] as const

const jobLabels: Record<Job['status'], string> = {
  queued: 'Queued',
  running: 'Running',
  failed: 'Failed',
  succeeded: 'Completed',
}

export default function App() {
  const [prompt, setPrompt] = useState('')
  const [mode, setMode] = useState<'text' | 'image'>('text')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [optimizing, setOptimizing] = useState(false)
  async function optimize(file: File) {
    setOptimizing(true)
    try {
      const result = await optimizeReference(file)
      setImageFile((current) => (current === file ? result : current))
      setNotice(
        file === result
          ? 'Kept the original file.'
          : 'Compressed locally. Re-select the file to use the original.',
      )
    } catch {
      setNotice('Compression unavailable. Original kept.')
    } finally {
      setOptimizing(false)
    }
  }
  const [imagePreview, setImagePreview] = useState<string | null>(null)
  const imageInputRef = useRef<HTMLInputElement>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [assets, setAssets] = useState<Asset[]>([])
  const [assetSearch, setAssetSearch] = useState('')
  const [qualityFilter, setQualityFilter] = useState<AssetQualityFilter>('all')
  const [assetSort, setAssetSort] = useState<AssetSort>('newest')
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [tab, setTab] = useState<'create' | 'library' | 'foundry'>(
    location.hash === '#foundry' ? 'foundry' : location.hash === '#library' ? 'library' : 'create',
  )
  useEffect(() => {
    const sync = () =>
      setTab(
        location.hash === '#foundry' ? 'foundry' : location.hash === '#library' ? 'library' : 'create',
      )
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])
  const [sample, setSample] = useState<Sample>('camera')
  const [showSample, setShowSample] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const help = useRef<HTMLDialogElement>(null)
  const [previewFailed, setPreviewFailed] = useState(false)
  const [reload, setReload] = useState(0)
  const selectedAsset = assets.find((asset) => asset.id === selectedAssetId) ?? assets[0]
  const activeAsset = showSample ? undefined : selectedAsset
  const previewId = tab === 'create' ? activeAsset?.id : undefined
  const visibleAssets = filterAndSortAssets(assets, {
    query: assetSearch,
    quality: qualityFilter,
    sort: assetSort,
  })
  // Keep only the last small preview in this signed-in component. Release the
  // renderer and its object URL when navigating away, even for cached models.
  const previewCache = useRef<{ id: string; data: Blob } | null>(null)
  const [preview, setPreview] = useState<{ id: string; url: string }>()
  const activeAssetUrl = preview && preview.id === previewId ? preview.url : undefined
  useEffect(() => {
    setPreviewFailed(false)
    setPreview(undefined)
    if (!previewId) return
    const abort = new AbortController()
    let local: string | undefined
    async function load(id: string) {
      let cached = previewCache.current
      if (cached?.id !== id) {
        previewCache.current = null
        const response = await apiFetch(API + '/assets/' + encodeURIComponent(id) + '/download', {
          signal: abort.signal,
        })
        if (!response.ok) throw new Error()
        cached = { id, data: await response.blob() }
      }
      if (abort.signal.aborted) return
      if (cached.data.size <= 16 * 1024 * 1024) previewCache.current = cached
      local = URL.createObjectURL(cached.data)
      setPreview({ id, url: local })
    }
    void load(previewId).catch(() => {
      if (!abort.signal.aborted) setPreviewFailed(true)
    })
    return () => {
      abort.abort()
      if (local) URL.revokeObjectURL(local)
    }
  }, [previewId, reload])

  const [exportStatus, setExportStatus] = useState('')
  async function shareAsset(id: string) {
    try {
      if (isAndroid) {
        const session = readSession()
        if (!session) throw new Error()
        await saver.save({endpoint:API, token:session.access_token, asset:id, share:true})
        return
      }
      const response = await apiFetch(API + '/assets/' + encodeURIComponent(id) + '/download')
      if (!response.ok) throw new Error()
      const files = [new File([await response.blob()], 'PolyGen-' + id + '.glb', {type:'model/gltf-binary'})]
      if (!navigator.canShare?.({files})) throw new Error()
      await navigator.share({files})
    } catch { setExportStatus('Sharing unavailable or cancelled. You can save the GLB instead.') }
  }
  async function downloadAsset(id: string) {
    setNotice('')
    setExportStatus('')
    try {
      if (isAndroid) {
        const session = readSession()
        if (!session) throw new Error()
        setExportStatus('Choose a location to save your model.')
        await saver.save({ endpoint: API, token: session.access_token, asset: id })
        setExportStatus('Model saved.')
        return
      }
      const response = await apiFetch(API + '/assets/' + encodeURIComponent(id) + '/download')
      if (!response.ok) throw new Error()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await response.blob())
      link.download = 'PolyGen-' + id + '.glb'
      link.click()
      setExportStatus('Download started.')
      setTimeout(() => URL.revokeObjectURL(link.href), 30000)
    } catch {
      setExportStatus('Download cancelled or unavailable. Check your connection and try again.')
    }
  }
  useEffect(() => {
    if (!notice && !exportStatus) return
    const timer = window.setTimeout(() => {
      setNotice('')
      setExportStatus('')
    }, 6500)
    return () => window.clearTimeout(timer)
  }, [notice, exportStatus])
  const [health, setHealth] = useState<'checking' | 'online' | 'offline'>('checking')
  const [providerReady, setProviderReady] = useState(false)
  const [storageMode, setStorageMode] = useState('local')
  const seenJobStatusesRef = useRef<Record<string, Job['status']>>({})

  useEffect(() => {
    if (!isAndroid) return
    const listener = CapacitorApp.addListener('backButton', ({ canGoBack }: { canGoBack: boolean }) => {
      if (help.current?.open) {
        help.current.close()
        return
      }
      if (expanded || document.querySelector('.scene-stage.expanded')) {
        setExpanded(false)
        window.dispatchEvent(new Event('close-viewer'))
        return
      }
      if (tab !== 'create') {
        setTab('create')
        return
      }
      if (canGoBack) {
        window.history.back()
      } else {
        CapacitorApp.minimizeApp()
      }
    })
    return () => {
      void listener.then((handle) => handle.remove())
    }
  }, [tab, expanded])
  useEffect(() => {
    window.history.replaceState(null, '', '#' + tab)
    window.scrollTo(0, 0)
    document.querySelector('.main')?.scrollTo(0, 0)
    setExportStatus('')
    setNotice('')
  }, [tab])
  useEffect(() => {
    if (!expanded) return
    const close = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setExpanded(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [expanded])

  function connectionState(resource: string) {
    return (
      <div className="empty-state" role="status">
        {health === 'checking'
          ? `Loading ${resource}…`
          : `Unable to load ${resource}. Retrying automatically.`}
      </div>
    )
  }

  const scheduler = useRef<ReturnType<typeof scheduleRefresh> | null>(null)
  const refresh = () => scheduler.current?.refresh()
  useEffect(() => {
    const task = scheduleRefresh(async (full, signal) => {
      const get = async (path: string) => {
        const response = await apiFetch(API + path, { signal })
        if (!response.ok) throw new Error('API unavailable')
        return response.json()
      }
      try {
        const [data, provider, library] = await Promise.all([
          get('/jobs'),
          full ? get('/providers') : null,
          full ? get('/assets') : null,
        ])
        const nextJobs: Job[] = data.items ?? []
        const completed = findNewlyCompletedJob(nextJobs, seenJobStatusesRef.current)
        // Asset creation can finish between simultaneous job and library reads.
        const updated =
          completed && !library?.items?.some((a: Asset) => a.id === completed.asset_id)
            ? await get('/assets')
            : library
        if (signal.aborted) return []
        if (provider) {
          setProviderReady(Boolean(provider.gpu_space_configured))
          setStorageMode(provider.asset_storage ?? 'local')
        }
        if (updated) setAssets(updated.items ?? [])
        if (completed?.asset_id) {
          setSelectedAssetId(completed.asset_id)
          setShowSample(false)
        }
        seenJobStatusesRef.current = snapshotJobStatuses(nextJobs)
        setJobs(nextJobs)
        setHealth('online')
        return nextJobs
      } catch (error) {
        if (!document.hidden) setHealth('offline')
        throw error
      }
    })
    scheduler.current = task
    return () => {
      task.stop()
      scheduler.current = null
    }
  }, [])
  useEffect(() => {
    const reconnect = () => { void scheduler.current?.refresh() }
    const keys = (event: KeyboardEvent) => { if (event.key === 'Escape') setNotice('') }
    window.addEventListener('online', reconnect)
    window.addEventListener('keydown', keys)
    return () => {
      window.removeEventListener('online', reconnect)
      window.removeEventListener('keydown', keys)
    }
  }, [])
  const [tracked, setTracked] = useState(() => sessionStorage.getItem('polygen.job'))
  function track(id: string) {
    setTracked(id)
    sessionStorage.setItem('polygen.job', id)
  }
  const latest = jobs.find(job => job.id === tracked) ?? jobs[0]
  const processing = latest?.status === 'running' && latest.message?.startsWith('Validating')

  useEffect(() => {
    if (!imageFile) {
      setImagePreview(null)
      return
    }
    const url = URL.createObjectURL(imageFile)
    setImagePreview(url)
    return () => URL.revokeObjectURL(url)
  }, [imageFile])

  const submitting = useRef(false)
  async function generate() {
    if (busy || submitting.current) return
    setExportStatus('')
    const selectedImage = imageFile
    if (mode === 'text' && !isPromptValid(prompt)) return
    if (mode === 'image' && !selectedImage) return
    submitting.current = true
    setBusy(true)
    setNotice(mode === 'text' ? 'Submitting generation request…' : 'Uploading reference image…')
    try {
      let response: Response
      if (mode === 'text') {
        response = await apiFetch(`${API}/jobs`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ prompt }),
        })
      } else {
        if (!selectedImage) return
        const form = new FormData()
        form.append('image', selectedImage)
        response = await apiFetch(`${API}/jobs/image`, { method: 'POST', body: form })
      }
      const data = await response.json()
      if (!response.ok)
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not submit job')
      if (data.id) track(data.id)
      setShowSample(false)
      setNotice(data.message ?? 'Job submitted')
      if (mode === 'text') setPrompt('')
      else {
        setImageFile(null)
        if (imageInputRef.current) imageInputRef.current.value = ''
      }
      await refresh()
    } catch (e) {
      setNotice(
        e instanceof SyntaxError
          ? 'Unexpected server response. Check recent jobs before retrying.'
          : e instanceof Error
            ? e.message
            : 'Request failed',
      )
    } finally {
      submitting.current = false
      setBusy(false)
    }
  }

  function selectMode(nextMode: 'text' | 'image') {
    if (busy || nextMode === mode) return
    setMode(nextMode)
    if (nextMode === 'image') setShowSample(false)
    setNotice('')
  }

  function chooseExample(key: Sample) {
    setSample(key)
    setShowSample(true)
    setPrompt(examples[key].text)
    if (window.matchMedia('(max-width:850px)').matches) window.scrollTo(0, 0)
    setNotice('')
  }
  function openAsset(id: string) {
    setSelectedAssetId(id)
    setShowSample(false)
    setTab('create')
    window.scrollTo(0, 0)
  }
  const online = health === 'online'
  const ready = mode === 'text' ? isPromptValid(prompt) : !!imageFile
  const inProgress = latest?.status === 'queued' || latest?.status === 'running'
  const shortPrompt = mode === 'text' && !!prompt.length && !ready
  return (
    <div className="app-shell" data-expanded={expanded}>
      <header className="topbar">
        <button className="brand" aria-label="PolyGen home" onClick={() => setTab('create')}>
          <Wordmark />
        </button>
        <nav className="studio-nav" aria-label="Workspace">
          {tabs.map(({ key, title, icon: Icon }) => (
            <button
              key={key}
              data-tab={key}
              aria-current={tab === key ? 'page' : undefined}
              onClick={() => setTab(key)}
            >
              <Icon size={19} aria-hidden="true" />
              {title}
            </button>
          ))}
        </nav>
        <div className="top-actions">
          <span className={'api-status ' + health} title={online ? 'API connected' : 'Studio API'}>
            <i />
            {online ? 'Connected' : health === 'offline' ? 'Offline' : 'Connecting'}
          </span>
          <button
            className="icon-button"
            aria-label="Help"
            title="Help"
            onClick={() => help.current?.showModal()}
          >
            <CircleHelp size={19} />
          </button>
          <AccountMenu />
        </div>
      </header>
      <main className="main">
        {tab === 'create' ? (
          <div className="workbench">
            <section className="viewport" aria-label="3D preview">
              <div className="model-title" aria-live="polite">
                <span>{activeAsset ? 'Library' : 'Sample'}</span>
                <b title={activeAsset?.name}>{activeAsset?.name ?? examples[sample].title}</b>
              </div>
              {activeAsset && !activeAssetUrl ? (
                <div className="preview-placeholder" role="status">
                  {previewFailed ? (
                    <>
                      Preview unavailable. <button onClick={() => setReload((n) => n + 1)}>Retry</button>
                    </>
                  ) : (
                    'Opening model…'
                  )}
                </div>
              ) : (
                <Suspense
                  fallback={
                    <div role="status" className="preview-placeholder">
                      Opening 3D view…
                    </div>
                  }
                >
                  <Scene
                    modelUrl={activeAssetUrl}
                    sample={sample}
                    expanded={expanded}
                    onExpand={() => setExpanded((v) => !v)}
                  />
                </Suspense>
              )}
              {expanded && activeAsset && !activeAssetUrl && (
                <button className="leave-view" onClick={() => setExpanded(false)}>
                  Close enlarged view
                </button>
              )}
              {activeAsset ? (
                <div className="model-info">
                  <span>
                    {activeAsset.format} · {(activeAsset.size_bytes / 1024 / 1024).toFixed(2)} MB
                    {activeAsset.mesh_validation &&
                      ' · ' + activeAsset.mesh_validation.face_count.toLocaleString() + ' faces'}
                  </span>
                  <button
                    aria-label="Download GLB"
                    title="Download GLB"
                    onClick={() => void downloadAsset(activeAsset.id)}
                  >
                    <Download size={16} /> Download GLB
                  </button>
                </div>
              ) : showSample && selectedAsset ? (
                <button className="restore-model" onClick={() => setShowSample(false)}>
                  Back to my model
                </button>
              ) : (
                <span className="orbit-tip">Drag to rotate</span>
              )}
            </section>
            <aside className="composer" aria-label="Model creation">
              <div className="creation-heading">
                <h1>Create model</h1>
                <button
                  className="icon-button"
                  aria-label="Workspace help"
                  onClick={() => help.current?.showModal()}
                >
                  <CircleHelp size={19} />
                </button>
              </div>
              <div className="mode-switch" role="group" aria-label="Generation mode">
                <button aria-pressed={mode === 'text'} onClick={() => selectMode('text')} disabled={busy}>
                  <Type size={17} />
                  Text-to-3D
                </button>
                <button aria-pressed={mode === 'image'} onClick={() => selectMode('image')} disabled={busy}>
                  <ImagePlus size={17} />
                  Image-to-3D
                </button>
              </div>
              {mode === 'text' ? (
                <>
                  <div className="field-row">
                    <label htmlFor="description">Description</label>
                    {!!prompt && (
                      <button disabled={busy} onClick={() => setPrompt('')}>
                        Clear
                      </button>
                    )}
                  </div>
                  <div className="prompt-input">
                    <textarea
                      id="description"
                      aria-label="Asset description"
                      value={prompt}
                      readOnly={busy}
                      onChange={(event) => setPrompt(event.target.value)}
                      maxLength={1200}
                      placeholder="Describe the object, its shape and materials…"
                      onKeyDown={(event) => {
                        if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && ready && online) {
                          event.preventDefault()
                          void generate()
                        }
                      }}
                    />
                    <div className="prompt-meta">
                      <span>{shortPrompt ? 'Use at least 8 characters' : ''}</span>
                      <span>{prompt.length} / 1200</span>
                    </div>
                  </div>
                  <div className="example-list" aria-label="Example descriptions" role="group">
                    <span>Try</span>
                    {(Object.keys(examples) as Sample[]).map((key) => {
                      const item = examples[key]
                      return (
                        <button
                          key={key}
                          disabled={busy}
                          title={item.text}
                          aria-pressed={prompt === item.text}
                          onClick={() => chooseExample(key)}
                        >
                          <item.icon size={15} />
                          {key === 'camera' ? 'Camera' : key === 'lamp' ? 'Lamp' : 'Stool'}
                        </button>
                      )
                    })}
                  </div>
                </>
              ) : (
                <div className="image-input">
                  <div className="field-row">Reference image</div>
                  {imagePreview ? (
                    <div className="image-preview">
                      <img src={imagePreview} alt="Reference upload preview" />
                      <div>
                        <b>{imageFile?.name}</b>
                        <small>{imageFile && (imageFile.size / 1024 / 1024).toFixed(2)} MB</small>
                        {imageFile && (
                          <button disabled={busy || optimizing} onClick={() => void optimize(imageFile)}>
                            {optimizing ? 'Compressing…' : 'Compress to WebP'}
                          </button>
                        )}
                      </div>
                      <button
                        className="icon-button"
                        aria-label="Remove image"
                        disabled={busy || optimizing}
                        onClick={() => {
                          setImageFile(null)
                          setNotice('')
                        }}
                      >
                        <X size={19} />
                      </button>
                    </div>
                  ) : (
                    <label className="image-dropzone">
                      <ImagePlus size={24} />
                      <b>Choose a reference image</b>
                      <span>PNG, JPG or WebP · Up to 10 MB</span>
                      <input
                        ref={imageInputRef}
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={(event) => {
                          const file = event.target.files?.[0]
                          if (!file) return
                          const error = validateImageFile(file)
                          if (error) {
                            event.target.value = ''
                            setNotice(error)
                            return
                          }
                          setImageFile(file)
                          setNotice('')
                        }}
                      />
                    </label>
                  )}
                  {isAndroid && !imageFile && (
                    <label className="camera-choice">
                      Take photo
                      <input
                        type="file"
                        accept="image/*"
                        capture="environment"
                        onChange={(event) => {
                          const file = event.target.files?.[0]
                          if (!file) return
                          const error = validateImageFile(file)
                          if (error) setNotice(error)
                          else {
                            setImageFile(file)
                            setNotice('')
                          }
                        }}
                      />
                    </label>
                  )}
                  <p>Use one object against a plain background.</p>
                </div>
              )}
              <button
                className="generate-button"
                onClick={generate}
                disabled={busy || optimizing || !ready || !online}
              >
                {busy ? (
                  <>
                    <LoaderCircle className="spin" size={18} />
                    Submitting…
                  </>
                ) : (
                  <>
                    {mode === 'text' ? 'Generate 3D asset' : 'Generate from image'}
                    <ArrowRight size={18} />
                  </>
                )}
              </button>
              <div className="provider-note">
                {health === 'checking'
                  ? 'Connecting to Studio…'
                  : !online
                    ? 'Studio is offline. Reconnecting…'
                    : providerReady
                      ? 'Space configured · availability varies · ' + storageMode + ' storage'
                      : 'Cloud generation requires a configured provider.'}
              </div>
              <section className="jobs-panel" aria-label="Recent generations">
                <div className="section-title">
                  <h2>Recent generations</h2>
                  <button className="icon-button" aria-label="Refresh generations" onClick={refresh}>
                    <RefreshCw size={15} />
                  </button>
                </div>
                {jobs.length === 0 && !online ? (
                  connectionState('generations')
                ) : jobs.length === 0 ? (
                  <p className="empty-state">No generations yet.</p>
                ) : (
                  <div className="job-list" aria-live="polite">
                    {!online && <small>Offline · Last known status</small>}
                    {jobs.slice(0, 50).map((job) => (
                      <div className="job-row" key={job.id}>
                        <div className="job-info">
                          {job.asset_id && assets.some((asset) => asset.id === job.asset_id) ? (
                            <button onClick={() => openAsset(job.asset_id!)}>
                              {job.image_filename || job.prompt}
                            </button>
                          ) : (
                            <b>{job.image_filename || job.prompt}</b>
                          )}
                          <small>
                            {job.input_type === 'image' ? 'Image' : 'Text'} · {job.provider} ·{' '}
                            {new Date(job.created_at).toLocaleDateString()}
                          </small>
                          {job.status === 'failed' && job.error && (
                            <small className="job-error">{job.error}</small>
                          )}
                          <small>
                            {job.message}
                            {job.updated_at &&
                              (job.status === 'succeeded' || job.status === 'failed') &&
                              ' · ' +
                                (
                                  (Date.parse(job.updated_at) - Date.parse(job.created_at)) /
                                  1000
                                ).toFixed(1) +
                                ' s total'}
                          </small>
                          <button
                            className="text-button"
                            aria-pressed={latest?.id === job.id}
                            onClick={() => {
                              track(job.id)
                              if (job.asset_id) openAsset(job.asset_id)
                            }}
                          >
                            {job.asset_id ? 'View model' : 'Track'} · {job.id.slice(0, 6)}
                          </button>
                          {job.status === 'failed' && (
                            <button
                              className="text-button"
                              disabled={busy}
                              onClick={() => {
                                selectMode(job.input_type === 'image' ? 'image' : 'text')
                                if (job.input_type !== 'image') {
                                  setPrompt(job.prompt)
                                  setShowSample(false)
                                }
                                setNotice(
                                  job.input_type === 'image'
                                    ? 'Choose the reference again before submitting.'
                                    : 'Review the prompt and submit when ready.',
                                )
                                document
                                  .querySelector('.generate-button')
                                  ?.scrollIntoView({ block: 'center' })
                              }}
                            >
                              Prepare retry
                            </button>
                          )}
                        </div>
                        <span className={'job-status ' + job.status}>{jobLabels[job.status]}</span>
                      </div>
                    ))}
                  </div>
                )}
                {inProgress && (
                  <p role="status">
                    {processing
                      ? 'Checking the mesh…'
                      : latest.status === 'queued'
                        ? 'Waiting for a worker…'
                        : 'Building the model…'}
                  </p>
                )}
              </section>
            </aside>
          </div>
        ) : tab === 'library' ? (
          <div className="content library-content">
            <div className="library-heading">
              <h1>Asset library</h1>
              {assets.length > 0 && (
                <button className="secondary-button" onClick={() => setTab('create')}>
                  <Plus size={16} />
                  New model
                </button>
              )}
            </div>
            <div className="library-panel">
              {assets.length > 0 && (
                <div className="library-toolbar">
                  <div className="library-count">
                    <b>
                      {visibleAssets.length} of {assets.length} assets
                    </b>
                    <span></span>
                  </div>
                  <div className="library-filters">
                    <label className="search-box">
                      <Search size={15} />
                      <input
                        aria-label="Search assets"
                        value={assetSearch}
                        onChange={(event) => setAssetSearch(event.target.value)}
                        placeholder="Search assets…"
                      />
                    </label>
                    <label className="library-filter">
                      <span>Quality</span>
                      <select
                        aria-label="Filter by quality"
                        value={qualityFilter}
                        onChange={(event) => setQualityFilter(event.target.value as AssetQualityFilter)}
                      >
                        <option value="all">All quality</option>
                        <option value="strong">Strong</option>
                        <option value="review">Review</option>
                        <option value="attention">Needs attention</option>
                        <option value="unavailable">Unavailable</option>
                      </select>
                    </label>
                    <label className="library-filter">
                      <span>Sort</span>
                      <select
                        aria-label="Sort assets"
                        value={assetSort}
                        onChange={(event) => setAssetSort(event.target.value as AssetSort)}
                      >
                        <option value="newest">Newest</option>
                        <option value="oldest">Oldest</option>
                        <option value="name">Name A–Z</option>
                        <option value="quality">Quality</option>
                      </select>
                    </label>
                  </div>
                </div>
              )}
              {!online && !assets.length ? (
                connectionState('assets')
              ) : assets.length === 0 ? (
                <div className="library-empty">
                  <div className="empty-icon">
                    <Box size={24} />
                  </div>
                  <h3>No saved models</h3>
                  <p>Completed models appear here for preview and download.</p>
                  <button className="secondary-button" onClick={() => setTab('create')}>
                    <Plus size={16} /> Create a model
                  </button>
                </div>
              ) : visibleAssets.length === 0 ? (
                <div className="library-empty library-no-results">
                  <div className="empty-icon">
                    <Search size={22} />
                  </div>
                  <h3>No matching assets</h3>
                  <p>Try another search or change the quality filter.</p>
                  <button
                    className="secondary-button"
                    onClick={() => {
                      setAssetSearch('')
                      setQualityFilter('all')
                      setAssetSort('newest')
                    }}
                  >
                    Clear filters
                  </button>
                </div>
              ) : (
                <div className="asset-grid">
                  {visibleAssets.map((a) => (
                    <div className="asset-card" key={a.id}>
                      <button
                        className="asset-open"
                        onClick={() => {
                          openAsset(a.id)
                        }}
                      >
                        <div className="asset-art">
                          <Box size={32} />
                        </div>
                        <b>{a.name}</b>
                        <small>
                          {a.format} · {(a.size_bytes / 1024).toFixed(1)} KB · {a.storage ?? 'local'}
                        </small>
                      </button>
                      {a.mesh_validation ? (
                        <div className="asset-validation">
                          <div>
                            <span>Meshes</span>
                            <b>{a.mesh_validation.mesh_count}</b>
                          </div>
                          <div>
                            <span>Vertices</span>
                            <b>{a.mesh_validation.vertex_count.toLocaleString()}</b>
                          </div>
                          <div>
                            <span>Faces</span>
                            <b>{a.mesh_validation.face_count.toLocaleString()}</b>
                          </div>
                          <small
                            className={
                              a.mesh_validation.is_watertight ? 'validation-good' : 'validation-note'
                            }
                          >
                            {a.mesh_validation.is_watertight ? 'Watertight mesh' : 'Open mesh surface'}
                          </small>
                        </div>
                      ) : (
                        <small className="validation-note">Validation unavailable</small>
                      )}
                      {a.mesh_validation?.warnings?.map((w) => (
                        <small key={w}>{w}</small>
                      ))}

                      {a.quality_report?.available ? (
                        <div className="asset-quality">
                          <div className="quality-heading">
                            <span>GEOMETRY QUALITY</span>
                            <div className="quality-grade">
                              <b className="quality-score">{a.quality_report.score ?? '—'}</b>
                              <span>/100</span>
                              <span>{a.quality_report.grade ?? 'Unrated'}</span>
                            </div>
                          </div>

                          <div className="quality-meta">
                            <div>
                              <span>COMPONENTS</span>
                              <b>{a.quality_report.connected_component_count ?? '—'}</b>
                            </div>
                            <div>
                              <span>WATERTIGHT</span>
                              <b>
                                {a.quality_report.watertight_mesh_count ?? '—'} /{' '}
                                {a.quality_report.mesh_count ?? '—'}
                              </b>
                            </div>
                            <div>
                              <span>VERTICES</span>
                              <b>{(a.quality_report.vertex_count ?? 0).toLocaleString()}</b>
                            </div>
                            <div>
                              <span>FACES</span>
                              <b>{(a.quality_report.face_count ?? 0).toLocaleString()}</b>
                            </div>
                          </div>

                          {!!a.quality_report.warnings?.length && (
                            <div className="quality-warnings">
                              <b>Warnings</b>
                              {a.quality_report.warnings.map((warning, index) => (
                                <small key={`${a.id}-warning-${index}`}>• {warning}</small>
                              ))}
                            </div>
                          )}

                          {!!a.quality_report.recommendations?.length && (
                            <div className="quality-recommendations">
                              <b>Recommendations</b>
                              {a.quality_report.recommendations.map((recommendation, index) => (
                                <small key={`${a.id}-recommendation-${index}`}>• {recommendation}</small>
                              ))}
                            </div>
                          )}
                        </div>
                      ) : (
                        <small className="quality-unavailable">
                          {a.quality_report?.message ?? 'Quality analysis unavailable for this asset'}
                        </small>
                      )}
                      {(isAndroid || typeof navigator.share === 'function') && (
                        <button
                          type="button"
                          className="text-button"
                          onClick={() => void shareAsset(a.id)}
                        >
                          Share GLB
                        </button>
                      )}
                      <button
                        type="button"
                        className="asset-download"
                        onClick={() => void downloadAsset(a.id)}
                      >
                        Download GLB <Download size={12} />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <Suspense
            fallback={
              <div className="content">
                <div className="panel" role="status">
                  Opening foundry…
                </div>
              </div>
            }
          >
            <FoundryStudio apiBase={API} />
          </Suspense>
        )}
        {(notice || exportStatus) && (
          <div className="notice" role="status">
            <span>{exportStatus || notice}</span>
            <button
              aria-label="Dismiss"
              onClick={() => {
                setNotice('')
                setExportStatus('')
              }}
            >
              <X size={16} />
            </button>
          </div>
        )}
        <footer className="studio-footer">
          <span>© 2026 PolyGen</span>
          <a href="/privacy">Privacy Policy</a>
          <a href="/terms">Terms</a>
          {website?.startsWith('https://') && (
            <a href={website} target="_blank" rel="noopener noreferrer">
              About PolyGen
            </a>
          )}
        </footer>
      </main>
      <dialog className="studio-help" ref={help} aria-labelledby="help-title">
        <form method="dialog">
          <h2 id="help-title">Using the studio</h2>
          <button aria-label="Close help">
            <X size={19} />
          </button>
        </form>
        <p>
          Describe a single object in at least eight characters or upload a reference image. Choosing an
          example replaces the description and shows a local sample.
        </p>
        <p>
          Drag the model to rotate it. Pinch or scroll to zoom. Use Reset view to return to the starting
          angle.
        </p>
        <p>After generation, open Library to inspect the mesh and download its GLB file.</p>
      </dialog>
    </div>
  )
}
