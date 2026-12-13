import { expect, it } from 'vitest'
import { getRendererBackend, supportsContactShadows } from './GPURenderer'

it.each([
  [{ isWebGLRenderer: true }, 'webgl', true],
  [{ isWebGPURenderer: true, backend: { isWebGPUBackend: true } }, 'webgpu', false],
  [{ isWebGPURenderer: true, backend: { isWebGLBackend: true } }, 'webgl', false],
  [null, 'unknown', false],
] as const)('reports the backend and compatible shadow pass for %j', (renderer, backend, shadows) => {
  expect(getRendererBackend(renderer)).toBe(backend)
  expect(supportsContactShadows(renderer)).toBe(shadows)
})
