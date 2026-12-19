import { expect, it, vi } from 'vitest'
import { checkStudioServer, privateApi } from './server'

it('connects to the chosen secure API root', () => {
  expect(privateApi('https://studio.example.org:8443/api/')).toBe('https://studio.example.org:8443/api')
  expect(privateApi('https://studio.example.org')).toBe('https://studio.example.org/api')
})
it.each(['http://example.org', 'https://user:pass@host/', 'https://example.org/?secret=1',
  'https://example.org/#another', 'https://host/folder/api', 'file:///api', '/api'])('rejects unsafe addresses %s', value => {
  expect(() => privateApi(value)).toThrow()
})

const base = 'https://studio.example.org/api'
it('recognizes the current API without sending credentials or following redirects', async () => {
  const request = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json('ok'))
    .mockResolvedValueOnce(Response.json({ detail: 'Authentication required' }, { status: 401 }))
  expect(await checkStudioServer(base + '/', request)).toBe(base)
  expect(request.mock.calls.map(([url]) => url)).toEqual([base + '/health', base + '/auth/me'])
  for (const [, options] of request.mock.calls) {
    expect(options).toMatchObject({ credentials: 'omit', redirect: 'error', cache: 'no-store' })
    expect(options?.headers).toBeUndefined()
  }
})

it('accepts a healthy service-specific response without another request', async () => {
  const request = vi.fn<typeof fetch>().mockResolvedValueOnce(
    Response.json({ service: 'polygen-api', status: 'healthy' }))
  expect(await checkStudioServer(base, request)).toBe(base)
  expect(request).toHaveBeenCalledTimes(1)
})

it.each([200, 401, 404])('rejects generic health with an unrelated owner response (%i)', async status => {
  const request = vi.fn<typeof fetch>()
    .mockResolvedValueOnce(Response.json('ok'))
    .mockResolvedValueOnce(Response.json({ detail: 'Unknown service' }, { status }))
  await expect(checkStudioServer(base, request)).rejects.toThrow('Unrecognized')
})

it('rejects a failed health check even when its body says ok', async () => {
  const request = vi.fn<typeof fetch>().mockResolvedValueOnce(Response.json('ok', { status: 503 }))
  await expect(checkStudioServer(base, request)).rejects.toThrow('health check failed')
  expect(request).toHaveBeenCalledTimes(1)
})
