export type PolyGenUser = {
  id: string
  email: string
  display_name: string
  status: string
  created_at: string
}

export type PolyGenAuthTokens = {
  access_token: string
  expires_in: number
  user: PolyGenUser
}

const SESSION_KEY = 'polygen.owner.v2'
const EXPIRED = 'polygen:signout'
export function readSession(): PolyGenAuthTokens | null {
  try {
    const data = JSON.parse(sessionStorage.getItem(SESSION_KEY) || 'null')
    return data?.access_token && data?.user?.id ? data : null
  } catch { return null }
}
export function saveSession(tokens: PolyGenAuthTokens) {
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(tokens))
}
export function clearSession() {
  sessionStorage.removeItem(SESSION_KEY)
  sessionStorage.removeItem('polygen.auth.session.v1')
  window.dispatchEvent(new Event(EXPIRED))
}
export function onSignOut(handle: () => void) {
  window.addEventListener(EXPIRED, handle)
  return () => window.removeEventListener(EXPIRED, handle)
}
export async function authenticatedFetch(input: RequestInfo | URL, init: RequestInit = {}, apiBase: string) {
  const url = new URL(input instanceof Request ? input.url : input.toString(), location.href)
  const base = new URL(apiBase, location.href)
  if (url.origin !== base.origin || !url.pathname.startsWith(base.pathname.replace(/\/$/, '') + '/')) {
    throw new Error('Outside PolyGen API')
  }
  const session = readSession()
  const headers = new Headers(init.headers)
  if (session) headers.set('Authorization', 'Bearer ' + session.access_token)
  const response = await fetch(input, {...init, headers, cache:'no-store', redirect:'error'})
  if (response.status === 401 && session && readSession()?.access_token === session.access_token) clearSession()
  return response
}
export async function loadCurrentUser(apiBase: string): Promise<PolyGenUser | null> {
  if (!readSession()) return null
  const response = await authenticatedFetch(apiBase + '/auth/me', {}, apiBase)
  if (!response.ok && response.status !== 401) throw new Error('Studio temporarily unavailable')
  return response.ok ? response.json() : null
}
export async function signOut(apiBase: string) {
  try {
    const response = await authenticatedFetch(apiBase + '/auth/logout', {method:'POST'}, apiBase)
    if (!response.ok && response.status !== 401) throw new Error('Sign-out not confirmed')
  } finally { clearSession() }
}
