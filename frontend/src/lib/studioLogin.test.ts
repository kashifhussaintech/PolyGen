import { afterEach, expect, it, vi } from 'vitest'
import { signIn, usbReachable } from './studioLogin'

const api = 'https://127.0.0.1:8843/api'
const body = JSON.stringify({ email: 'fixture@example.test', code: '123456' })
const session = { user: { id: 'fixture' }, access_token: 'test-session' }

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('requires fresh USB health before sending a single login request', async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json('ok')).mockResolvedValueOnce(Response.json(session))
  vi.stubGlobal('fetch', request)
  vi.stubGlobal('AbortSignal', undefined)
  await expect(signIn(api, body, true)).resolves.toEqual(session)
  expect(request).toHaveBeenCalledTimes(2)
  expect(request.mock.calls[0][0]).toBe(api + '/health')
  expect(request.mock.calls[0][1].body).toBeUndefined()
  expect(request.mock.calls[1][0]).toBe(api + '/auth/login')
  expect(request.mock.calls[1][1]).toMatchObject({ method: 'POST', body, credentials: 'omit', redirect: 'error' })
})

it('ignores a previous successful USB check after the cable drops', async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json('ok')).mockRejectedValueOnce(new TypeError('offline'))
  vi.stubGlobal('fetch', request)
  expect(await usbReachable(api)).toBe(true)
  await expect(signIn(api, body, true)).rejects.toThrow('not sent')
  expect(request.mock.calls.map(([url]) => url)).toEqual([api + '/health', api + '/health'])
})

it('never replays a sign-in when a POST response is lost', async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json('ok')).mockRejectedValueOnce(new TypeError('reset'))
  vi.stubGlobal('fetch', request)
  await expect(signIn(api, body, true)).rejects.toThrow('interrupted')
  expect(request).toHaveBeenCalledTimes(2)
})

it.each([[401, 'owner email'], [422, 'six-digit'], [429, '15 minutes'], [503, 'HTTP 503']] as const)(
  'distinguishes HTTP %i from a transport failure without disclosing response bodies', async (status, message) => {
    const request = vi.fn().mockResolvedValueOnce(Response.json({detail: 'internal'}, { status }))
    vi.stubGlobal('fetch', request)
    await expect(signIn('/api', body, false)).rejects.toThrow(message)
    expect(request.mock.calls[0][0]).toBe('/api/auth/login')
    expect(request).toHaveBeenCalledTimes(1)
  })

it('rejects a malformed success instead of saving an empty session', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(Response.json({})))
  await expect(signIn('/api', body, false)).rejects.toThrow('invalid sign-in response')
})

it('times out without retrying a pending login', async () => {
  vi.useFakeTimers()
  const request = vi.fn().mockImplementation((_url, options) => new Promise((_resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new Error('aborted')))
  }))
  vi.stubGlobal('fetch', request)
  const failed = expect(signIn('/api', body, false)).rejects.toThrow('timed out')
  await vi.advanceTimersByTimeAsync(15000)
  await failed
  expect(request).toHaveBeenCalledTimes(1)
})
