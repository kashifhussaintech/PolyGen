import { Wordmark } from './Account'
import { useState, type FormEvent } from 'react'
import { clearSession } from '../lib/auth'
import { allowLocalhostServer, checkStudioServer, SERVER_KEY } from '../server'

const USB_LOCAL_URL = 'http://127.0.0.1:8017'

export function MobileServer() {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function connectTo(rawUrl: string) {
    if (busy) return
    setError('')
    setBusy(true)
    try {
      const base = await checkStudioServer(rawUrl)
      clearSession()
      localStorage.setItem(SERVER_KEY, base)
      window.location.reload()
    } catch (err) {
      const msg = err instanceof Error && err.message ? err.message : 'Cannot reach PolyGen.'
      setError(`${msg} Check that the backend is running and adb reverse is active.`)
      setBusy(false)
    }
  }

  function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = String(new FormData(event.currentTarget).get('server') ?? '')
    void connectTo(value)
  }

  return <main className="foundry-auth-stage">
    <section className="foundry-auth-card">
      <div className="foundry-auth-mark"><Wordmark /></div>
      <h2>Connect to Studio</h2>
      <p>
        {allowLocalhostServer
          ? 'Connect to your USB local backend (http://127.0.0.1:8017) or a private HTTPS API server.'
          : 'Use your own private HTTPS API server. Check the domain before signing in.'}
      </p>
      <form onSubmit={connect}>
        <label>Server URL<input name="server" required type="url" autoComplete="off"
          defaultValue={allowLocalhostServer ? USB_LOCAL_URL : ''}
          placeholder={allowLocalhostServer ? USB_LOCAL_URL : 'https://studio.example.com'}
          pattern={allowLocalhostServer ? undefined : 'https://.*'}
          readOnly={busy} /></label>
        {error && <div role="alert" className="foundry-auth-error">{error}</div>}
        <button type="submit" disabled={busy}>{busy ? 'Connecting…' : 'Check connection'}</button>
        {allowLocalhostServer && (
          <button type="button" disabled={busy} onClick={() => void connectTo(USB_LOCAL_URL)}
            style={{ marginTop: 8, background: '#26211e', color: '#fff' }}>
            {busy ? 'Connecting…' : 'Connect USB Local Studio (127.0.0.1:8017)'}
          </button>
        )}
      </form>
    </section>
  </main>
}
