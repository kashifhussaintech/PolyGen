import { useEffect, useState } from 'react'
import {
  detectGPUCapabilities,
  type GPUCapabilityResult,
} from '../gpu/GPUCapabilities'
import {
  runGPUComputeProbe,
  type GPUComputeResult,
} from '../gpu/GPUCompute'

type Props = {
  rendererBackend: string
}

export default function GPUDiagnostics({ rendererBackend }: Props) {
  const [capabilities, setCapabilities] = useState<GPUCapabilityResult | null>(null)
  const [compute, setCompute] = useState<GPUComputeResult | null>(null)
  const [running, setRunning] = useState(false)

  useEffect(() => {
    let active = true

    void detectGPUCapabilities().then((result) => {
      if (active) setCapabilities(result)
    })

    return () => {
      active = false
    }
  }, [])

  async function testCompute() {
    setRunning(true)
    setCompute(null)

    try {
      setCompute(await runGPUComputeProbe())
    } finally {
      setRunning(false)
    }
  }

  return (
    <section className="gpu-diagnostics" aria-label="GPU diagnostics">
      <div className="gpu-diagnostics-heading">
        <b>GPU diagnostics</b>
        <span className="gpu-renderer-label">
          Renderer: {rendererBackend.toUpperCase()}
        </span>
      </div>

      <div className="gpu-diagnostics-grid">
        <div>
          <small>WebGPU API</small>
          <b>{capabilities ? (capabilities.apiAvailable ? 'Available' : 'Unavailable') : 'Checking…'}</b>
        </div>
        <div>
          <small>GPU adapter</small>
          <b>{capabilities ? (capabilities.adapterAvailable ? 'Detected' : 'Not detected') : 'Checking…'}</b>
        </div>
        <div>
          <small>Secure context</small>
          <b>{capabilities ? (capabilities.secureContext ? 'Yes' : 'No') : 'Checking…'}</b>
        </div>
      </div>

      {capabilities?.adapterInfo?.description && (
        <p className="gpu-detail">{capabilities.adapterInfo.description}</p>
      )}

      {capabilities && !capabilities.adapterAvailable && (
        <p className="gpu-detail">{capabilities.reason}</p>
      )}

      <button
        type="button"
        className="gpu-test-button"
        onClick={testCompute}
        disabled={running || !capabilities?.adapterAvailable}
      >
        {running ? 'Running GPU compute…' : 'Run GPU compute test'}
      </button>

      {compute && (
        <div className="gpu-compute-result" role="status">
          <b>{compute.verified ? 'Compute verified' : 'Compute not verified'}</b>
          <span>{compute.message}</span>
          {compute.output && (
            <code>Output: [{compute.output.join(', ')}]</code>
          )}
          {compute.durationMs !== undefined && (
            <small>Dispatch and readback: {compute.durationMs} ms</small>
          )}
        </div>
      )}
    </section>
  )
}
