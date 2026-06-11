import { useState, useRef, useCallback } from 'react';
import { motion } from 'framer-motion';
import EditorCanvas from './EditorCanvas';
import EditorToolbar from './EditorToolbar';
import EditorSidePanel from './EditorSidePanel';
import useGlbExport from './useGlbExport';

export default function ThreeEditor({ modelUrl, onBack }) {
  const sceneRef = useRef(null);
  const modelRef = useRef(null);

  const [transformMode, setTransformMode] = useState('translate');

  const [showGrid, setShowGrid] = useState(true);
  const [showAxes, setShowAxes] = useState(false);
  const [showWireframe, setShowWireframe] = useState(false);

  const [ambientLight, setAmbientLight] = useState({
    intensity: 0.5,
    color: '#ffffff',
  });
  const [directionalLight, setDirectionalLight] = useState({
    intensity: 1,
    color: '#ffffff',
    x: 5,
    y: 5,
    z: 5,
  });

  const [materialOverrides, setMaterialOverrides] = useState({});
  const [resetCounter, setResetCounter] = useState(0);

  const [environmentPreset, setEnvironmentPreset] = useState('studio');
  const [bgColor, setBgColor] = useState('#FAF7F2');
  const [castShadow, setCastShadow] = useState(true);
  const [autoRotate, setAutoRotate] = useState(false);
  const [cameraFov, setCameraFov] = useState(50);

  const [stats, setStats] = useState({ vertices: 0, triangles: 0, meshes: 0 });

  const exportGlb = useGlbExport(modelRef);

  const handleResetMaterial = useCallback(() => {
    setMaterialOverrides({});
    setResetCounter((c) => c + 1);
  }, []);

  const handleStatsUpdate = useCallback((newStats) => {
    setStats(newStats);
  }, []);

  const effectiveMaterials = {
    ...materialOverrides,
    wireframe: showWireframe,
  };

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      className="flex flex-col fixed inset-0 z-50 bg-white overflow-hidden"
    >
      <EditorToolbar
        transformMode={transformMode}
        onTransformModeChange={setTransformMode}
        showGrid={showGrid}
        onToggleGrid={() => setShowGrid((v) => !v)}
        showAxes={showAxes}
        onToggleAxes={() => setShowAxes((v) => !v)}
        showWireframe={showWireframe}
        onToggleWireframe={() => setShowWireframe((v) => !v)}
        onExport={exportGlb}
        onBack={onBack}
      />

      <div className="flex flex-1 min-h-0">
        <div className="flex-1">
          <EditorCanvas
            modelUrl={modelUrl}
            transformMode={transformMode}
            showGrid={showGrid}
            showAxes={showAxes}
            ambientLight={ambientLight}
            directionalLight={directionalLight}
            materialOverrides={effectiveMaterials}
            resetCounter={resetCounter}
            onStatsUpdate={handleStatsUpdate}
            sceneRef={sceneRef}
            modelRef={modelRef}
            environmentPreset={environmentPreset}
            bgColor={bgColor}
            castShadow={castShadow}
            autoRotate={autoRotate}
            cameraFov={cameraFov}
          />
        </div>

        <EditorSidePanel
          ambientLight={ambientLight}
          onAmbientLightChange={setAmbientLight}
          directionalLight={directionalLight}
          onDirectionalLightChange={setDirectionalLight}
          materialOverrides={materialOverrides}
          onMaterialChange={setMaterialOverrides}
          onResetMaterial={handleResetMaterial}
          stats={stats}
          onExport={exportGlb}
          environmentPreset={environmentPreset}
          onEnvironmentPresetChange={setEnvironmentPreset}
          bgColor={bgColor}
          onBgColorChange={setBgColor}
          castShadow={castShadow}
          onCastShadowChange={setCastShadow}
          autoRotate={autoRotate}
          onAutoRotateChange={setAutoRotate}
          cameraFov={cameraFov}
          onCameraFovChange={setCameraFov}
        />
      </div>
    </motion.div>
  );
}
