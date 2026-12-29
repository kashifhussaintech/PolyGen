import { useEffect, useRef, useState } from 'react'
import type { FormEvent, PropsWithChildren } from 'react'
import {
  clearSession,
  loadCurrentUser,
  onSignOut,
  saveSession,
  signOut,
  type PolyGenUser,
} from '../lib/auth'
import { Cuboid } from 'lucide-react'
import './FoundryAuthGate.css'
import { isAndroid, usbStudio } from '../apiBase'
import { signIn, SignInError, usbReachable } from '../lib/studioLogin'
import { SERVER_KEY } from '../server'

function UsbConnection({ apiBase, busy }: { apiBase: string, busy: boolean }) {
  const [state, setState] = useState<'checking' | 'online' | 'offline'>('checking')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    if (busy) return
    let current: AbortController | undefined
    let timer: number | undefined
    function stop() {
      window.clearTimeout(timer)
      current?.abort()
      current = undefined
    }
    async function probe() {
      stop()
      if (document.hidden) return
      const controller = new AbortController()
      current = controller
      const online = await usbReachable(apiBase, controller)
      if (current !== controller) return
      setState(online ? 'online' : 'offline')
      timer = window.setTimeout(probe, online ? 15000 : 4000)
    }
    function refresh() {
      setState('checking')
      void probe()
    }
    refresh()
    window.addEventListener('focus', refresh)
    document.addEventListener('visibilitychange', refresh)
    return () => {
      window.removeEventListener('focus', refresh)
      document.removeEventListener('visibilitychange', refresh)
      stop()
    }
  }, [apiBase, attempt, busy])
  return (
    <p className="server-choice usb-status" role="status" data-state={busy ? 'checking' : state}>
      <span>{busy ? 'Contacting Studio…' : state === 'checking' ? 'Checking USB connection…'
        : state === 'online' ? 'USB connected. Keep the PC terminal open.'
        : 'USB offline. Reconnect the cable and keep the PC launcher running. Checking again automatically.'}</span>
      {!busy && state !== 'checking' && <button type="button" onClick={() => setAttempt(n => n + 1)}>Check again</button>}
    </p>
  )
}

export default function FoundryAuthGate({apiBase, children}: PropsWithChildren<{apiBase:string}>) {
  const [user, setUser] = useState<PolyGenUser | null>(null)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const demo = import.meta.env.VITE_POLYGEN_DEMO_AUTH === '1' && !isAndroid
  const [checking, setChecking] = useState(true)
  const signingIn = useRef(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    const remove = onSignOut(() => { window.clearTimeout(retry); setUser(null) })
    let retry: number | undefined
    async function restore() {
      try {
        const next = await loadCurrentUser(apiBase)
        if (active) { setUser(next); setError('') }
      } catch {
        if (active) {
          setError('Cannot reach Studio. Retrying your session in 5 seconds.')
          retry = window.setTimeout(restore, 5000)
        }
      } finally { if (active) setChecking(false) }
    }
    void restore()
    return () => { active = false; window.clearTimeout(retry); remove() }
  }, [apiBase])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || signingIn.current) return
    const form = event.currentTarget
    const body = JSON.stringify(Object.fromEntries(new FormData(form)))
    signingIn.current = true
    setBusy(true)
    setError('')
    try {
      const tokens = await signIn(apiBase, body, usbStudio)
      try {
        saveSession(tokens)
      } catch {
        throw new SignInError('Signed in, but the app could not save your session. Reopen PolyGen and use a fresh code.')
      }
      setPassword('')
      setCode('')
      setUser(tokens.user)
    } catch (cause) {
      setCode('')
      setError(cause instanceof SignInError ? cause.message : 'Unable to sign in. Reopen PolyGen and try again.')
    } finally {
      signingIn.current = false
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
      <section className={usbStudio ? 'foundry-auth-card usb-login' : 'foundry-auth-card'} aria-labelledby="foundry-auth-title">
        <a href="/" aria-label="PolyGen home" className="foundry-auth-mark"><Cuboid aria-hidden="true" /></a>
        <p className="foundry-auth-eyebrow">POLYGEN AI MODEL FOUNDRY</p>
        <h2 id="foundry-auth-title">Sign in to your workspace</h2>
        {usbStudio && <UsbConnection apiBase={apiBase} busy={busy} />}
        {isAndroid && !usbStudio && <p className="server-choice">{new URL(apiBase).host}
          <button type="button" disabled={busy} onClick={() => {
            clearSession()
            localStorage.removeItem(SERVER_KEY)
            location.reload()
          }}>Change server</button></p>}
        <p className="foundry-auth-description">
          {usbStudio ? 'Use your owner account and a fresh six-digit PolyGen code.'
            : 'Use your PolyGen owner email and password. Open your authenticator app for a fresh six-digit PolyGen code.'}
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
            <input
              type="text"
              name="code"
              inputMode="numeric"
              value={code}
              onChange={event => setCode(event.target.value)}
              autoComplete="one-time-code"
              pattern={demo ? '([0-9]{6})?' : '[0-9]{6}'}
              maxLength={6}
              placeholder={demo ? 'Optional for local demo' : '6-digit code'}
              required={!demo}
            />
          </label>
          <button type="submit" disabled={busy}>{busy ? 'Please wait…' : 'Sign in'}</button>
        </form>
        <footer className="footer"><a href="/privacy">Privacy Policy</a><a href="/terms">Terms</a></footer>
      </section>
    </main>
  )
}
