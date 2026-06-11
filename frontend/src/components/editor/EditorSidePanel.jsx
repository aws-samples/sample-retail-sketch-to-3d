import { useState } from 'react';
import { ChevronDown, Download, RotateCcw } from 'lucide-react';

function Section({ title, defaultOpen = true, children }) {
  const [open, setOpen] = useState(defaultOpen);

  return (
    <div className="border-b border-luxury-sand/30">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center justify-between w-full px-4 py-3 text-xs uppercase tracking-wider text-luxury-bronze hover:text-luxury-ink transition-colors"
      >
        {title}
        <ChevronDown
          className={`w-3.5 h-3.5 transition-transform ${open ? '' : '-rotate-90'}`}
        />
      </button>
      {open && <div className="px-4 pb-4 space-y-3">{children}</div>}
    </div>
  );
}

function SliderRow({ label, value, onChange, min = 0, max = 1, step = 0.01 }) {
  return (
    <div>
      <div className="flex items-center justify-between mb-1">
        <label className="editor-label">{label}</label>
        <span className="text-xs text-luxury-sand tabular-nums">{value.toFixed(2)}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        aria-label={label}
        className="editor-slider"
      />
    </div>
  );
}

function ColorRow({ label, value, onChange }) {
  return (
    <div className="flex items-center justify-between">
      <label className="editor-label">{label}</label>
      <input
        type="color"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        className="w-8 h-6 border border-luxury-sand/50 cursor-pointer bg-transparent"
      />
    </div>
  );
}

function NumberRow({ label, value, onChange, step = 0.5 }) {
  return (
    <div className="flex items-center justify-between">
      <label className="editor-label">{label}</label>
      <input
        type="number"
        value={value}
        step={step}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        aria-label={label}
        className="editor-number-input"
      />
    </div>
  );
}

function ToggleRow({ label, value, onChange }) {
  return (
    <div className="flex items-center justify-between">
      <label className="editor-label">{label}</label>
      <button
        type="button"
        onClick={() => onChange(!value)}
        aria-label={label}
        className={`relative w-9 h-5 rounded-full transition-colors ${
          value ? 'bg-luxury-ink' : 'bg-luxury-sand'
        }`}
      >
        <span
          className={`absolute top-0.5 left-0.5 w-4 h-4 rounded-full bg-white transition-transform ${
            value ? 'translate-x-4' : 'translate-x-0'
          }`}
        />
      </button>
    </div>
  );
}

function SelectRow({ label, value, onChange, options }) {
  return (
    <div className="flex items-center justify-between">
      <label className="editor-label">{label}</label>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        className="text-xs bg-transparent border border-luxury-sand/50 text-luxury-ink px-2 py-1 outline-none focus:border-luxury-bronze transition-colors cursor-pointer"
      >
        {options.map((opt) => (
          <option key={opt} value={opt}>
            {opt.charAt(0).toUpperCase() + opt.slice(1)}
          </option>
        ))}
      </select>
    </div>
  );
}

function StatRow({ label, value }) {
  return (
    <div className="flex items-center justify-between border-l border-luxury-sand pl-3 py-1">
      <span className="text-xs text-luxury-bronze">{label}</span>
      <span className="text-sm font-medium text-luxury-ink tabular-nums">
        {typeof value === 'number' ? value.toLocaleString() : value}
      </span>
    </div>
  );
}

