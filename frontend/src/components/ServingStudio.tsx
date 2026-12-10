import { useEffect, useState } from 'react'
import { authenticatedFetch } from '../lib/auth'

type Version = { id: string; version: number; artifact_uri?: string }

async function request(api: string, path: string, init?: RequestInit) {
  const response = await authenticatedFetch(api + path, init, api)
  const body = await response.json()
  if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Request failed')
  return body
}

function Deployment({ api, path }: { api: string; path: string }) {
  const [events, setEvents] = useState<{action: string; created_at: string; actor_id: string}[]>([])
  const [confirmWithdraw, setConfirmWithdraw] = useState(false)
  const [features, setFeatures] = useState<string[] | null>(null)
  const [values, setValues] = useState<Record<string, string>>({})
  const [result, setResult] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  useEffect(() => {
    let active = true
    request(api, path + '/deployment').then(body => { if (active) { setFeatures(body.features); setEvents(body.events) } })
      .catch(e => { if (active) setError(e.message) }).finally(() => { if (active) setBusy(false) })
    return () => { active = false }
  }, [api, path])

  async function submit() {
    setBusy(true)
    setError('')
    setResult('')
    try {
      if (features) {
        const inputs = Object.fromEntries(features.map(name => [name, Number(values[name])]))
        const body = await request(api, path + '/predict', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(inputs),
        })
        setResult(String(body.prediction))
      } else {
        await request(api, path + '/deploy', { method: 'POST' })
        await refreshDeployment()
      }
    } catch (e) { setError(e instanceof Error ? e.message : 'Serving request failed') }
    finally { setBusy(false) }
  }
  async function refreshDeployment() {
    const body = await request(api, path + '/deployment')
    setFeatures(body.features)
    setEvents(body.events)
  }

  async function withdraw() {
    setBusy(true)
    setError('')
    try {
      await request(api, path + '/deployment', { method: 'DELETE' })
      setConfirmWithdraw(false)
      setResult('')
      await refreshDeployment()
    } catch (e) { setError(e instanceof Error ? e.message : 'Withdrawal failed') }
    finally { setBusy(false) }
  }

  return <><form className="foundry-run-form" onSubmit={e => { e.preventDefault(); void submit() }}>
    {features?.map(name => <label key={name} className="foundry-field">
      <span>{name}</span><input type="number" step="any" required value={values[name] ?? ''}
        onChange={e => { setValues({ ...values, [name]: e.target.value }); setResult('') }} />
    </label>)}
    <button className="foundry-run-submit" disabled={busy}>{features ? 'Predict' : 'Deploy version'}</button>
    {result !== '' && <output>Prediction: {result}</output>}
    {error && <p role="alert">{error}</p>}
  </form>
    {features && <div className="foundry-serving-actions">
      {confirmWithdraw ? <>
        <span>Stop predictions for this version?</span>
        <button type="button" disabled={busy} onClick={() => void withdraw()}>Confirm withdrawal</button>
        <button type="button" disabled={busy} onClick={() => setConfirmWithdraw(false)}>Keep serving</button>
      </> : <button type="button" disabled={busy} onClick={() => setConfirmWithdraw(true)}>Withdraw deployment</button>}
    </div>}
    {events.length > 0 && <details><summary>Deployment history</summary>
      <ul>{events.map((e, i) => <li key={i}>{e.created_at} UTC · {e.action} · {e.actor_id}</li>)}</ul>
    </details>}
  </>
}

function Versions({ api, model }: { api: string; model: string }) {
  const [versions, setVersions] = useState<Version[]>([])
  const [version, setVersion] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const path = '/foundry/models/' + encodeURIComponent(model) + '/versions'
  useEffect(() => {
    let active = true
    request(api, path).then(body => {
      if (!active) return
      const items = (body.items as Version[]).filter(v => v.artifact_uri?.endsWith('/served-tree.json'))
      setVersions(items)
      setVersion(items[0]?.id ?? '')
    }).catch(e => { if (active) setError(e.message) }).finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [api, path])
  if (error) return <p role="alert">{error}</p>
  if (loading) return <p role="status">Loading model versions…</p>
  if (!versions.length) return <p>Queue a serving tree in Experiments, then promote its successful run.</p>
  return <><label className="foundry-field"><span>Promoted version</span>
    <select value={version} onChange={e => setVersion(e.target.value)}>
      {versions.map(v => <option key={v.id} value={v.id}>Version {v.version}</option>)}
    </select></label><Deployment key={version} api={api} path={path + '/' + encodeURIComponent(version)} /></>
}

export default function ServingStudio({ api, models }: { api: string; models: {id: string; name: string}[] }) {
  const [selected, setSelected] = useState('')
  const model = models.some(m => m.id === selected) ? selected : models[0]?.id
  return <section className="foundry-panel foundry-registry">
    <h2>Model serving</h2>
    {model ? <><label className="foundry-field"><span>Registered model</span>
      <select value={model} onChange={e => setSelected(e.target.value)}>
        {models.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
      </select></label><Versions key={model} api={api} model={model}/></> : <p>Register a model in this workspace to get started.</p>}
  </section>
}
