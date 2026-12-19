import { useEffect, useState } from 'react'
import type { FormEvent, PropsWithChildren } from 'react'
import {
  clearSession,
  loadCurrentUser,
  onSignOut,
  saveSession,
  signOut,
  type PolyGenAuthTokens,
  type PolyGenUser,
} from '../lib/auth'
import { Cuboid } from 'lucide-react'
import './FoundryAuthGate.css'
import { isAndroid, usbStudio } from '../apiBase'
import { SERVER_KEY } from '../server'

function UsbConnection({ apiBase }: { apiBase: string }) {
  const [state, setState] = useState<'checking' | 'online' | 'offline'>('checking')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    const controller = new AbortController()
    const timer = window.setTimeout(() => controller.abort(), 7000)
    setState('checking')
    async function probe() {
      try {
        const response = await fetch(apiBase + '/health', {
          cache: 'no-store', credentials: 'omit', redirect: 'error', signal: controller.signal,
        })
        const ok = response.ok && await response.json() === 'ok'
        if (active) setState(ok ? 'online' : 'offline')
      } catch {
        if (active) setState('offline')
      } finally {
        window.clearTimeout(timer)
      }
    }
    void probe()
    return () => { active = false; window.clearTimeout(timer); controller.abort() }
  }, [apiBase, attempt])
  return (
    <p className="server-choice" role="status">
      {state === 'checking' && 'Checking USB connection…'}
      {state === 'online' && 'USB connected. Keep the computer terminal open.'}
      {state === 'offline' && 'No USB connection. Reconnect the cable and restart the USB script on your computer. '}
      {state !== 'checking' && <button type="button" onClick={() => setAttempt(n => n + 1)}>Check again</button>}
    </p>
  )
}

export default function FoundryAuthGate({apiBase, children}: PropsWithChildren<{apiBase:string}>) {
  const [user, setUser] = useState<PolyGenUser | null>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [checking, setChecking] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    const remove = onSignOut(() => setUser(null))
    loadCurrentUser(apiBase).then(next => {
      if (active) setUser(next)
    }).catch(() => {if(active) clearSession()}).finally(() => {if(active) setChecking(false)})
    return () => { active = false; remove() }
  }, [apiBase])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const body = JSON.stringify(Object.fromEntries(new FormData(form)))
    setBusy(true)
    setError('')
    try {
      const response = await fetch(apiBase + '/auth/login', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(15000), headers:{'Content-Type':'application/json'}, body
      })
      const responseBody = await response.json().catch(() => ({}))
      if (!response.ok) {
        if (response.status === 429) {
          throw new Error('Too many sign-in attempts. Wait 15 minutes before trying again.')
        }
        if (response.status === 401) {
          throw new Error('Check your owner email and password. Wait for the next PolyGen code. Codes used during recovery cannot be reused. If this continues, check that your phone and computer clocks agree.')
        }
        const fallback = response.status === 422 ? 'Check your email and the required fields.'
          : 'Could not authenticate. Please try again.'
        throw new Error(typeof responseBody?.detail === 'string' ? responseBody.detail : fallback)
      }
      const tokens = responseBody as PolyGenAuthTokens
      saveSession(tokens)
      setUser(tokens.user)
    } catch (cause) {
      setCode('')
      setError(cause instanceof TypeError ? 'Cannot reach PolyGen. Check your connection and try again.' : cause instanceof Error ? cause.message : 'Could not connect to the PolyGen API')
    } finally {
      setBusy(false)
    }
  }

  async function handleSignOut() {
    setBusy(true)
    try {
      await signOut(apiBase)
    } catch {
      clearSession()
    } finally {
      setUser(null)
      setPassword('')
      setCode('')
      setBusy(false)
    }
  }

  if (checking) {
    return <div className="foundry-auth-loading" role="status">Restoring secure Foundry session…</div>
  }

  if (user) {
    return (
      <div className="foundry-auth-shell">
        <div className="foundry-auth-toolbar">
          <div><strong>{user.display_name}</strong><span>{user.email}</span></div>
          <button type="button" onClick={() => void handleSignOut()} disabled={busy}>Sign out</button>
        </div>
        {children}
      </div>
    )
  }

  return (
    <main className="foundry-auth-stage">
      <section className="foundry-auth-card" aria-labelledby="foundry-auth-title">
        <a href="/" aria-label="PolyGen home" className="foundry-auth-mark"><Cuboid aria-hidden="true" /></a>
        <p className="foundry-auth-eyebrow">POLYGEN AI MODEL FOUNDRY</p>
        <h2 id="foundry-auth-title">Sign in to your workspace</h2>
        {usbStudio && <UsbConnection apiBase={apiBase} />}
        {isAndroid && !usbStudio && <p className="server-choice">{new URL(apiBase).host}
          <button type="button" disabled={busy} onClick={() => {
            clearSession()
            localStorage.removeItem(SERVER_KEY)
            location.reload()
          }}>Change server</button></p>}
        <p className="foundry-auth-description">
          Use your PolyGen owner email and password. Open your authenticator app for a fresh six-digit PolyGen code.
        </p>
        {error && <div className="foundry-auth-error" role="alert">{error}</div>}
        <form onSubmit={submit} aria-busy={busy} onInput={() => setError('')}>
          <label>
            <span>Email</span>
            <input type="email" name="email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="username" minLength={5} maxLength={320} required />
          </label>
          <label>
            <span>Password</span>
            <input type="password" name="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="current-password" minLength={1} maxLength={256} required />
          </label>
          <label>
            <span>Authenticator code</span>
            <input type="text" name="code" inputMode="numeric" value={code} onChange={event => setCode(event.target.value)} autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} placeholder="6-digit code" required />
          </label>
          <button type="submit" disabled={busy}>{busy ? 'Please wait…' : 'Sign in'}</button>
        </form>
        <footer className="footer"><a href="/privacy">Privacy Policy</a><a href="/terms">Terms</a></footer>
      </section>
    </main>
  )
}