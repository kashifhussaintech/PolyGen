import { Suspense, useCallback, memo, useEffect, useRef, useState } from 'react'
import type { OrbitControls as OrbitControlsType } from 'three-stdlib'
import { Canvas, useThree } from '@react-three/fiber'
import { createPolyGenRenderer, getRendererBackend, supportsContactShadows } from '../gpu/GPURenderer'
import GPUDiagnostics from './GPUDiagnostics'
import {
  Bounds,
  Center,
  ContactShadows,
  AdaptiveDpr,
  OrbitControls,
} from '@react-three/drei'

import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { Mesh, MeshStandardMaterial, TOUCH, Vector3, type Group } from 'three'

function PlaceholderModel({ wireframe = false }) {
  return (
    <mesh castShadow receiveShadow>
      <icosahedronGeometry args={[1, 2]} />
      <meshStandardMaterial
        wireframe={wireframe}
        color="#69c39e"
        roughness={0.3}
        metalness={0.35}
      />
      <mesh scale={1.012}>
        <icosahedronGeometry args={[1, 2]} />
        <meshBasicMaterial
          color="#d5ffd9"
          wireframe
          transparent
          opacity={0.13}
        />
      </mesh>
    </mesh>
  )
}

function disposeScene(scene: Group) {
  scene.traverse(object => {
    if ('geometry' in object && object.geometry && typeof object.geometry === 'object' && 'dispose' in object.geometry) {
      (object.geometry as {dispose():void}).dispose()
    }
    if (!('material' in object) || !object.material) return
    const materials = Array.isArray(object.material) ? object.material : [object.material]
    materials.forEach(material => {
      for (const value of Object.values(material)) {
        if (value && typeof value === 'object' && 'isTexture' in value) {
          (value as {isTexture:boolean, dispose():void}).dispose()
        }
      }
      material.dispose()
    })
  })
}

function GeneratedModel({ url, wireframe, clay, onProgress, onError, onReady }: {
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
    new GLTFLoader().load(url, result => {
      if (!active) return disposeScene(result.scene)
      loaded = result.scene
      setScene(loaded)
      onReady()
    }, event => {
      if (active) onProgress(event.total > 0 ? Math.min(100, Math.floor(event.loaded * 100 / event.total)) : null)
    }, () => { if (active) onError() })
    return () => {
      active = false
      if (loaded) disposeScene(loaded)
    }
  }, [url, onProgress, onReady, onError])

  useEffect(() => {
    if (!scene || !clay) return
    const neutral = new MeshStandardMaterial({ color: '#e5d6c2', roughness: .76 })
    const restore: Array<() => void> = []
    scene.traverse(object => {
      if (!(object instanceof Mesh)) return
      const original = object.material
      restore.push(() => { object.material = original })
      object.material = neutral
    })
    return () => { restore.forEach(fn => fn()); neutral.dispose() }
  }, [scene, clay])
  const invalidate = useThree(state => state.invalidate)
  useEffect(() => {
    if (!scene) return
    scene.traverse(object => {
      if (!('material' in object) || !object.material) return
      const materials = Array.isArray(object.material) ? object.material : [object.material]
      materials.forEach(material => {
        if ('wireframe' in material && material.wireframe !== wireframe) {
          material.wireframe = wireframe
          material.needsUpdate = true
        }
      })
    })
    invalidate()
  }, [scene, wireframe, clay, invalidate])

  if (!scene) return null
  return <Bounds fit clip observe margin={1.3}><Center><primitive object={scene} /></Center></Bounds>
}

const compact = window.matchMedia('(pointer: coarse), (max-width: 760px)').matches

function GroundShadow() {
  // Drei's depth and blur passes require the classic WebGL renderer, even
  // when WebGPURenderer has fallen back to its internal WebGL2 backend.
  const supported = useThree(state => supportsContactShadows(state.gl))

  if (!supported) return null
  return <ContactShadows frames={1} resolution={256}
    position={[0, -1.12, 0]} opacity={0.35} scale={5} blur={2.5} />
}

