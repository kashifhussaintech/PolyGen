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
import type { Group } from 'three'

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

function GeneratedModel({ url, wireframe, onProgress, onError, onReady }: {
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
  }, [scene, wireframe, invalidate])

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
  const [forceWebGL, setForceWebGL] = useState(false)
  const [rendererBackend, setRendererBackend] = useState<
    'webgpu' | 'webgl' | 'unknown'
  >('unknown')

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
          key={forceWebGL ? 'webgl' : 'auto'}
          camera={{ position: [3.2, 2.4, 4.2], fov: 42 }}
          frameloop="demand"
          dpr={[1, compact ? 1.15 : 1.5]}
          performance={{ min: 0.72, debounce: 180 }}
          gl={(props) =>
            createPolyGenRenderer({
              canvas: props.canvas as HTMLCanvasElement,
              compact,
              forceWebGL,
              onDeviceLost: () => setForceWebGL(true),
            })
          }
          onCreated={({ gl }) =>
            setRendererBackend(getRendererBackend(gl))
          }
        >
          <color attach="background" args={['#0b1b1c']} />

          <ambientLight intensity={0.8} />

          <directionalLight
            position={[4, 6, 5]}
            intensity={2.2}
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
                url={modelUrl} wireframe={wireframe}
                onProgress={onProgress} onError={onError} onReady={onReady} />
            ) : (
              <PlaceholderModel wireframe={wireframe} />
            )}
            {!compact && <GroundShadow key={modelUrl ?? 'base'} />}
          </Suspense>

          <gridHelper
            args={[10, 20, '#34534b', '#18322e']}
            position={[0, -1.15, 0]}
          />

          <OrbitControls
            ref={controls}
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
            className={!wireframe ? 'selected' : ''}
            onClick={() => setWireframe(false)}
            aria-pressed={!wireframe}
            title="Solid view"
          >
            Solid
          </button>

          <button
            type="button"
            className={wireframe ? 'selected' : ''}
            onClick={() => setWireframe(true)}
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
        </div>
      </div>

      <GPUDiagnostics rendererBackend={rendererBackend} />
    </>
  )
}
export default memo(Scene)
