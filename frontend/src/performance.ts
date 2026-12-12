import type { Job } from './types'

export function nextRefresh(jobs: Job[], failures: number) {
  if (failures) return Math.min(60_000, 3000 * 2 ** Math.min(5, failures - 1))
  return jobs.some(job => job.status === 'queued' || job.status === 'running') ? 2000 : 30000
}

// One active refresh. An explicit refresh during a request queues a single full follow-up.
export function scheduleRefresh(load: (full: boolean, signal: AbortSignal) => Promise<Job[]>) {
  let timer: number | undefined
  let pending = false
  let active: AbortController | null = null
  let failures = 0
  let disposed = false
  async function run(full = true) {
    window.clearTimeout(timer)
    if (disposed || document.hidden) return
    if (active) { pending = true; return }
    const controller = new AbortController()
    active = controller
    let jobs: Job[] = []
    const timeout = window.setTimeout(() => controller.abort(), 15000)
    try {
      jobs = await load(full || failures > 0, controller.signal)
      failures = 0
    } catch {
      failures++
    } finally {
      window.clearTimeout(timeout)
      active = null
      if (!disposed && !document.hidden) {
        const immediate = pending
        pending = false
        const delay = nextRefresh(jobs, failures)
        timer = window.setTimeout(() => void run(immediate || delay >= 30000), immediate ? 0 : delay)
      }
    }
  }
  const visibility = () => {
    if (document.hidden) { window.clearTimeout(timer); active?.abort() }
    else void run()
  }
  document.addEventListener('visibilitychange', visibility)
  timer = window.setTimeout(() => void run(), 0)
  return {refresh: () => run(), stop: () => {
    disposed = true
    window.clearTimeout(timer)
    active?.abort()
    document.removeEventListener('visibilitychange', visibility)
  }}
}
