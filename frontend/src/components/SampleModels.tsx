import { useEffect, useMemo } from 'react'
import { CanvasTexture, CylinderGeometry, SRGBColorSpace } from 'three'
import { RoundedBox } from '@react-three/drei'

type Position = [number, number, number]
type Surface = { color: string; wireframe?: boolean }
const wine = '#8a1825',
  bone = '#efdcc0',
  metal = '#c6bcae',
  black = '#292529'
const front: Position = [Math.PI / 2, 0, 0]

function Finish({ color, wireframe }: Surface) {
  return (
    <meshStandardMaterial
      color={wireframe ? '#6d252b' : color}
      wireframe={wireframe}
      roughness={color === metal ? 0.26 : 0.53}
      metalness={color === metal ? 0.38 : 0.08}
    />
  )
}

function Block({ at, size, radius, ...surface }: Surface & { at: Position; size: Position; radius: number }) {
  return (
    <RoundedBox args={size} position={at} radius={radius} smoothness={3}>
      <Finish {...surface} />
    </RoundedBox>
  )
}

function Disc({ at, radius, depth, ...surface }: Surface & { at: Position; radius: number; depth: number }) {
  return (
    <mesh position={at}>
      <cylinderGeometry args={[radius, radius, depth, 64]} />
      <Finish {...surface} />
    </mesh>
  )
}

// A single corrugated surface keeps the grip detail to one draw call.
function KnurledRing({
  radius,
  depth,
  at,
  color,
  wireframe,
}: Surface & {
  radius: number
  depth: number
  at: Position
}) {
  const barrel = useMemo(() => {
    const teeth = radius > 0.4 ? 108 : 48
    const shape = new CylinderGeometry(radius, radius, depth, teeth * 2, 1, true)
    const vertices = shape.attributes.position
    for (let i = 0; i < vertices.count; i++) {
      if ((i % (teeth * 2 + 1)) % 2) continue
      const factor = 1 + 0.011 / radius
      vertices.setXYZ(i, vertices.getX(i) * factor, vertices.getY(i), vertices.getZ(i) * factor)
    }
    return shape
  }, [depth, radius])
  return (
    <mesh position={at} geometry={barrel}>
      <meshStandardMaterial
        color={wireframe ? '#6d252b' : color}
        wireframe={wireframe}
        flatShading
        roughness={0.38}
        metalness={0.18}
      />
    </mesh>
  )
}

// Concentric engraving and softbox reflections on the lens, drawn locally.
function LensFace({ wireframe }: { wireframe: boolean }) {
  const texture = useMemo(() => {
    const canvas = document.createElement('canvas')
    canvas.width = canvas.height = 512
    const ctx = canvas.getContext('2d')!
    ctx.translate(256, 256)
    function circle(radius: number, fill: string | CanvasGradient) {
      ctx.fillStyle = fill
      ctx.beginPath()
      ctx.arc(0, 0, radius, 0, Math.PI * 2)
      ctx.fill()
    }
    circle(256, '#18171b')
    for (let r = 247; r >= 155; r -= 4) circle(r, r % 8 === 7 ? '#26252b' : '#212126')
    ctx.fillStyle = '#f0e5cf'
    ctx.textAlign = 'center'
    ctx.font = 'bold 21px monospace'
    const label = 'P O L Y G E N    •    1 : 2 . 8    •    3 5 m m'
    for (const [i, char] of Array.from(label).entries()) {
      ctx.save()
      ctx.rotate((i - label.length / 2) * 0.07)
      ctx.fillText(char, 0, -192)
      ctx.restore()
    }
    circle(158, '#090a0c')
    circle(146, '#66615a')
    const glass = ctx.createRadialGradient(-32, -40, 5, 0, 0, 144)
    for (const [n, c] of [
      '#020205',
      '#0c101b',
      '#101621',
      '#30434c',
      '#101017',
      '#352331',
      '#090a10',
    ].entries()) {
      glass.addColorStop(n / 6, c)
    }
    circle(142, glass)
    ctx.fillStyle = '#b2d6ef66'
    ctx.beginPath()
    ctx.ellipse(-56, -61, 49, 18, -0.68, 0, Math.PI * 2)
    ctx.fill()
    ctx.translate(52, 57)
    circle(14, '#f8c197ad')
    const map = new CanvasTexture(canvas)
    map.colorSpace = SRGBColorSpace
    return map
  }, [])
  useEffect(() => () => texture.dispose(), [texture])
  return (
    <mesh position={[0, 0, 1.31]}>
      <circleGeometry args={[0.58, 80]} />
      {wireframe ? <Finish color={black} wireframe /> : <meshBasicMaterial map={texture} />}
    </mesh>
  )
}

