export type GPUCapabilityResult = {
  apiAvailable: boolean
  adapterAvailable: boolean
  secureContext: boolean
  reason: string
  adapterInfo?: {
    vendor?: string
    architecture?: string
    device?: string
    description?: string
  }
}

type GPUAdapterLike = {
  info?: {
    vendor?: string
    architecture?: string
    device?: string
    description?: string
  }
}

type GPUApiLike = {
  requestAdapter: () => Promise<GPUAdapterLike | null>
}

export async function detectGPUCapabilities(): Promise<GPUCapabilityResult> {
  if (typeof navigator === 'undefined' || typeof window === 'undefined') {
    return {
      apiAvailable: false,
      adapterAvailable: false,
      secureContext: false,
      reason: 'Browser environment unavailable',
    }
  }

  const secureContext = window.isSecureContext
  const gpu = (navigator as Navigator & { gpu?: GPUApiLike }).gpu

  if (!gpu) {
    return {
      apiAvailable: false,
      adapterAvailable: false,
      secureContext,
      reason: 'WebGPU API is not available in this browser',
    }
  }

  try {
    const adapter = await gpu.requestAdapter()

    if (!adapter) {
      return {
        apiAvailable: true,
        adapterAvailable: false,
        secureContext,
        reason: 'No compatible WebGPU adapter found',
      }
    }

    return {
      apiAvailable: true,
      adapterAvailable: true,
      secureContext,
      reason: 'GPU adapter detected',
      adapterInfo: adapter.info
        ? {
            vendor: adapter.info.vendor,
            architecture: adapter.info.architecture,
            device: adapter.info.device,
            description: adapter.info.description,
          }
        : undefined,
    }
  } catch (error) {
    return {
      apiAvailable: true,
      adapterAvailable: false,
      secureContext,
      reason: error instanceof Error
        ? error.message
        : 'GPU initialization failed',
    }
  }
}
