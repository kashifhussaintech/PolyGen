import { Suspense, memo, useEffect, useRef, useState } from 'react'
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
  useGLTF,
} from '@react-three/drei'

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

function GeneratedModel({
  url,
  wireframe,
}: {
  url: string
  wireframe: boolean
}) {
  const { scene } = useGLTF(url)

  const invalidate = useThree(state => state.invalidate)
  useEffect(() => {
    // Every selected asset has an exclusive local blob URL.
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

  useEffect(() => () => {
    useGLTF.clear(url)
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
  }, [scene, url])
  return <primitive object={scene} />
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

  function resetCamera() {
    controls.current?.reset()
  }

  return (
    <>
      <div className="scene-stage">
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
              <Bounds fit clip observe margin={1.3}>
                <Center>
                  <GeneratedModel
                    url={modelUrl}
                    wireframe={wireframe}
                  />
                </Center>
              </Bounds>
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
