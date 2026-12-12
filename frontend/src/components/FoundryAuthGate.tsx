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
import { Cuboid, Eye, EyeOff } from 'lucide-react'
import './FoundryAuthGate.css'
import { isAndroid, usbStudio } from '../apiBase'
import { SERVER_KEY } from '../server'

export default function FoundryAuthGate({apiBase, children}: PropsWithChildren<{apiBase:string}>) {
  const [user, setUser] = useState<PolyGenUser | null>(null)
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [visible, setVisible] = useState(false)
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
    if (mode === 'register' && !displayName.trim()) {
      setError('Enter a display name using more than spaces.')
      return
    }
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
        const fallback = response.status === 429
          ? 'Too many attempts. Wait a moment and try again.'
          : response.status === 422 ? 'Check your email and the required fields.'
          : 'Could not authenticate. Please try again.'
        throw new Error(typeof responseBody?.detail === 'string' ? responseBody.detail : fallback)
      }
      const tokens = responseBody as PolyGenAuthTokens
      saveSession(tokens)
      setVisible(false)
      setUser(tokens.user)
    } catch (cause) {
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
    <section className="foundry-auth-card" aria-labelledby="foundry-auth-title">
      <div className="foundry-auth-mark"><Cuboid aria-hidden="true" /></div>
      <p className="foundry-auth-eyebrow">POLYGEN AI MODEL FOUNDRY</p>
      <h2 id="foundry-auth-title">{mode === 'login' ? 'Sign in to your workspace' : 'Create your Foundry account'}</h2>
      {usbStudio && <p className="server-choice">USB · Keep your PC connected and the Studio server running.</p>}
      {isAndroid && !usbStudio && <p className="server-choice">{new URL(apiBase).host}
        <button type="button" disabled={busy} onClick={() => {
          clearSession()
          localStorage.removeItem(SERVER_KEY)
          location.reload()
        }}>Change server</button></p>}
      <p className="foundry-auth-description">
        Manage projects, datasets and training runs in one place.
      </p>
      {error && <div className="foundry-auth-error" role="alert">{error}</div>}
      <form onSubmit={submit} aria-busy={busy} onInput={() => setError('')}>
        {mode === 'register' && (
          <label>
            <span>Display name</span>
            <input value={displayName} onChange={event => setDisplayName(event.target.value)} autoComplete="name" maxLength={120} required />
          </label>
        )}
        <label>
          <span>Email</span>
          <input type="email" name="email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="username" minLength={5} maxLength={320} required />
        </label>
        <label>
          <span>Password</span>
          <input type="password" name="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'register' ? 12 : 1} maxLength={256} required />
        </label>
        {mode === 'login' && (
          <label>
            <span>Authenticator code</span>
            <input type="text" name="code" inputMode="numeric" value={code} onChange={event => setCode(event.target.value)} autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} placeholder="6-digit code" required />
          </label>
        )}
        {mode === 'register' && <small>Use 12 to 256 characters.</small>}
        <button type="submit" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
      </form>
      <p className="foundry-auth-switch">
        {mode === 'login' ? 'New to PolyGen?' : 'Already have an account?'}
        <button type="button" disabled={busy} onClick={() => { setPassword(''); setCode(''); setVisible(false); setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>
          {mode === 'login' ? 'Create an account' : 'Sign in'}
        </button>
      </p>
    </section>
  )
}