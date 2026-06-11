import { ArrowLeft, Move, RotateCw, Maximize2, Grid3X3, Axis3D, Box, Download } from 'lucide-react';

export default function EditorToolbar({
  transformMode,
  onTransformModeChange,
  showGrid,
  onToggleGrid,
  showAxes,
  onToggleAxes,
  showWireframe,
  onToggleWireframe,
  onExport,
  onBack,
}) {
  const transformButtons = [
    { mode: 'translate', icon: Move, label: 'Move' },
    { mode: 'rotate', icon: RotateCw, label: 'Rotate' },
    { mode: 'scale', icon: Maximize2, label: 'Scale' },
  ];

  const toggleButtons = [
    { active: showGrid, onClick: onToggleGrid, icon: Grid3X3, label: 'Grid' },
    { active: showAxes, onClick: onToggleAxes, icon: Axis3D, label: 'Axes' },
    { active: showWireframe, onClick: onToggleWireframe, icon: Box, label: 'Wire' },
  ];

  return (
    <div className="flex items-center gap-2 px-4 py-3 bg-white border-b border-luxury-sand/30">
      <button
        onClick={onBack}
        className="flex items-center gap-2 px-3 py-2 text-sm text-luxury-bronze hover:text-luxury-ink transition-colors"
      >
        <ArrowLeft className="w-4 h-4" />
        Back
      </button>

      <div className="w-px h-6 bg-luxury-sand/30 mx-2" />

      {transformButtons.map(({ mode, icon: Icon, label }) => (
        <button
          key={mode}
          onClick={() => onTransformModeChange(mode)}
          title={label}
          className={`flex items-center gap-1.5 px-3 py-2 text-xs uppercase tracking-wider transition-all ${
            transformMode === mode
              ? 'bg-luxury-ink text-luxury-cream'
              : 'text-luxury-bronze hover:text-luxury-ink hover:bg-luxury-cream'
          }`}
        >
          <Icon className="w-4 h-4" />
          {label}
        </button>
      ))}

      <div className="w-px h-6 bg-luxury-sand/30 mx-2" />

      {toggleButtons.map(({ active, onClick, icon: Icon, label }) => (
        <button
          key={label}
          onClick={onClick}
          title={label}
          className={`flex items-center gap-1.5 px-3 py-2 text-xs uppercase tracking-wider transition-all ${
            active
              ? 'bg-luxury-ink text-luxury-cream'
              : 'text-luxury-bronze hover:text-luxury-ink hover:bg-luxury-cream'
          }`}
        >
          <Icon className="w-4 h-4" />
          {label}
        </button>
      ))}

      <div className="flex-1" />

      <button
        onClick={onExport}
        className="flex items-center gap-2 px-4 py-2 bg-luxury-ink text-luxury-cream text-xs uppercase tracking-wider hover:bg-luxury-charcoal transition-colors"
      >
        <Download className="w-4 h-4" />
        Export GLB
      </button>
    </div>
  );
}
