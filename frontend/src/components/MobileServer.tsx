import { useState, type FormEvent } from 'react'
import { clearSession } from '../lib/auth'
import { privateApi, SERVER_KEY } from '../server'

export function MobileServer() {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = String(new FormData(event.currentTarget).get('server'))
    setBusy(true)
    try {
      const base = privateApi(value)
      const response = await fetch(base + '/health', {
        signal: AbortSignal.timeout(10000), cache:'no-store', redirect:'error', credentials:'omit'
      })
      const body = await response.json()
      if (!response.ok || body.service !== 'polygen-api' || body.status !== 'healthy') throw new Error()
      clearSession()
      localStorage.setItem(SERVER_KEY,base)
      window.location.reload()
    } catch {
      setError('Cannot reach PolyGen. Check your HTTPS address, certificate and private network connection.')
      setBusy(false)
    }
  }
  return <main className="foundry-auth-stage">
    <section className="foundry-auth-card">
      <p className="foundry-auth-eyebrow">POLYGEN / ANDROID</p>
      <h2>Connect your Studio</h2>
      <p>Use your own private HTTPS API server. Check the domain before signing in.</p>
      <form onSubmit={connect}>
        <label>Server URL<input name="server" required type="url" autoComplete="off"
          placeholder="https://studio.example.com" pattern="https://.*" /></label>
        {error && <div role="alert" className="foundry-auth-error">{error}</div>}
        <button type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Check connection'}</button>
      </form>
    </section>
  </main>
}