export default function EditorSidePanel({
  ambientLight,
  onAmbientLightChange,
  directionalLight,
  onDirectionalLightChange,
  materialOverrides,
  onMaterialChange,
  onResetMaterial,
  stats,
  onExport,
  environmentPreset,
  onEnvironmentPresetChange,
  bgColor,
  onBgColorChange,
  castShadow,
  onCastShadowChange,
  autoRotate,
  onAutoRotateChange,
  cameraFov,
  onCameraFovChange,
}) {
  return (
    <div className="w-72 bg-white border-l border-luxury-sand/30 overflow-y-auto flex-shrink-0">
      <Section title="Lighting">
        <p className="text-[10px] uppercase tracking-wider text-luxury-sand mb-2">
          Ambient
        </p>
        <SliderRow
          label="Intensity"
          value={ambientLight.intensity}
          onChange={(v) => onAmbientLightChange({ ...ambientLight, intensity: v })}
          max={3}
        />
        <ColorRow
          label="Color"
          value={ambientLight.color}
          onChange={(v) => onAmbientLightChange({ ...ambientLight, color: v })}
        />

        <div className="h-2" />

        <p className="text-[10px] uppercase tracking-wider text-luxury-sand mb-2">
          Directional
        </p>
        <SliderRow
          label="Intensity"
          value={directionalLight.intensity}
          onChange={(v) => onDirectionalLightChange({ ...directionalLight, intensity: v })}
          max={3}
        />
        <ColorRow
          label="Color"
          value={directionalLight.color}
          onChange={(v) => onDirectionalLightChange({ ...directionalLight, color: v })}
        />
        <NumberRow
          label="X"
          value={directionalLight.x}
          onChange={(v) => onDirectionalLightChange({ ...directionalLight, x: v })}
        />
        <NumberRow
          label="Y"
          value={directionalLight.y}
          onChange={(v) => onDirectionalLightChange({ ...directionalLight, y: v })}
        />
        <NumberRow
          label="Z"
          value={directionalLight.z}
          onChange={(v) => onDirectionalLightChange({ ...directionalLight, z: v })}
        />
      </Section>

      <Section title="Material">
        <ColorRow
          label="Color"
          value={materialOverrides.color || '#ffffff'}
          onChange={(v) => onMaterialChange({ ...materialOverrides, color: v })}
        />
        <SliderRow
          label="Metalness"
          value={materialOverrides.metalness ?? 0}
          onChange={(v) => onMaterialChange({ ...materialOverrides, metalness: v })}
        />
        <SliderRow
          label="Roughness"
          value={materialOverrides.roughness ?? 0.5}
          onChange={(v) => onMaterialChange({ ...materialOverrides, roughness: v })}
        />
        <button
          onClick={onResetMaterial}
          className="flex items-center gap-2 w-full px-3 py-2 text-xs uppercase tracking-wider text-luxury-bronze hover:text-luxury-ink border border-luxury-sand/30 hover:border-luxury-ink transition-colors"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          Reset to Original
        </button>
      </Section>

      <Section title="Environment">
        <SelectRow
          label="Preset"
          value={environmentPreset}
          onChange={onEnvironmentPresetChange}
          options={['studio', 'sunset', 'dawn', 'night', 'warehouse', 'forest', 'apartment', 'city', 'park', 'lobby']}
        />
        <ColorRow
          label="Background"
          value={bgColor}
          onChange={onBgColorChange}
        />
      </Section>

      <Section title="Camera">
        <SliderRow
          label="FOV"
          value={cameraFov}
          onChange={onCameraFovChange}
          min={20}
          max={120}
          step={1}
        />
      </Section>

      <Section title="Display">
        <ToggleRow
          label="Cast Shadows"
          value={castShadow}
          onChange={onCastShadowChange}
        />
        <ToggleRow
          label="Auto Rotate"
          value={autoRotate}
          onChange={onAutoRotateChange}
        />
      </Section>

      <Section title="Statistics">
        <StatRow label="Vertices" value={stats.vertices} />
        <StatRow label="Triangles" value={stats.triangles} />
        <StatRow label="Meshes" value={stats.meshes} />
      </Section>

      <Section title="Export">
        <button
          onClick={onExport}
          className="flex items-center justify-center gap-2 w-full px-4 py-3 bg-luxury-ink text-luxury-cream text-xs uppercase tracking-wider hover:bg-luxury-charcoal transition-colors"
        >
          <Download className="w-4 h-4" />
          Export GLB
        </button>
      </Section>
    </div>
  );
}
