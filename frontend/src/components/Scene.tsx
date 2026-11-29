import { Suspense } from 'react'
import { Canvas } from '@react-three/fiber'
import { ContactShadows, Environment, OrbitControls, Float, useGLTF } from '@react-three/drei'

function PlaceholderModel() {
  return <Float speed={1.2} rotationIntensity={0.25} floatIntensity={0.35}>
    <mesh castShadow receiveShadow>
      <icosahedronGeometry args={[1.15, 2]} />
      <meshStandardMaterial color="#8b7cff" roughness={0.28} metalness={0.45} />
    </mesh>
    <mesh scale={1.012}>
      <icosahedronGeometry args={[1.15, 2]} />
      <meshBasicMaterial color="#b5aaff" wireframe transparent opacity={0.16} />
    </mesh>
  </Float>
}

function GeneratedModel({ url }: { url: string }) {
  const { scene } = useGLTF(url)
  return <primitive object={scene.clone()} />
}

export default function Scene({ modelUrl }: { modelUrl?: string }) {
  return <Canvas camera={{ position: [3.2, 2.4, 4.2], fov: 42 }} shadows dpr={[1, 1.5]}>
    <color attach="background" args={['#0c101b']} />
    <ambientLight intensity={0.65} />
    <directionalLight position={[4, 5, 3]} intensity={2.1} castShadow />
    <Environment preset="city" />
    <Suspense fallback={<PlaceholderModel />}>
      {modelUrl ? <GeneratedModel url={modelUrl} /> : <PlaceholderModel />}
    </Suspense>
    <ContactShadows position={[0, -1.25, 0]} opacity={0.35} scale={5} blur={2.5} />
    <OrbitControls enablePan={false} minDistance={2.6} maxDistance={8} />
  </Canvas>
}
