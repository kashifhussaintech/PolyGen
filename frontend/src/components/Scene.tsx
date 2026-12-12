import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import type { OrbitControls as OrbitControlsType } from 'three-stdlib'
import { Canvas } from '@react-three/fiber'
import { createPolyGenRenderer, getRendererBackend } from '../gpu/GPURenderer'
import GPUDiagnostics from './GPUDiagnostics'
import {
  Bounds,
  Center,
  ContactShadows,
  Environment,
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

  const model = useMemo(() => {
    const clone = scene.clone(true)

    clone.traverse((object) => {
      if ('material' in object && object.material) {
        const materials = Array.isArray(object.material)
          ? object.material
          : [object.material]

        const clonedMaterials = materials.map((material) =>
          material.clone()
        )

        object.material = Array.isArray(object.material)
          ? clonedMaterials
          : clonedMaterials[0]
      }
    })

    return clone
  }, [scene])

  useEffect(() => {
    model.traverse((object) => {
      if ('material' in object && object.material) {
        const materials = Array.isArray(object.material)
          ? object.material
          : [object.material]

        materials.forEach((material) => {
          if ('wireframe' in material) {
            material.wireframe = wireframe
            material.needsUpdate = true
          }
        })
      }
    })
  }, [model, wireframe])

  return <primitive object={model} />
}

export default function Scene({ modelUrl }: { modelUrl?: string }) {
  const controls = useRef<OrbitControlsType>(null)

  const [wireframe, setWireframe] = useState(false)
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
          camera={{ position: [3.2, 2.4, 4.2], fov: 42 }}
          shadows
          dpr={[1, 1.5]}
          gl={(props) =>
            createPolyGenRenderer({
              canvas: props.canvas as HTMLCanvasElement,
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
            castShadow
          />

          <directionalLight
            position={[-4, 2, -3]}
            intensity={0.65}
          />

          <Environment preset="city" />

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
          </Suspense>

          <gridHelper
            args={[10, 20, '#34534b', '#18322e']}
            position={[0, -1.15, 0]}
          />

          <ContactShadows
            position={[0, -1.12, 0]}
            opacity={0.35}
            scale={5}
            blur={2.5}
          />

          <OrbitControls
            ref={controls}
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