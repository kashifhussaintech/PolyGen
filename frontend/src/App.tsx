import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Activity, ArrowUpRight, Box, CircleHelp, Cuboid, Download, FolderOpen, ImagePlus, Layers3, LoaderCircle, Plus, Search, Sparkles, WandSparkles, X } from 'lucide-react'
const Scene = lazy(() => import('./components/Scene'))
const FoundryStudio = lazy(() => import('./components/FoundryStudio'))
import type { Asset, Job } from './types'
import { findNewlyCompletedJob, snapshotJobStatuses } from './job-completion'
import { isPromptValid } from './prompt'
import { validateImageFile } from './image'
import { filterAndSortAssets } from './asset-library'
import type { AssetQualityFilter, AssetSort } from './asset-library'

const API = import.meta.env.VITE_API_BASE_URL || '/api'
const examples = ['A low-poly sci-fi rover with chunky wheels', 'A cozy Japanese tea house, stylized game asset', 'A floating crystal with glowing cyan edges']

function StudioBackground() {
  const [paused, setPaused] = useState(document.hidden)
  useEffect(() => {
    const sync = () => setPaused(document.hidden)
    document.addEventListener('visibilitychange', sync)
    return () => document.removeEventListener('visibilitychange', sync)
  }, [])

  return (
    <div className="studio-air" aria-hidden="true" data-paused={paused}>
      {Array.from({ length: 14 }, (_, index) => (
        <i key={index} style={{
          left: ((index * 37 + 9) % 97) + '%',
          top: ((index * 53 + 11) % 93) + '%',
          animationDelay: -index * 3.7 + 's',
          animationDuration: (16 + index % 7) + 's',
        }} />
      ))}
    </div>
  )
}

// Keep Three.js off the initial network path on stacked layouts.
function Viewport({ modelUrl }: { modelUrl?: string }) {
  const container = useRef<HTMLDivElement>(null)
  const [ready, setReady] = useState(() => !('IntersectionObserver' in window))
  useEffect(() => {
    if (ready || !container.current) return
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setReady(true)
    }, { rootMargin: '120px' })
    observer.observe(container.current)
    return () => observer.disconnect()
  }, [ready])

  return (
    <div ref={container} className="scene-wrap">
      {ready && (
        <Suspense fallback={<div role="status" className="scene-loading">Loading 3D viewport…</div>}>
          <Scene modelUrl={modelUrl} />
        </Suspense>
      )}
    </div>
  )
}

const jobLabels: Record<Job['status'], string> = {
  queued: 'Queued', running: 'Running', failed: 'Failed', succeeded: 'Completed',
}

