import { describe, expect, it } from 'vitest'
import { isPromptValid } from './prompt'

describe('isPromptValid', () => {
  it('accepts a useful prompt', () => expect(isPromptValid('A low-poly robot')).toBe(true))
  it('rejects blank and too-short prompts', () => {
    expect(isPromptValid('   ')).toBe(false)
    expect(isPromptValid('tiny')).toBe(false)
  })
  it('enforces the maximum prompt length', () => expect(isPromptValid('a'.repeat(1201))).toBe(false))
})
