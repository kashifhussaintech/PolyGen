import * as THREE from 'three'

export async function createPolyGenRenderer(
  props: { canvas: HTMLCanvasElement; compact: boolean },
): Promise<THREE.WebGLRenderer> {
  if (props.compact || !('gpu' in navigator)) {
    return new THREE.WebGLRenderer({
      canvas: props.canvas, antialias: !props.compact, powerPreference: 'default'
    })
  }
  try {
    const { WebGPURenderer } = await import('three/webgpu')

    const renderer = new WebGPURenderer({
      canvas: props.canvas,
      antialias: true,
      powerPreference: 'low-power',
    } as never)

    await renderer.init()
    console.info('[PolyGen GPU] WebGPU initialized')

    return renderer as unknown as THREE.WebGLRenderer
  } catch (error) {
    console.warn('[PolyGen GPU] Using WebGL fallback:', error)

    return new THREE.WebGLRenderer({
      canvas: props.canvas,
      antialias: true,
      powerPreference: 'low-power',
    })
  }
}

export function getRendererBackend(
  renderer: unknown,
): 'webgpu' | 'webgl' | 'unknown' {
  if (
    renderer &&
    typeof renderer === 'object' &&
    'isWebGPURenderer' in renderer &&
    (renderer as { isWebGPURenderer?: boolean }).isWebGPURenderer
  ) return 'webgpu'

  if (
    renderer &&
    typeof renderer === 'object' &&
    'isWebGLRenderer' in renderer &&
    (renderer as { isWebGLRenderer?: boolean }).isWebGLRenderer
  ) return 'webgl'

  return 'unknown'
}