export default function App() {
  const [prompt, setPrompt] = useState('')
  const [mode, setMode] = useState<'text'|'image'>('text')
  const [imageFile, setImageFile] = useState<File | null>(null)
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
  const [tab, setTab] = useState<'create'|'library'|'foundry'>('create')
  const activeAsset = assets.find(asset => asset.id === selectedAssetId) ?? assets[0]
  const visibleAssets = filterAndSortAssets(assets, { query: assetSearch, quality: qualityFilter, sort: assetSort })
  const activeAssetUrl = activeAsset ? `${API}/assets/${activeAsset.id}/download` : undefined
  const [health, setHealth] = useState<'checking'|'online'|'offline'>('checking')
  const [providerReady, setProviderReady] = useState(false)
  const [storageMode, setStorageMode] = useState('local')
  const seenJobStatusesRef = useRef<Record<string, Job['status']>>({})

  function connectionState(resource: string) {
    return <div className="empty-state" role="status">
      {health === 'checking' ? `Loading ${resource}…` : `Unable to load ${resource}. Retrying automatically.`}
    </div>
  }

  async function refresh() {
    try {
      const [h, j, a, p] = await Promise.all([fetch(`${API}/health`), fetch(`${API}/jobs`), fetch(`${API}/assets`), fetch(`${API}/providers`)])
      if (!h.ok || !j.ok || !a.ok || !p.ok) throw new Error('API unavailable')

      const provider = await p.json()
      setProviderReady(Boolean(provider.gpu_space_configured))
      setStorageMode(provider.asset_storage ?? 'local')
      const nextJobs: Job[] = (await j.json()).items ?? []
      const newlyCompleted = findNewlyCompletedJob(nextJobs, seenJobStatusesRef.current)
      seenJobStatusesRef.current = snapshotJobStatuses(nextJobs)
      setJobs(nextJobs)
      if (newlyCompleted?.asset_id) setSelectedAssetId(newlyCompleted.asset_id)
      const nextAssets: Asset[] = (await a.json()).items ?? []
      setHealth('online')
      setAssets(nextAssets)
      setSelectedAssetId(current => current ?? nextAssets[0]?.id ?? null)
    } catch { setHealth('offline') }
  }
  useEffect(() => { void refresh(); const id = window.setInterval(() => void refresh(), 5000); return () => window.clearInterval(id) }, [])

  useEffect(() => {
    if (!imageFile) { setImagePreview(null); return }
    const url = URL.createObjectURL(imageFile)
    setImagePreview(url)
    return () => URL.revokeObjectURL(url)
  }, [imageFile])

  async function generate() {
    if (busy) return
    const selectedImage = imageFile
    if (mode === 'text' && !isPromptValid(prompt)) return
    if (mode === 'image' && !selectedImage) return
    setBusy(true); setNotice(mode === 'text' ? 'Submitting generation request…' : 'Uploading reference image…')
    try {
      let response: Response
      if (mode === 'text') {
        response = await fetch(`${API}/jobs`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ prompt }) })
      } else {
        if (!selectedImage) return
        const form = new FormData()
        form.append('image', selectedImage)
        response = await fetch(`${API}/jobs/image`, { method: 'POST', body: form })
      }
      const data = await response.json()
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not submit job')
      setNotice(data.message ?? 'Job submitted')
      if (mode === 'text') setPrompt('')
      else {
        setImageFile(null)
        if (imageInputRef.current) imageInputRef.current.value = ''
      }
      await refresh()
    } catch (e) { setNotice(e instanceof SyntaxError ? 'Unexpected server response. Check recent jobs before retrying.' : e instanceof Error ? e.message : 'Request failed') }
    finally { setBusy(false) }
  }

  function selectMode(nextMode: 'text'|'image') {
    if (busy || nextMode === mode) return
    setMode(nextMode)
    setNotice('')
  }

  return <div className="app-shell">
    <StudioBackground />
    <aside className="sidebar">
      <div className="brand"><div className="brand-mark"><Cuboid size={21}/></div><span>polygen<span className="brand-dot">.</span></span></div>
      <div className="nav-label">WORKSPACE</div>
      <button className={`nav-item ${tab==='create'?'active':''}`} aria-current={tab==='create'?"page":undefined} onClick={()=>setTab('create')}><WandSparkles size={17}/> Create</button>
      <button className={`nav-item ${tab==='library'?'active':''}`} aria-current={tab==='library'?"page":undefined} onClick={()=>setTab('library')}><FolderOpen size={17}/> Asset library <span className="nav-count">{assets.length}</span></button>
      <button className={`nav-item ${tab==='foundry'?'active':''}`} aria-current={tab==='foundry'?"page":undefined} onClick={()=>setTab('foundry')}><Layers3 size={17}/> AI Model Foundry</button>
    </aside>

    <main className="main">
      <header className="topbar"><div className="breadcrumbs">Workspace <span>/</span> <b>{tab==='create'?'Create':tab==='library'?'Asset library':'AI Model Foundry'}</b></div><div className="top-actions"><div className={`api-status ${health}`}><i/>{health==='online'?'API connected':health==='offline'?'API offline':'Checking API'}</div><button className="icon-button" title="Help" onClick={()=>setNotice('Describe your asset, submit it, then inspect completed outputs in your library.')}><CircleHelp size={18}/></button></div></header>

      {tab==='create' ? <div className="content">
        <section className="page-heading"><div><div className="eyebrow"><Sparkles size={13}/> GENERATIVE 3D WORKSPACE</div><h1>Bring your ideas <span>into 3D.</span></h1><p>Describe it. Generate it. Make it yours.</p></div></section>
        <section className="studio-grid">
          <div className="left-column">
            <div className="panel prompt-panel"><div className="panel-heading"><div className="step-icon">{mode==='text'?<WandSparkles size={17}/>:<ImagePlus size={17}/>}</div><div><h2>{mode==='text'?'Describe your asset':'Upload a reference image'}</h2><p>{mode==='text'?'Be specific about shape, style, materials and mood.':'Use one clear view of the object you want to turn into 3D.'}</p></div></div>
              <div className="mode-switch" role="group" aria-label="Generation mode">
                <button type="button" aria-pressed={mode==='text'} className={mode==='text'?'active':''} onClick={()=>selectMode('text')} disabled={busy}><WandSparkles size={14}/> Text-to-3D</button>
                <button type="button" aria-pressed={mode==='image'} className={mode==='image'?'active':''} onClick={()=>selectMode('image')} disabled={busy}><ImagePlus size={14}/> Image-to-3D</button>
              </div>
              {mode==='text' ? <>
                <textarea aria-label="Asset description" value={prompt} onChange={e=>setPrompt(e.target.value)} placeholder="A stylized ancient stone golem with moss growing across its shoulders, hand-painted textures…" maxLength={1200}/>
                <div className="prompt-footer"><span>{prompt.length}/1200 characters</span><button className="subtle-button" onClick={()=>setPrompt('')}>Clear</button></div>
                <div className="examples-label">TRY AN EXAMPLE</div><div className="example-list">{examples.map(x=><button key={x} onClick={()=>setPrompt(x)}>{x}<ArrowUpRight size={13}/></button>)}</div>
              </> : <div className="image-input">
                {imagePreview ? <div className="image-preview"><img src={imagePreview} alt="Reference upload preview"/><div className="image-preview-meta"><b>{imageFile?.name}</b><small>{imageFile ? `${(imageFile.size/1024/1024).toFixed(2)} MB · ${imageFile.type || 'image'}` : ''}</small></div><button type="button" className="image-remove" title="Remove image" onClick={()=>{setImageFile(null);if(imageInputRef.current)imageInputRef.current.value='';setNotice('Image removed. Upload another reference image.')}}><X size={15}/></button></div> : <label className="image-dropzone"><ImagePlus size={28}/><b>Choose a reference image</b><span>PNG, JPG or WebP · up to 10 MB</span><input ref={imageInputRef} type="file" accept="image/png,image/jpeg,image/webp" onChange={event=>{const file=event.target.files?.[0];if(!file){setImageFile(null);return}const error=validateImageFile(file);if(error){setImageFile(null);event.target.value='';setNotice(error);return}setImageFile(file);setNotice('Reference image ready. Generate a 3D asset when ready.')}}/></label>}
                <p className="image-guidance">Shap-E image300M reconstructs a single 3D object from one reference view. Use a clear, isolated subject.</p>
              </div>}
              <button className="generate-button" onClick={generate} disabled={busy||(mode==='text'?!isPromptValid(prompt):!imageFile)}><span>{busy?<LoaderCircle className="spin" size={17}/>:<Sparkles size={17}/>}</span>{busy?'Submitting…':mode==='text'?'Generate 3D asset':'Generate from image'}</button>
              <div className="provider-note">{health==='checking'?'Checking connection…':health==='offline'?'API unavailable. Retrying automatically.':providerReady?'ZeroGPU configured · '+storageMode+' storage':'Cloud generation is not configured.'}</div>
            </div>
            <div className="panel jobs-panel"><div className="section-title"><div><h2>Recent generations</h2><p>{health === 'offline' && jobs.length ? 'Offline · Last known status' : 'Your latest asset requests'}</p></div><button className="text-button" onClick={refresh}>Refresh <Activity size={13}/></button></div>
              {jobs.length===0 && health!=='online' ? connectionState('generations') : jobs.length===0?<div className="empty-state"><div className="empty-icon"><Box size={20}/></div><b>No generations yet</b><span>Your submitted jobs will appear here.</span></div>:<div className="job-list" aria-live="polite">{jobs.slice(0,5).map(job=><div className="job-row" key={job.id}><div className="job-thumb">{job.input_type==='image'?<ImagePlus size={18}/>:<Cuboid size={18}/>}</div><div className="job-info"><b>{job.input_type==='image'?(job.image_filename??job.prompt):job.prompt}</b><small>{job.input_type==='image'?'image → 3D':'text → 3D'} · {job.provider} · {new Date(job.created_at).toLocaleString()}</small>{job.status==='failed' && job.error && <small className="job-error">{job.error}</small>}</div><span className={`job-status ${job.status}`}>{jobLabels[job.status] ?? job.status}</span></div>)}</div>}
            </div>
          </div>
          <div className="right-column"><div className="panel viewport-panel"><div className="viewport-head"><div><b>3D VIEWPORT</b></div><div className="viewport-actions">Drag to orbit · Pinch or scroll to zoom</div></div><Viewport modelUrl={activeAssetUrl} /><div className="viewport-foot"><div><span className="muted-label">ACTIVE MODEL</span><b>{activeAsset?.name ?? 'Preview object'}</b></div><div><span className="muted-label">FORMAT</span><b>GLB / GLTF</b></div><div><span className="muted-label">SOURCE</span><b>{activeAsset ? 'Library' : 'Demo'}</b></div></div></div>
          </div>
        </section>
      </div> : tab==='library' ? <div className="content library-content"><div className="library-heading"><div><div className="eyebrow"><FolderOpen size={13}/> YOUR COLLECTION</div><h1>Asset library</h1><p>All your generated 3D assets, in one place.</p></div><div className="library-tools"><button className="secondary-button" onClick={()=>setTab('create')}><Plus size={16}/> New generation</button></div></div><div className="panel library-panel"><div className="library-toolbar"><div className="library-count" aria-live="polite"><b>{visibleAssets.length} of {assets.length} assets</b><span> · Stored in this workspace</span></div><div className="library-filters"><label className="search-box"><Search size={15}/><input aria-label="Search assets" value={assetSearch} onChange={event=>setAssetSearch(event.target.value)} placeholder="Search assets…" /></label><label className="library-filter"><span>Quality</span><select aria-label="Filter by quality" value={qualityFilter} onChange={event=>setQualityFilter(event.target.value as AssetQualityFilter)}><option value="all">All quality</option><option value="strong">Strong</option><option value="review">Review</option><option value="attention">Needs attention</option><option value="unavailable">Unavailable</option></select></label><label className="library-filter"><span>Sort</span><select aria-label="Sort assets" value={assetSort} onChange={event=>setAssetSort(event.target.value as AssetSort)}><option value="newest">Newest</option><option value="oldest">Oldest</option><option value="name">Name A–Z</option><option value="quality">Quality</option></select></label></div></div>{assets.length===0 && health!=='online' ? connectionState('assets') : assets.length===0?<div className="library-empty"><div className="empty-icon"><Box size={24}/></div><h3>Your library is waiting</h3><p>Once a generation provider produces an asset, it will show up here.</p><button className="secondary-button" onClick={()=>setTab('create')}><Sparkles size={15}/> Create your first asset</button></div>:visibleAssets.length===0?<div className="library-empty library-no-results"><div className="empty-icon"><Search size={22}/></div><h3>No matching assets</h3><p>Try another search or change the quality filter.</p><button className="secondary-button" onClick={()=>{setAssetSearch('');setQualityFilter('all');setAssetSort('newest')}}>Clear filters</button></div>:<div className="asset-grid">{visibleAssets.map(a=><div className="asset-card" key={a.id}><button className="asset-open" onClick={()=>{setSelectedAssetId(a.id);setTab('create')}}><div className="asset-art"><Cuboid size={36}/></div><b>{a.name}</b><small>{a.format} · {(a.size_bytes/1024).toFixed(1)} KB · {a.storage ?? 'local'}</small></button>{a.mesh_validation ? <div className="asset-validation"><div><span>Meshes</span><b>{a.mesh_validation.mesh_count}</b></div><div><span>Vertices</span><b>{a.mesh_validation.vertex_count.toLocaleString()}</b></div><div><span>Faces</span><b>{a.mesh_validation.face_count.toLocaleString()}</b></div><small className={a.mesh_validation.is_watertight ? 'validation-good' : 'validation-note'}>{a.mesh_validation.is_watertight ? 'Watertight mesh' : 'Open mesh surface'}</small></div> : <small className="validation-note">Validation unavailable</small>}


{a.quality_report?.available ? (
  <div className="asset-quality">
    <div className="quality-heading">
      <span>GEOMETRY QUALITY</span>
      <div className="quality-grade">
        <b className="quality-score">{a.quality_report.score ?? "—"}</b>
        <span>/100</span>
        <span>{a.quality_report.grade ?? "Unrated"}</span>
      </div>
    </div>

    <div className="quality-meta">
      <div><span>COMPONENTS</span><b>{a.quality_report.connected_component_count ?? "—"}</b></div>
      <div><span>WATERTIGHT</span><b>{a.quality_report.watertight_mesh_count ?? "—"} / {a.quality_report.mesh_count ?? "—"}</b></div>
      <div><span>VERTICES</span><b>{(a.quality_report.vertex_count ?? 0).toLocaleString()}</b></div>
      <div><span>FACES</span><b>{(a.quality_report.face_count ?? 0).toLocaleString()}</b></div>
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
    {a.quality_report?.message ?? "Quality analysis unavailable for this asset"}
  </small>
)}
<a className="asset-download" href={`${API}/assets/${a.id}/download`}>Download GLB <Download size={12}/></a></div>)}</div>}</div></div> : <Suspense fallback={<div className="content"><div className="panel" role="status">Loading AI Model Foundry…</div></div>}><FoundryStudio apiBase={API} /></Suspense>}
      {notice && <div className="notice" role="status"><span>{notice}</span><button aria-label="Dismiss message" onClick={()=>setNotice('')}><X size={18}/></button></div>}
    </main>
  </div>
}

