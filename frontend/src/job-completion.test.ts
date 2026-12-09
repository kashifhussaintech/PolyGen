import { describe, expect, it } from 'vitest'
import type { Job } from './types'
import { findNewlyCompletedJob, snapshotJobStatuses } from './job-completion'

function job(overrides: Partial<Job> = {}): Job {
  return {
    id: 'job-1',
    prompt: 'A low-poly robot',
    status: 'succeeded',
    provider: 'huggingface_space',
    created_at: '2026-12-09T00:00:00Z',
    asset_id: 'asset-1',
    ...overrides,
  }
}

describe('generation completion selection', () => {
  it('selects an asset when its job first becomes successful', () => {
    const previous = { 'job-1': 'running' as const }
    expect(findNewlyCompletedJob([job()], previous)?.asset_id).toBe('asset-1')
  })

  it('does not reselect an already completed job during later polling', () => {
    const previous = { 'job-1': 'succeeded' as const }
    expect(findNewlyCompletedJob([job()], previous)).toBeNull()
  })

  it('ignores failed, queued, and running jobs', () => {
    const jobs = [
      job({ id: 'failed', status: 'failed', asset_id: null }),
      job({ id: 'queued', status: 'queued', asset_id: null }),
      job({ id: 'running', status: 'running', asset_id: null }),
    ]
    expect(findNewlyCompletedJob(jobs, {})).toBeNull()
  })

  it('snapshots the latest statuses for the next polling cycle', () => {
    expect(snapshotJobStatuses([job(), job({ id: 'job-2', status: 'running' })])).toEqual({
      'job-1': 'succeeded',
      'job-2': 'running',
    })
  })
})
