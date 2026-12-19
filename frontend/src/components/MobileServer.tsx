import { Wordmark } from './Account'
import { useState, type FormEvent } from 'react'
import { clearSession } from '../lib/auth'
import { checkStudioServer, SERVER_KEY } from '../server'

export function MobileServer() {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const value = String(new FormData(event.currentTarget).get('server'))
    setError('')
    setBusy(true)
    try {
      const base = await checkStudioServer(value)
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
      <div className="foundry-auth-mark"><Wordmark /></div>
      <h2>Connect to Studio</h2>
      <p>Use your own private HTTPS API server. Check the domain before signing in.</p>
      <form onSubmit={connect}>
        <label>Server URL<input name="server" required type="url" autoComplete="off"
          placeholder="https://studio.example.com" pattern="https://.*" readOnly={busy} /></label>
        {error && <div role="alert" className="foundry-auth-error">{error}</div>}
        <button type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Check connection'}</button>
      </form>
    </section>
  </main>
}
