import type { Job } from './types'

/**
 * Returns a completed generation only when its status has newly transitioned
 * to succeeded. This prevents periodic polling from overriding a user's
 * manually selected asset on every refresh.
 */
export function findNewlyCompletedJob(
  jobs: Job[],
  previousStatuses: Record<string, Job['status']>,
): Job | null {
  return jobs.find(
    job => job.status === 'succeeded'
      && Boolean(job.asset_id)
      && previousStatuses[job.id] !== 'succeeded',
  ) ?? null
}

export function snapshotJobStatuses(jobs: Job[]): Record<string, Job['status']> {
  return Object.fromEntries(jobs.map(job => [job.id, job.status]))
}
