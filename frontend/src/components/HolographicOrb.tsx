import { Canvas, useFrame } from '@react-three/fiber'
import { Float, Sparkles } from '@react-three/drei'
import { Component, Suspense, useMemo, useRef, type ErrorInfo, type ReactNode } from 'react'
import * as THREE from 'three'
import type { OrbState } from '../types'

class SceneGuard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  componentDidCatch(_error: Error, _info: ErrorInfo) { this.setState({ failed: true }) }
  render() { return this.state.failed ? <div className="orb-fallback" aria-label="Holographic assistant orb" /> : this.props.children }
}

function EnergyCore({ state, audioLevel }: { state: OrbState; audioLevel: number }) {
  const core = useRef<THREE.Mesh>(null)
  const shell = useRef<THREE.Mesh>(null)
  const ringA = useRef<THREE.Mesh>(null)
  const ringB = useRef<THREE.Mesh>(null)
  const ringC = useRef<THREE.Mesh>(null)
  const speed = state === 'thinking' ? 0.5 : state === 'speaking' ? 0.35 : 0.12
  const color = state === 'error' ? '#f07877' : state === 'listening' ? '#a7f4ff' : '#74dfff'

  useFrame(({ clock }, delta) => {
    const time = clock.elapsedTime
    if (core.current) {
      core.current.rotation.y += delta * speed
      core.current.rotation.x += delta * speed * 0.6
      const reactive = state === 'speaking' || state === 'listening' ? Math.min(0.1, audioLevel * 0.075) : 0
      const pulse = 1 + Math.sin(time * (state === 'speaking' ? 5 : 1.8)) * (state === 'speaking' ? 0.045 : 0.018) + reactive
      core.current.scale.setScalar(pulse)
    }
    if (shell.current) shell.current.rotation.y -= delta * speed * 0.72
    if (ringA.current) ringA.current.rotation.z += delta * speed * 0.4
    if (ringB.current) ringB.current.rotation.x -= delta * speed * 0.3
    if (ringC.current) ringC.current.rotation.y += delta * speed * 0.25
  })

  return (
    <Float speed={state === 'thinking' ? 1.3 : 0.7} rotationIntensity={0.04} floatIntensity={0.12}>
      <group>
        <mesh ref={core}>
          <icosahedronGeometry args={[0.91, 4]} />
          <meshStandardMaterial color="#83eaff" emissive={color} emissiveIntensity={2.2} roughness={0.22} metalness={0.72} wireframe />
        </mesh>
        <mesh ref={shell} scale={0.77}>
          <icosahedronGeometry args={[0.9, 3]} />
          <meshBasicMaterial color="#86edff" transparent opacity={0.13} wireframe />
        </mesh>
        <mesh ref={ringA} rotation={[0.24, 0.32, 0.12]}>
          <torusGeometry args={[1.15, 0.008, 8, 160]} />
          <meshBasicMaterial color={color} transparent opacity={0.84} />
        </mesh>
        <mesh ref={ringB} rotation={[1.12, -0.5, 0.56]}>
          <torusGeometry args={[1.29, 0.005, 8, 160]} />
          <meshBasicMaterial color="#5ab9db" transparent opacity={0.58} />
        </mesh>
        <mesh ref={ringC} rotation={[-0.86, 0.44, 1.2]}>
          <torusGeometry args={[1.39, 0.003, 8, 160]} />
          <meshBasicMaterial color="#a0f4ff" transparent opacity={0.38} />
        </mesh>
        <Sparkles count={state === 'thinking' ? 48 : 30} scale={3.5} size={1.6} speed={state === 'thinking' ? 0.7 : 0.18} color={color} opacity={0.75} />
      </group>
    </Float>
  )
}

function OrbScene({ state, audioLevel }: { state: OrbState; audioLevel: number }) {
  const stars = useMemo(() => {
    const positions = new Float32Array(90 * 3)
    for (let i = 0; i < 90; i += 1) {
      const theta = i * 2.39996
      const y = 1 - (i / 89) * 2
      const radius = Math.sqrt(1 - y * y) * 1.72
      positions[i * 3] = Math.cos(theta) * radius
      positions[i * 3 + 1] = y * 1.72
      positions[i * 3 + 2] = Math.sin(theta) * radius
    }
    return positions
  }, [])
  return (
    <>
      <ambientLight intensity={0.35} />
      <pointLight position={[0, 0, 1]} color={state === 'error' ? '#ed6a70' : '#83eaff'} intensity={13} distance={5} />
      <pointLight position={[1.8, 1.5, -2]} color="#226782" intensity={7} distance={6} />
      <EnergyCore state={state} audioLevel={audioLevel} />
      <points>
        <bufferGeometry><bufferAttribute attach="attributes-position" args={[stars, 3]} /></bufferGeometry>
        <pointsMaterial color="#83dff2" size={0.022} transparent opacity={0.62} sizeAttenuation depthWrite={false} />
      </points>
    </>
  )
}

export function HolographicOrb({ state, audioLevel = 0 }: { state: OrbState; audioLevel?: number }) {
  return (
    <div className={`orb-stage orb-stage--${state}`} aria-label={`Assistant state: ${state}`}>
      <div className="orb-aura" />
      <div className="orb-ripple orb-ripple--one" />
      <div className="orb-ripple orb-ripple--two" />
      <SceneGuard>
        <Canvas dpr={[1, 1.25]} camera={{ position: [0, 0, 4.5], fov: 42 }} gl={{ antialias: false, alpha: true, powerPreference: 'low-power' }}>
          <Suspense fallback={null}><OrbScene state={state} audioLevel={audioLevel} /></Suspense>
        </Canvas>
      </SceneGuard>
      <div className="orb-reticle" aria-hidden="true"><i /><i /><i /><i /></div>
    </div>
  )
}
