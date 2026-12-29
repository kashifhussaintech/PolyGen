import { Suspense, useCallback, memo, useEffect, useRef, useState } from 'react'
import type { OrbitControls as OrbitControlsType } from 'three-stdlib'
import { Canvas, useThree } from '@react-three/fiber'
import { createPolyGenRenderer, getRendererBackend } from '../gpu/GPURenderer'
import GPUDiagnostics from './GPUDiagnostics'
import { Bounds, Center, Shadow, AdaptiveDpr, OrbitControls } from '@react-three/drei'

import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { Mesh, MeshStandardMaterial, TOUCH, Vector3, type Group } from 'three'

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
  clay,
  onProgress,
  onError,
  onReady,
}: {
  url: string
  wireframe: boolean
  clay: boolean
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

  useEffect(() => {
    if (!scene || !clay) return
    const neutral = new MeshStandardMaterial({ color: '#e5d6c2', roughness: 0.76 })
    const restore: Array<() => void> = []
    scene.traverse((object) => {
      if (!(object instanceof Mesh)) return
      const original = object.material
      restore.push(() => {
        object.material = original
      })
      object.material = neutral
    })
    return () => {
      restore.forEach((fn) => fn())
      neutral.dispose()
    }
  }, [scene, clay])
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
  }, [scene, wireframe, clay, invalidate])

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
  const [clay, setClay] = useState(false)
  const [axes, setAxes] = useState(false)
  const [light, setLight] = useState(2.1)
  const [tools, setTools] = useState(false)
  const [paused, setPaused] = useState(document.hidden)
  const snapshot = useRef<() => void>(() => {})
  const started = useRef(0)
  const [elapsed, setElapsed] = useState<number>()
  useEffect(() => {
    const visibility = () => setPaused(document.hidden)
    const close = () => setTools(false)
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', key)
    window.addEventListener('close-viewer', close)
    document.addEventListener('visibilitychange', visibility)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('close-viewer', close)
      document.removeEventListener('visibilitychange', visibility)
    }
  }, [])
  const [forceWebGL, setForceWebGL] = useState(false)
  const [rendererBackend, setRendererBackend] = useState<'webgpu' | 'webgl' | 'unknown'>('unknown')

  const [retryCount, setRetryCount] = useState(0)
  const [status, setStatus] = useState<'loading' | 'failed' | 'ready'>('loading')
  const [progress, setProgress] = useState<number | null>(null)
  const onProgress = useCallback((value: number | null) => {
    if (value === null) started.current = performance.now()
    setStatus('loading')
    setProgress(value)
  }, [])
  const onError = useCallback(() => setStatus('failed'), [])
  const onReady = useCallback(() => { setStatus('ready'); setElapsed(Math.round(performance.now() - started.current)) }, [])

  const fittedDistance = useRef<number | undefined>(undefined)
  useEffect(() => { fittedDistance.current = undefined }, [modelUrl, expanded])
  function resetCamera() {
    orient(-4.8, 3.35, 7.6, fittedDistance.current)
  }

  function orient(x: number, y: number, z: number, fitted?: number) {
    const orbit = controls.current
    if (!orbit) return
    const camera = orbit.object
    const radius = fitted ?? orbit.getDistance()
    orbit.target.set(0, 0, 0)
    camera.position.copy(new Vector3(x, y, z).setLength(radius))
    orbit.update()
  }

  return (
    <>
      <div className={'scene-stage' + (expanded ? ' expanded' : '')} data-model-state={modelUrl ? status : 'placeholder'}>
        <Canvas
          key={(forceWebGL ? 'webgl' : 'auto') + (modelUrl ? '-asset' : '-sample')}
          camera={{ position: [-4.8, 3.35, 7.6], fov: modelUrl ? 36 : 23 }}
          frameloop={paused ? 'never' : 'demand'}
          dpr={[1, compact ? 1 : 1.5]}
          performance={{ min: 0.72, debounce: 180 }}
          gl={(props) =>
            createPolyGenRenderer({
              canvas: props.canvas as HTMLCanvasElement,
              compact,
              forceWebGL,
              onDeviceLost: () => setForceWebGL(true),
            })
          }
          onCreated={({ gl, scene, camera }) => {
            setRendererBackend(getRendererBackend(gl))
            snapshot.current = () => {
              gl.render(scene, camera)
              const link = document.createElement('a')
              link.download = 'PolyGen-view.png'
              link.href = gl.domElement.toDataURL('image/png')
              link.click()
            }
          }}
        >
          <hemisphereLight args={['#fffaf2', '#b9a795', 1.45]} />
          <directionalLight position={[3, 6, 5]} intensity={light} />
          <directionalLight position={[-4, 2, -2]} intensity={1.15} />
          <AdaptiveDpr />
          <Suspense fallback={null}>
            {!modelUrl && <FrameSample />}
            {modelUrl ? (
              <GeneratedModel
                key={JSON.stringify([modelUrl, retryCount])}
                url={modelUrl}
                wireframe={wireframe}
                clay={clay}
                onProgress={onProgress}
                onError={onError}
                onReady={onReady}
              />
            ) : (
              <SampleModel sample={sample} wireframe={wireframe} />
            )}
          </Suspense>
          {axes && <axesHelper args={[2]} />}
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
            touches={{ ONE: TOUCH.ROTATE, TWO: TOUCH.DOLLY_PAN }}
            ref={controls}
            onStart={() => { fittedDistance.current ??= controls.current?.getDistance() }}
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
          <button
            type="button"
            onClick={() => {
              setClay(false)
              setWireframe(false)
            }}
            aria-pressed={!wireframe && !clay}
          >
            <Box size={16} />
            Solid
          </button>
          <button
            type="button"
            onClick={() => {
              setClay(false)
              setWireframe(true)
            }}
            aria-pressed={wireframe}
          >
            <Triangle size={16} />
            Wireframe
          </button>
          <button type="button" aria-expanded={tools} onClick={() => setTools(!tools)}>
            Tools
          </button>
          {tools && (
            <div className="inspect-tools">
              <button
                type="button"
                aria-pressed={clay}
                onClick={() => {
                  setWireframe(false)
                  setClay(!clay)
                }}
              >
                {clay ? 'Original material' : 'Clay material'}
              </button>
              <button type="button" onClick={() => orient(0, 0, 1)}>
                Front
              </button>
              <button type="button" onClick={() => orient(1, 0, 0)}>
                Side
              </button>
              <button type="button" onClick={() => orient(0, 1, 0.0001)}>
                Top
              </button>
              <button type="button" onClick={resetCamera}>
                Perspective
              </button>
              <button type="button" aria-pressed={grid} onClick={() => setGrid(!grid)}>
                Grid
              </button>
              <button type="button" aria-pressed={axes} onClick={() => setAxes(!axes)}>
                Axes
              </button>
              <button type="button" onClick={onExpand}>
                {expanded ? 'Exit fullscreen' : 'Fullscreen'}
              </button>
              <button type="button" onClick={() => snapshot.current()}>
                Save PNG
              </button>
              <label>
                Light{' '}
                <input
                  type="range"
                  min="0"
                  max="5"
                  step=".1"
                  value={light}
                  onChange={(e) => setLight(+e.target.value)}
                />
              </label>
              {modelUrl && status === 'ready' && <small>Parsed in {elapsed} ms</small>}
            </div>
          )}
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
