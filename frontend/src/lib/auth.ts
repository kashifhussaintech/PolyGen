export type PolyGenUser = {
  id: string
  email: string
  display_name: string
  status: string
  created_at: string
}

export type PolyGenAuthTokens = {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
  expires_in: number
  user: PolyGenUser
}

const SESSION_KEY = 'polygen.auth.session.v1'

type StoredSession = {
  access_token: string
  refresh_token: string
  user: PolyGenUser
}

function readSession(): StoredSession | null {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY)
    if (!raw) return null
    const value = JSON.parse(raw) as StoredSession
    if (!value.access_token || !value.refresh_token || !value.user?.id) return null
    return value
  } catch {
    return null
  }
}

export function getStoredSession() {
  return readSession()
}

export function saveSession(tokens: PolyGenAuthTokens) {
  const session: StoredSession = {
    access_token: tokens.access_token,
    refresh_token: tokens.refresh_token,
    user: tokens.user,
  }
  window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
}

export function clearSession() {
  window.sessionStorage.removeItem(SESSION_KEY)
}

function endpoint(apiBase: string, path: string) {
  return apiBase.replace(/\/$/, '') + path
}

async function refreshSession(apiBase: string): Promise<string | null> {
  const session = readSession()
  if (!session?.refresh_token) return null

  let response: Response
  try {
    response = await fetch(endpoint(apiBase, '/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: session.refresh_token }),
    })
  } catch {
    return null
  }

  if (!response.ok) {
    clearSession()
    return null
  }

  try {
    const tokens = await response.json() as PolyGenAuthTokens
    saveSession(tokens)
    return tokens.access_token
  } catch {
    clearSession()
    return null
  }
}

export async function authenticatedFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
  apiBase: string,
): Promise<Response> {
  const session = readSession()
  const headers = new Headers(init.headers)
  if (session?.access_token) headers.set('Authorization', 'Bearer ' + session.access_token)

  const response = await fetch(input, { ...init, headers })
  if (response.status !== 401) return response

  const refreshedAccessToken = await refreshSession(apiBase)
  if (!refreshedAccessToken) return response

  const retryHeaders = new Headers(init.headers)
  retryHeaders.set('Authorization', 'Bearer ' + refreshedAccessToken)
  return fetch(input, { ...init, headers: retryHeaders })
}

export async function loadCurrentUser(apiBase: string): Promise<PolyGenUser | null> {
  const response = await authenticatedFetch(endpoint(apiBase, '/auth/me'), {}, apiBase)
  if (!response.ok) {
    clearSession()
    return null
  }
  return response.json() as Promise<PolyGenUser>
}

export async function signOut(apiBase: string) {
  let session = readSession()
  if (!session?.refresh_token) {
    clearSession()
    return
  }

  const logoutUrl = endpoint(apiBase, '/auth/logout')
  const refreshUrl = endpoint(apiBase, '/auth/refresh')

  try {
    let response = await fetch(logoutUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: 'Bearer ' + session.access_token,
      },
      body: JSON.stringify({ refresh_token: session.refresh_token }),
    })

    // A 401 may mean the access token expired. Rotate the refresh token first,
    // then revoke the new token; the old one has already been invalidated.
    if (response.status === 401) {
      const refreshedAccessToken = await refreshSession(apiBase)
      session = readSession()
      if (refreshedAccessToken && session?.refresh_token) {
        response = await fetch(logoutUrl, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: 'Bearer ' + refreshedAccessToken,
          },
          body: JSON.stringify({ refresh_token: session.refresh_token }),
        })
      }
    }
  } finally {
    clearSession()
  }
}
