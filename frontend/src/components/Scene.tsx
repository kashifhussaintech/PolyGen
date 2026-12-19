import { Suspense, useCallback, memo, useEffect, useRef, useState } from 'react'
import type { OrbitControls as OrbitControlsType } from 'three-stdlib'
import { Canvas, useThree } from '@react-three/fiber'
import { createPolyGenRenderer, getRendererBackend } from '../gpu/GPURenderer'
import GPUDiagnostics from './GPUDiagnostics'
import { Bounds, Center, Shadow, AdaptiveDpr, OrbitControls } from '@react-three/drei'

import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import type { Group } from 'three'

import { Box, Grid2X2, RotateCcw, Scan, Triangle } from 'lucide-react'
import { SampleModel, type Sample } from './SampleModels'

function disposeScene(scene: Group) {
  scene.traverse((object) => {
    if (
      'geometry' in object &&
      object.geometry &&
      typeof object.geometry === 'object' &&
      'dispose' in object.geometry
    ) {
      ;(object.geometry as { dispose(): void }).dispose()
    }
    if (!('material' in object) || !object.material) return
    const materials = Array.isArray(object.material) ? object.material : [object.material]
    materials.forEach((material) => {
      for (const value of Object.values(material)) {
        if (value && typeof value === 'object' && 'isTexture' in value) {
          ;(value as { isTexture: boolean; dispose(): void }).dispose()
        }
      }
      material.dispose()
    })
  })
}

function GeneratedModel({
  url,
  wireframe,
  onProgress,
  onError,
  onReady,
}: {
  url: string
  wireframe: boolean
  onProgress: (percent: number | null) => void
  onError: () => void
  onReady: () => void
}) {
  const [scene, setScene] = useState<Group>()
  useEffect(() => {
    let active = true
    let loaded: Group | undefined
    onProgress(null)
    new GLTFLoader().load(
      url,
      (result) => {
        if (!active) return disposeScene(result.scene)
        loaded = result.scene
        setScene(loaded)
        onReady()
      },
      (event) => {
        if (active)
          onProgress(event.total > 0 ? Math.min(100, Math.floor((event.loaded * 100) / event.total)) : null)
      },
      () => {
        if (active) onError()
      },
    )
    return () => {
      active = false
      if (loaded) disposeScene(loaded)
    }
  }, [url, onProgress, onReady, onError])

  const invalidate = useThree((state) => state.invalidate)
  useEffect(() => {
    if (!scene) return
    scene.traverse((object) => {
      if (!('material' in object) || !object.material) return
      const materials = Array.isArray(object.material) ? object.material : [object.material]
      materials.forEach((material) => {
        if ('wireframe' in material && material.wireframe !== wireframe) {
          material.wireframe = wireframe
          material.needsUpdate = true
        }
      })
    })
    invalidate()
  }, [scene, wireframe, invalidate])

  if (!scene) return null
  return (
    <Bounds fit clip observe margin={1.3}>
      <Center>
        <primitive object={scene} />
      </Center>
    </Bounds>
  )
}

const compact = window.matchMedia('(pointer: coarse), (max-width: 760px)').matches

// Reserve room for the toolbars on short phones and narrow portrait views.
function FrameSample() {
  const { camera, size, invalidate } = useThree()
  useEffect(() => {
    if (!('isPerspectiveCamera' in camera) || !size.width || !size.height) return
    const scale = Math.min(size.height / Math.max(size.height - 132, 110), 2.1)
    const visible = Math.max(4.4, (4.15 * size.height) / size.width, 2.65 * scale)
    camera.fov = (360 / Math.PI) * Math.atan(visible / 19.2)
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, size.height, size.width, invalidate])
  return null
}

