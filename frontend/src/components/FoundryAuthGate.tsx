import { useEffect, useState } from 'react'
import type { FormEvent, PropsWithChildren } from 'react'
import {
  clearSession,
  loadCurrentUser,
  saveSession,
  signOut,
  type PolyGenAuthTokens,
  type PolyGenUser,
} from '../lib/auth'
import './FoundryAuthGate.css'

type Props = PropsWithChildren<{ apiBase: string }>

export default function FoundryAuthGate({ apiBase, children }: Props) {
  const [user, setUser] = useState<PolyGenUser | null>(null)
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [checking, setChecking] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void loadCurrentUser(apiBase).then(nextUser => {
      if (active) setUser(nextUser)
    }).catch(() => {
      if (active) {
        clearSession()
        setUser(null)
      }
    }).finally(() => {
      if (active) setChecking(false)
    })
    return () => { active = false }
  }, [apiBase])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const response = await fetch(apiBase.replace(/\/$/, '') + '/auth/' + mode, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(
          mode === 'register'
            ? { email: email.trim(), password, display_name: displayName.trim() }
            : { email: email.trim(), password },
        ),
      })
      const body = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(typeof body?.detail === 'string' ? body.detail : 'Authentication failed (' + response.status + ')')
      }
      const tokens = body as PolyGenAuthTokens
      saveSession(tokens)
      setUser(tokens.user)
      setPassword('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not connect to the PolyGen API')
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
      <div className="foundry-auth-mark">PG</div>
      <p className="foundry-auth-eyebrow">POLYGEN AI MODEL FOUNDRY</p>
      <h2 id="foundry-auth-title">{mode === 'login' ? 'Sign in to your workspace' : 'Create your Foundry account'}</h2>
      <p className="foundry-auth-description">
        Secure access to projects, datasets, experiments, model artifacts and automations.
      </p>
      {error && <div className="foundry-auth-error" role="alert">{error}</div>}
      <form onSubmit={submit}>
        {mode === 'register' && (
          <label>
            <span>Display name</span>
            <input value={displayName} onChange={event => setDisplayName(event.target.value)} autoComplete="name" maxLength={120} required />
          </label>
        )}
        <label>
          <span>Email</span>
          <input type="email" value={email} onChange={event => setEmail(event.target.value)} autoComplete="email" maxLength={320} required />
        </label>
        <label>
          <span>Password</span>
          <input type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete={mode === 'login' ? 'current-password' : 'new-password'} minLength={mode === 'register' ? 12 : 1} maxLength={256} required />
        </label>
        {mode === 'register' && <small>Use at least 12 characters. Keep your password private.</small>}
        <button type="submit" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Create account'}</button>
      </form>
      <p className="foundry-auth-switch">
        {mode === 'login' ? 'New to PolyGen?' : 'Already have an account?'}
        <button type="button" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError('') }}>
          {mode === 'login' ? 'Create an account' : 'Sign in'}
        </button>
      </p>
    </section>
  )
}
