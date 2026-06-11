import { Suspense, useEffect } from 'react';
import { Canvas, useThree } from '@react-three/fiber';
import { OrbitControls, Environment, Html } from '@react-three/drei';
import GlbModel from './GlbModel';

function CameraUpdater({ fov }) {
  const { camera } = useThree();
  useEffect(() => {
    camera.fov = fov;
    camera.updateProjectionMatrix();
  }, [camera, fov]);
  return null;
}

export default function EditorCanvas({
  modelUrl,
  transformMode,
  showGrid,
  showAxes,
  ambientLight,
  directionalLight,
  materialOverrides,
  resetCounter,
  onStatsUpdate,
  sceneRef,
  modelRef,
  environmentPreset,
  bgColor,
  castShadow,
  autoRotate,
  cameraFov,
}) {
  return (
    <Canvas
      shadows={castShadow}
      camera={{ position: [0, 2, 5], fov: cameraFov || 50 }}
      style={{ background: bgColor || '#FAF7F2' }}
      onCreated={({ scene }) => {
        if (sceneRef) sceneRef.current = scene;
      }}
    >
      <CameraUpdater fov={cameraFov || 50} />

      <OrbitControls makeDefault autoRotate={autoRotate} autoRotateSpeed={2} enableDamping dampingFactor={0.05} />

      <ambientLight
        intensity={ambientLight?.intensity ?? 0.5}
        color={ambientLight?.color ?? '#ffffff'}
      />
      <directionalLight
        intensity={directionalLight?.intensity ?? 1}
        color={directionalLight?.color ?? '#ffffff'}
        position={[
          directionalLight?.x ?? 5,
          directionalLight?.y ?? 5,
          directionalLight?.z ?? 5,
        ]}
        castShadow={castShadow}
      />

      {showGrid && <gridHelper args={[10, 10, '#D4C9B8', '#E8E3DA']} />}
      {showAxes && <axesHelper args={[5]} />}

      <Environment preset={environmentPreset || 'studio'} />

      <Suspense fallback={
        <Html center>
          <p style={{ color: '#A89070', fontSize: '11px', letterSpacing: '0.15em', textTransform: 'uppercase', fontFamily: 'sans-serif' }}>
            Loading model...
          </p>
        </Html>
      }>
        {modelUrl && (
          <GlbModel
            url={modelUrl}
            transformMode={transformMode}
            onStatsUpdate={onStatsUpdate}
            materialOverrides={materialOverrides}
            resetCounter={resetCounter}
            modelRef={modelRef}
          />
        )}
      </Suspense>
    </Canvas>
  );
}
