export const SERVER_KEY = 'polygen.server.v1'
export const allowLocalhostServer = import.meta.env.VITE_POLYGEN_ALLOW_LOCALHOST === '1'

function isLoopbackHost(hostname: string) {
  return hostname === '127.0.0.1' || hostname === 'localhost'
}

export function privateApi(value: string) {
  const url = new URL(value.trim())
  const allowedProtocol =
    url.protocol === 'https:' ||
    (allowLocalhostServer && url.protocol === 'http:' && isLoopbackHost(url.hostname))
  if (!allowedProtocol || url.username || url.password || url.search || url.hash ||
    !['/', '/api', '/api/'].includes(url.pathname)) {
    throw new Error(
      allowLocalhostServer
        ? 'Use an HTTPS address, or http://127.0.0.1:<port> for local USB debugging.'
        : 'Use an HTTPS server address without credentials, queries or extra paths.',
    )
  }
  return url.origin + '/api'
}

export async function checkStudioServer(value: string, request = fetch) {
  const base = privateApi(value)
  const options: RequestInit = {
    signal: AbortSignal.timeout(10000), cache: 'no-store', redirect: 'error', credentials: 'omit',
  }
  const health = await request(base + '/health', options)
  if (!health.ok) throw new Error('Studio health check failed')
  const body = await health.json()
  if (body?.service === 'polygen-api' && body.status === 'healthy') return base

  // The current API returns just "ok". Check that the owner endpoint is
  // present and requires authentication before saving this server.
  if (body === 'ok') {
    const owner = await request(base + '/auth/me', options)
    if (owner.status === 401 && (await owner.json())?.detail === 'Authentication required') {
      return base
    }
  }
  throw new Error('Unrecognized Studio API')
}
