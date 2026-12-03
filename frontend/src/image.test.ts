import { describe, expect, it } from 'vitest'
import { MAX_IMAGE_BYTES, validateImageFile } from './image'

describe('validateImageFile', () => {
  it('accepts supported image formats', () => {
    expect(validateImageFile({ name: 'photo.png', size: 1024, type: 'image/png' })).toBeNull()
    expect(validateImageFile({ name: 'photo.jpg', size: 1024, type: 'image/jpeg' })).toBeNull()
    expect(validateImageFile({ name: 'photo.webp', size: 1024, type: 'image/webp' })).toBeNull()
  })

  it('falls back to the filename extension when the MIME type is missing', () => {
    expect(validateImageFile({ name: 'photo.webp', size: 1024, type: '' })).toBeNull()
  })

  it('rejects unsupported and empty files', () => {
    expect(validateImageFile({ name: 'photo.gif', size: 1024, type: 'image/gif' })).toMatch(/PNG/)
    expect(validateImageFile({ name: 'photo.png', size: 0, type: 'image/png' })).toMatch(/empty/)
  })

  it('rejects files larger than 10 MB', () => {
    expect(validateImageFile({ name: 'photo.png', size: MAX_IMAGE_BYTES + 1, type: 'image/png' })).toMatch(/10 MB/)
  })
})
