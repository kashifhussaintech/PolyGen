import { expect, it, vi, afterEach } from 'vitest'
import type { Job } from './types'
import { nextRefresh, scheduleRefresh } from './performance'

afterEach(() => {vi.useRealTimers(); vi.unstubAllGlobals()})
it('polls active jobs promptly and backs off while idle or offline', () => {
  expect(nextRefresh([{status:'running'} as Job],0)).toBe(2000)
  expect(nextRefresh([],0)).toBe(30000)
  expect(nextRefresh([],3)).toBe(12000)
  expect(nextRefresh([],100)).toBe(60000)
})
it('merges overlapping refreshes, pauses when hidden and cleans up', async () => {
  vi.useFakeTimers()
  vi.stubGlobal('window', globalThis)
  const doc = Object.assign(new EventTarget(),{hidden:false})
  vi.stubGlobal('document',doc)
  let release = () => {}
  const busy = new Promise<void>(resolve => {release=resolve})
  const load = vi.fn(async () => {await busy;return []})
  const task = scheduleRefresh(load)
  await vi.advanceTimersByTimeAsync(2)
  await task.refresh()
  await task.refresh()
  expect(load).toHaveBeenCalledTimes(1)
  release()
  await vi.advanceTimersByTimeAsync(5)
  expect(load).toHaveBeenCalledTimes(2)
  doc.hidden=true
  doc.dispatchEvent(new Event('visibilitychange'))
  await vi.advanceTimersByTimeAsync(80000)
  expect(load).toHaveBeenCalledTimes(2)
  doc.hidden=false
  doc.dispatchEvent(new Event('visibilitychange'))
  expect(load).toHaveBeenCalledTimes(3)
  task.stop()
  await vi.advanceTimersByTimeAsync(80000)
  expect(load).toHaveBeenCalledTimes(3)
})