function Scene({ modelUrl }: { modelUrl?: string }) {
  const controls = useRef<OrbitControlsType>(null)

  const [wireframe, setWireframe] = useState(false)
  const [clay, setClay] = useState(false)
  const [grid, setGrid] = useState(true)
  const [axes, setAxes] = useState(false)
  const [light, setLight] = useState(2.2)
  const [tools, setTools] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const [paused, setPaused] = useState(document.hidden)
  const snapshot = useRef<() => void>(() => {})
  const started = useRef(0)
  const [elapsed, setElapsed] = useState<number>()
  useEffect(() => {
    const visibility = () => setPaused(document.hidden)
    const close = () => { setExpanded(false); setTools(false) }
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
  const [rendererBackend, setRendererBackend] = useState<
    'webgpu' | 'webgl' | 'unknown'
  >('unknown')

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
    orient(3.2, 2.4, 4.2, fittedDistance.current)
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
          key={forceWebGL ? 'webgl' : 'auto'}
          camera={{ position: [3.2, 2.4, 4.2], fov: 42 }}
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
          <color attach="background" args={['#241b1d']} />

          <ambientLight intensity={0.8} />

          <directionalLight
            position={[4, 6, 5]}
            intensity={light}
          />

          <directionalLight
            position={[-4, 2, -3]}
            intensity={0.65}
          />

          <hemisphereLight args={['#e4ecff', '#767094', 1.15]} />
          <AdaptiveDpr />

          <Suspense fallback={<PlaceholderModel />}>
            {modelUrl ? (
              <GeneratedModel key={JSON.stringify([modelUrl, retryCount])}
                url={modelUrl} clay={clay} wireframe={wireframe}
                onProgress={onProgress} onError={onError} onReady={onReady} />
            ) : (
              <PlaceholderModel wireframe={wireframe} />
            )}
            {!compact && <GroundShadow key={modelUrl ?? 'base'} />}
          </Suspense>

          {axes && <axesHelper args={[2]} />}
          {grid && <gridHelper
            args={[10, 20, '#805a57', '#473638']}
            position={[0, -1.15, 0]}
          />}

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
            maxDistance={15}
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
            <button type="button" onClick={() => { onProgress(null); setRetryCount(n => n + 1) }}>Retry</button>
          </div>
        )}
        <div className="scene-inspector">
          <button
            type="button"
            className={!wireframe && !clay ? 'selected' : ''}
            onClick={() => { setClay(false); setWireframe(false) }}
            aria-pressed={!wireframe && !clay}
            title="Solid view"
          >
            Solid
          </button>

          <button
            type="button"
            className={wireframe ? 'selected' : ''}
            onClick={() => { setClay(false); setWireframe(true) }}
            aria-pressed={wireframe}
            title="Wireframe view"
          >
            Wireframe
          </button>

          <button
            type="button"
            onClick={resetCamera}
            title="Reset camera"
          >
            Reset view
          </button>
          <button aria-expanded={tools} onClick={() => setTools(!tools)}>Tools</button>
          {tools && <div className="inspect-tools">
            <button aria-pressed={clay} onClick={() => { setWireframe(false); setClay(!clay) }}>{clay ? 'Original material' : 'Clay material'}</button>
            <button onClick={() => orient(0,0,1)}>Front</button>
            <button onClick={() => orient(1,0,0)}>Side</button>
            <button onClick={() => orient(0,1,.0001)}>Top</button>
            <button onClick={resetCamera}>Perspective</button>
            <button aria-pressed={grid} onClick={() => setGrid(!grid)}>Grid</button>
            <button aria-pressed={axes} onClick={() => setAxes(!axes)}>Axes</button>
            <button onClick={() => setExpanded(!expanded)}>{expanded ? 'Exit fullscreen' : 'Fullscreen'}</button>
            <button onClick={() => snapshot.current()}>Save PNG</button>
            <label>Light <input type="range" min="0" max="5" step=".1" value={light} onChange={e => setLight(+e.target.value)} /></label>
            {modelUrl && status === 'ready' && <small>Parsed in {elapsed} ms</small>}
          </div>}
        </div>
      </div>

      <GPUDiagnostics rendererBackend={rendererBackend} />
    </>
  )
}
export default memo(Scene)
