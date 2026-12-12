import { expect, it } from 'vitest'
import { privateApi } from './server'

it('connects to the chosen secure API root', () => {
  expect(privateApi('https://studio.example.org:8443/api/')).toBe('https://studio.example.org:8443/api')
  expect(privateApi('https://studio.example.org')).toBe('https://studio.example.org/api')
})
it.each(['http://example.org', 'https://user:pass@host/', 'https://example.org/?secret=1',
  'https://example.org/#another', 'https://host/folder/api', 'file:///api', '/api'])('rejects unsafe addresses %s', value => {
  expect(() => privateApi(value)).toThrow()
})