function Camera({ wireframe: w }: { wireframe: boolean }) {
  return (
    <group position={[0, -0.08, -0.16]}>
      <Block at={[0, -0.09, 0]} size={[3.05, 1.65, 1.02]} color={wine} radius={0.17} wireframe={w} />
      <Block at={[0, -0.86, 0]} size={[3.07, 0.22, 1.035]} color={metal} radius={0.095} wireframe={w} />
      <Block at={[0, 0.6, 0]} size={[3.07, 0.55, 1.035]} color={bone} radius={0.11} wireframe={w} />
      <Block at={[0, 0.345, 0]} size={[3.055, 0.06, 1.04]} color={metal} radius={0.025} wireframe={w} />
      <Block at={[-1.21, -0.2, 0.47]} size={[0.44, 1.1, 0.29]} color="#671221" radius={0.13} wireframe={w} />
      <Block at={[0.95, 0.625, 0.52]} size={[0.66, 0.32, 0.075]} color={black} radius={0.037} wireframe={w} />
      <Block
        at={[0.94, 0.63, 0.562]}
        size={[0.46, 0.195, 0.015]}
        color="#354752"
        radius={0.007}
        wireframe={w}
      />
      <Block
        at={[0.85, 0.65, 0.574]}
        size={[0.18, 0.12, 0.011]}
        color="#60717c"
        radius={0.005}
        wireframe={w}
      />
      <Block at={[-0.15, 0.86, 0]} size={[0.53, 0.1, 0.4]} color={metal} radius={0.035} wireframe={w} />
      <Block at={[-0.15, 0.91, 0]} size={[0.36, 0.032, 0.33]} color={black} radius={0.01} wireframe={w} />
      {[-1.04, 1.06].map((x) => (
        <group key={x} position={[x, 0.9, 0]}>
          <Disc at={[0, 0, 0]} radius={0.276} depth={0.08} color={black} wireframe={w} />
          <Disc at={[0, 0.095, 0]} radius={0.26} depth={0.14} color={metal} wireframe={w} />
          <KnurledRing at={[0, 0.095, 0]} radius={0.261} depth={0.115} color={metal} wireframe={w} />
          <Disc at={[0, 0.17, 0]} radius={0.2} depth={0.02} color={x > 0 ? black : wine} wireframe={w} />
          <Block at={[0, 0.188, 0.12]} size={[0.02, 0.01, 0.1]} color={bone} radius={0.004} wireframe={w} />
        </group>
      ))}
      <Disc at={[-0.6, 0.917, 0.18]} radius={0.106} depth={0.114} color={black} wireframe={w} />
      <group rotation={front} position={[-1.08, 0.61, 0.52]}>
        <Disc at={[0, 0, 0]} radius={0.112} depth={0.04} color={metal} wireframe={w} />
        <Disc at={[0, 0.025, 0]} radius={0.08} depth={0.02} color={wine} wireframe={w} />
      </group>
      <group position={[0.05, -0.14, 0]}>
        <group rotation={front}>
          <Disc at={[0, 0.55, 0]} radius={0.785} depth={0.135} color={metal} wireframe={w} />
          <Disc at={[0, 0.69, 0]} radius={0.736} depth={0.19} color={black} wireframe={w} />
          <Disc at={[0, 0.825, 0]} radius={0.745} depth={0.075} color="#b28745" wireframe={w} />
          <Disc at={[0, 0.99, 0]} radius={0.704} depth={0.27} color="#1c191e" wireframe={w} />
          <KnurledRing at={[0, 0.99, 0]} radius={0.705} depth={0.244} color="#302f31" wireframe={w} />
          <Disc at={[0, 1.15, 0]} radius={0.7} depth={0.09} color={black} wireframe={w} />
          <Disc at={[0, 1.206, 0]} radius={0.68} depth={0.025} color={metal} wireframe={w} />
          <Disc at={[0, 1.26, 0]} radius={0.648} depth={0.095} color="#15141a" wireframe={w} />
        </group>
        <LensFace wireframe={w} />
        {!w && (
          <mesh position={[0, 0, 1.17]}>
            <torusGeometry args={[0.654, 0.051, 8, 80]} />
            <Finish color="#27272d" />
          </mesh>
        )}
      </group>
      <group position={[1.15, 0.08, 0.52]} rotation={front}>
        <Disc at={[0, 0, 0]} radius={0.103} depth={0.042} color={metal} wireframe={w} />
        <Disc at={[0, 0.025, 0]} radius={0.072} depth={0.022} color={black} wireframe={w} />
      </group>
      <Block at={[0, 0, -0.515]} size={[2.68, 1.42, 0.07]} color={black} radius={0.03} wireframe={w} />
      <Block at={[-0.25, -0.12, -0.56]} size={[1.92, 1, 0.04]} color="#454851" radius={0.02} wireframe={w} />
    </group>
  )
}

