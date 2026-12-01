export type GPUComputeResult = {
  supported: boolean
  verified: boolean
  backend: 'webgpu' | 'unavailable' | 'error'
  input?: number[]
  output?: number[]
  durationMs?: number
  message: string
}

type ComputeDevice = {
  createShaderModule: (descriptor: { code: string }) => any
  createBuffer: (descriptor: {
    size: number
    usage: number
    mappedAtCreation?: boolean
  }) => any
  createComputePipeline: (descriptor: any) => any
  createBindGroup: (descriptor: any) => any
  createCommandEncoder: () => any
  queue: {
    writeBuffer: (buffer: any, offset: number, data: ArrayBuffer) => void
    submit: (commands: any[]) => void
    onSubmittedWorkDone: () => Promise<void>
  }
  destroy: () => void
}

type GPUApi = {
  requestAdapter: () => Promise<{
    requestDevice: () => Promise<ComputeDevice>
  } | null>
}

const SHADER = `
struct Values {
  data: array<u32>,
}

@group(0) @binding(0)
var<storage, read_write> values: Values;

@compute @workgroup_size(4)
fn main(@builtin(global_invocation_id) id: vec3u) {
  if (id.x < 4u) {
    values.data[id.x] = values.data[id.x] + 1u;
  }
}
`

export async function runGPUComputeProbe(): Promise<GPUComputeResult> {
  const gpu = (navigator as Navigator & { gpu?: GPUApi }).gpu

  if (!gpu) {
    return {
      supported: false,
      verified: false,
      backend: 'unavailable',
      message: 'WebGPU compute is unavailable in this browser.',
    }
  }

  let device: ComputeDevice | undefined

  try {
    const adapter = await gpu.requestAdapter()

    if (!adapter) {
      return {
        supported: false,
        verified: false,
        backend: 'unavailable',
        message: 'No compatible GPU adapter was found.',
      }
    }

    device = await adapter.requestDevice()

    const input = new Uint32Array([1, 2, 3, 4])
    const storage = device.createBuffer({
      size: input.byteLength,
      usage: 0x0080 | 0x0008 | 0x0004,
    })
    const readback = device.createBuffer({
      size: input.byteLength,
      usage: 0x0001 | 0x0008,
    })

    device.queue.writeBuffer(storage, 0, input.buffer)

    const shader = device.createShaderModule({ code: SHADER })
    const pipeline = device.createComputePipeline({
      layout: 'auto',
      compute: { module: shader, entryPoint: 'main' },
    })

    const bindGroup = device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: [{ binding: 0, resource: { buffer: storage } }],
    })

    const started = performance.now()
    const encoder = device.createCommandEncoder()
    const pass = encoder.beginComputePass()

    pass.setPipeline(pipeline)
    pass.setBindGroup(0, bindGroup)
    pass.dispatchWorkgroups(1)
    pass.end()

    encoder.copyBufferToBuffer(storage, 0, readback, 0, input.byteLength)
    device.queue.submit([encoder.finish()])

    await device.queue.onSubmittedWorkDone()
    await readback.mapAsync(1)

    const output = Array.from(
      new Uint32Array(readback.getMappedRange().slice(0)),
    )

    readback.unmap()

    const expected = [2, 3, 4, 5]
    const verified = output.every((value, index) => value === expected[index])

    storage.destroy()
    readback.destroy()

    return {
      supported: true,
      verified,
      backend: 'webgpu',
      input: Array.from(input),
      output,
      durationMs: Number((performance.now() - started).toFixed(2)),
      message: verified
        ? 'GPU compute dispatch verified successfully.'
        : 'GPU compute ran, but the output did not match the expected values.',
    }
  } catch (error) {
    return {
      supported: true,
      verified: false,
      backend: 'error',
      message: error instanceof Error ? error.message : 'GPU compute failed.',
    }
  } finally {
    device?.destroy()
  }
}