function Scene({
  modelUrl,
  sample,
  expanded,
  onExpand,
}: {
  modelUrl?: string
  sample: Sample
  expanded: boolean
  onExpand: () => void
}) {
  const [grid, setGrid] = useState(false)
  const controls = useRef<OrbitControlsType>(null)

  const [wireframe, setWireframe] = useState(false)
  const [forceWebGL, setForceWebGL] = useState(false)
  const [rendererBackend, setRendererBackend] = useState<'webgpu' | 'webgl' | 'unknown'>('unknown')

  const [retryCount, setRetryCount] = useState(0)
  const [status, setStatus] = useState<'loading' | 'failed' | 'ready'>('loading')
  const [progress, setProgress] = useState<number | null>(null)
  const onProgress = useCallback((value: number | null) => {
    setStatus('loading')
    setProgress(value)
  }, [])
  const onError = useCallback(() => setStatus('failed'), [])
  const onReady = useCallback(() => setStatus('ready'), [])

  function resetCamera() {
    controls.current?.reset()
  }

  return (
    <>
      <div className="scene-stage" data-model-state={modelUrl ? status : 'placeholder'}>
        <Canvas
          key={(forceWebGL ? 'webgl' : 'auto') + (modelUrl ? '-asset' : '-sample')}
          camera={{ position: [-4.8, 3.35, 7.6], fov: modelUrl ? 36 : 23 }}
          frameloop="demand"
          dpr={[1, compact ? 1.35 : 1.5]}
          performance={{ min: 0.72, debounce: 180 }}
          gl={(props) =>
            createPolyGenRenderer({
              canvas: props.canvas as HTMLCanvasElement,
              compact,
              forceWebGL,
              onDeviceLost: () => setForceWebGL(true),
            })
          }
          onCreated={({ gl }) => setRendererBackend(getRendererBackend(gl))}
        >
          <hemisphereLight args={['#fffaf2', '#b9a795', 1.45]} />
          <directionalLight position={[3, 6, 5]} intensity={2.1} />
          <directionalLight position={[-4, 2, -2]} intensity={1.15} />
          <AdaptiveDpr />
          <Suspense fallback={null}>
            {!modelUrl && <FrameSample />}
            {modelUrl ? (
              <GeneratedModel
                key={JSON.stringify([modelUrl, retryCount])}
                url={modelUrl}
                wireframe={wireframe}
                onProgress={onProgress}
                onError={onError}
                onReady={onReady}
              />
            ) : (
              <SampleModel sample={sample} wireframe={wireframe} />
            )}
          </Suspense>
          {!wireframe && !modelUrl && (
            <group position={[0, -1.06, 0]}>
              <Shadow
                position={[0, 0.005, 0]}
                scale={[sample === 'camera' ? 4.8 : 3.3, 2.3, 1]}
                opacity={0.42}
                color="#463122"
              />
              <Shadow position={[0, 0, 0]} scale={[6.8, 4.4, 1]} opacity={0.19} color="#594435" />
            </group>
          )}
          {grid && <gridHelper args={[16, 32, '#99877a', '#d4c8b9']} position={[0, -1.07, 0]} />}
          <OrbitControls
            ref={controls}
            regress
            makeDefault
            enableDamping
            dampingFactor={0.08}
            enablePan
            minDistance={1.5}
            maxDistance={modelUrl ? 100 : 20}
          />
        </Canvas>

        {modelUrl && status === 'loading' && (
          <div className="model-state" role="status">
            Loading model{progress === null ? '…' : ` ${progress}%`}
          </div>
        )}
        {modelUrl && status === 'failed' && (
          <div className="model-state" role="alert">
            Could not load this model.
            <button
              type="button"
              onClick={() => {
                onProgress(null)
                setRetryCount((n) => n + 1)
              }}
            >
              Retry
            </button>
          </div>
        )}
        <div className="view-actions">
          <button
            type="button"
            aria-label="Ground grid"
            title="Ground grid"
            aria-pressed={grid}
            onClick={() => setGrid(!grid)}
          >
            <Grid2X2 size={17} />
          </button>
          <button type="button" aria-label="Reset view" title="Reset view" onClick={resetCamera}>
            <RotateCcw size={17} />
          </button>
          <button
            type="button"
            aria-label={expanded ? 'Close enlarged view' : 'Enlarge view'}
            title={expanded ? 'Close enlarged view' : 'Enlarge view'}
            onClick={onExpand}
          >
            <Scan size={19} />
          </button>
        </div>
        <div className="scene-inspector" role="group" aria-label="Display mode">
          <button type="button" onClick={() => setWireframe(false)} aria-pressed={!wireframe}>
            <Box size={16} />
            Solid
          </button>
          <button type="button" onClick={() => setWireframe(true)} aria-pressed={wireframe}>
            <Triangle size={16} />
            Wireframe
          </button>
        </div>
      </div>
      <details className="diagnostics">
        <summary>GPU diagnostics</summary>
        <GPUDiagnostics rendererBackend={rendererBackend} />
      </details>
    </>
  )
}
export default memo(Scene)
