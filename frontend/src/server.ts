export const SERVER_KEY = 'polygen.server.v1'

export function privateApi(value: string) {
  const url = new URL(value.trim())
  if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash ||
    !['/', '/api', '/api/'].includes(url.pathname)) {
    throw new Error('Use an HTTPS server address without credentials, queries or extra paths.')
  }
  return url.origin + '/api'
}
