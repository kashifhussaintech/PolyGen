import * as THREE from 'three'

export async function createPolyGenRenderer(
  props: { canvas: HTMLCanvasElement; compact: boolean; forceWebGL: boolean; onDeviceLost: () => void },
): Promise<THREE.WebGLRenderer> {
  if (props.compact || props.forceWebGL || !('gpu' in navigator)) {
    return new THREE.WebGLRenderer({
      canvas: props.canvas, alpha: true, antialias: true, powerPreference: 'default'
    })
  }
  try {
    const { WebGPURenderer } = await import('three/webgpu')

    const renderer = new WebGPURenderer({
      canvas: props.canvas,
      alpha: true, antialias: true,
      powerPreference: 'low-power',
    } as never)

    renderer.onDeviceLost = info => {
      if (!props.canvas.isConnected) return
      console.warn('[PolyGen GPU] Device lost, switching to WebGL:', info.reason)
      props.onDeviceLost()
    }
    await renderer.init()
    console.info('[PolyGen GPU] Renderer initialized:', getRendererBackend(renderer))

    return renderer as unknown as THREE.WebGLRenderer
  } catch (error) {
    console.warn('[PolyGen GPU] Using WebGL fallback:', error)

    return new THREE.WebGLRenderer({
      canvas: props.canvas,
      alpha: true, antialias: true,
      powerPreference: 'low-power',
    })
  }
}

export function supportsContactShadows(renderer: unknown): boolean {
  return (renderer as { isWebGLRenderer?: boolean } | null)?.isWebGLRenderer === true
}

export function getRendererBackend(
  renderer: unknown,
): 'webgpu' | 'webgl' | 'unknown' {
  if (
    renderer &&
    typeof renderer === 'object' &&
    'isWebGPURenderer' in renderer &&
    (renderer as { isWebGPURenderer?: boolean }).isWebGPURenderer
  ) {
    // Three's WebGPURenderer may initialize its own WebGL2 backend.
    const { backend } = renderer as { backend?: { isWebGLBackend?: boolean } }
    return backend?.isWebGLBackend ? 'webgl' : 'webgpu'
  }

  if (supportsContactShadows(renderer)) return 'webgl'

  return 'unknown'
}