function Lamp({ wireframe }: { wireframe: boolean }) {
  return (
    <group>
      <Disc at={[0, -0.96, 0]} radius={0.81} depth={0.18} color={wine} wireframe={wireframe} />
      <Disc at={[0, -0.23, 0]} radius={0.086} depth={1.37} color="#b88b54" wireframe={wireframe} />
      <Disc at={[0, -0.87, 0]} radius={0.21} depth={0.13} color={bone} wireframe={wireframe} />
      <mesh position={[0, 0.13, 0]} scale={[1, 0.78, 1]}>
        <sphereGeometry args={[1.16, 64, 24, 0, Math.PI * 2, 0, Math.PI / 2]} />
        <Finish color={wine} wireframe={wireframe} />
      </mesh>
      <Disc at={[0, 0.131, 0]} radius={1.16} depth={0.075} color={bone} wireframe={wireframe} />
      <mesh position={[0, 0.09, 0]}>
        <sphereGeometry args={[0.28, 24, 12]} />
        <meshStandardMaterial color="#fff7db" emissive="#ffce80" wireframe={wireframe} />
      </mesh>
      <Disc at={[0, 1.04, 0]} radius={0.1} depth={0.08} color="#ae8348" wireframe={wireframe} />
    </group>
  )
}

function Stool({ wireframe }: { wireframe: boolean }) {
  return (
    <group>
      {[0, 1, 2, 3].map((n) => (
        <group key={n} rotation={[0, (n * Math.PI) / 2, 0]}>
          <mesh position={[0, -0.18, 0.78]} rotation={[-0.2, 0, 0]}>
            <cylinderGeometry args={[0.13, 0.089, 1.77, 24]} />
            <Finish color="#996135" wireframe={wireframe} />
          </mesh>
        </group>
      ))}
      <mesh position={[0, -0.53, 0]} rotation={front}>
        <torusGeometry args={[0.83, 0.042, 12, 64]} />
        <Finish color="#a57544" wireframe={wireframe} />
      </mesh>
      <Disc at={[0, 0.61, 0]} radius={1.01} depth={0.18} color="#bf864f" wireframe={wireframe} />
      <mesh position={[0, 0.815, 0]} scale={[1, 0.255, 1]}>
        <sphereGeometry args={[1.036, 64, 24]} />
        <Finish color={wine} wireframe={wireframe} />
      </mesh>
    </group>
  )
}

export type Sample = 'camera' | 'lamp' | 'stool'
export function SampleModel({ sample, wireframe }: { sample: Sample; wireframe: boolean }) {
  if (sample === 'lamp') return <Lamp wireframe={wireframe} />
  if (sample === 'stool') return <Stool wireframe={wireframe} />
  return <Camera wireframe={wireframe} />
}
