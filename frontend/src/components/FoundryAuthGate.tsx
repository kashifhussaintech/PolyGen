import { useEffect, useState } from 'react'
import type { FormEvent, PropsWithChildren } from 'react'
import { clearSession, loadCurrentUser, onSignOut, saveSession, signOut, type PolyGenUser } from '../lib/auth'
import './FoundryAuthGate.css'
import { isAndroid, usbStudio } from '../apiBase'
import { SERVER_KEY } from '../server'

export default function FoundryAuthGate({apiBase, children}: PropsWithChildren<{apiBase:string}>) {
  const [user, setUser] = useState<PolyGenUser | null>(null)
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
    form.reset()
    setBusy(true)
    setError('')
    try {
      const response = await fetch(apiBase + '/auth/login', {
        method:'POST', redirect:'error', signal:AbortSignal.timeout(15000), headers:{'Content-Type':'application/json'}, body
      })
      if (!response.ok) throw new Error(response.status === 429 ?
        'Too many attempts. Try again later.' : 'Check your credentials and use a fresh authenticator code.')
      const tokens = await response.json()
      saveSession(tokens)
      setUser(tokens.user)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not sign in')
    } finally { setBusy(false) }
  }

  if (checking) return <div role="status">Checking owner session…</div>
  if (user) return <>
    <div className="foundry-auth-toolbar">
      <strong>{user.display_name}</strong>
      <button onClick={() => void signOut(apiBase).catch(() => setError('Signed out locally. Server revocation could not be confirmed.'))}>Sign out</button>
    </div>
    {children}
  </>
  return <main className="foundry-auth-stage">
    <section className="foundry-auth-card">
      <p className="foundry-auth-eyebrow">POLYGEN AI MODEL FOUNDRY</p>
      <h2>Owner sign-in</h2>
      {usbStudio && <p className="server-choice">USB · Keep your PC connected and the Studio server running.</p>}
      {isAndroid && !usbStudio && <p className="server-choice">{new URL(apiBase).host}
        <button type="button" disabled={busy} onClick={() => {
          clearSession()
          localStorage.removeItem(SERVER_KEY)
          location.reload()
        }}>Change server</button></p>}
      <form onSubmit={submit}>
        <label>Email<input name="email" type="email" autoComplete="username" required maxLength={254}/></label>
        <label>Password<input name="password" type="password" autoComplete="current-password" required maxLength={256}/></label>
        <label>Authenticator code<input name="code" inputMode="numeric" autoComplete="one-time-code" required pattern="[0-9]{6}"/></label>
        {error && <div role="alert" className="foundry-auth-error">{error}</div>}
        <button type="submit" disabled={busy}>{busy ? 'Checking…' : 'Sign in'}</button>
      </form>
    </section>
  </main>
}
