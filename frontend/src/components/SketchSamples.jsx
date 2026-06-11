import { useState } from 'react';
import { motion } from 'framer-motion';
import { Loader2 } from 'lucide-react';
import { SAMPLE_SKETCHES, loadSampleAsFile } from '../data/sampleSketches';
import StepLabel from './StepLabel';

/**
 * Vertical rail of sample sketches. Hovered row grows macOS-dock-style;
 * Framer Motion `layout` handles the push on siblings.
 */
export default function SketchSamples({
  onSketchChange,
  disabled,
  currentSketchName,
}) {
  const [loadingId, setLoadingId] = useState(null);
  const [hoveredId, setHoveredId] = useState(null);

  const handleSelect = async (sample) => {
    if (disabled || loadingId) return;
    setLoadingId(sample.file);
    try {
      const file = await loadSampleAsFile(sample);
      onSketchChange(file);
    } catch (err) {
      console.error('Failed to load sample sketch', err);
    } finally {
      setLoadingId(null);
    }
  };

  return (
    <aside className="w-full flex flex-col">
      <div className="flex items-start justify-between mb-5 short:mb-2 px-1 flex-shrink-0 gap-3">
        <StepLabel
          number="01"
          label="Starter Sketches"
          hint="Pick one to begin"
          active={!currentSketchName}
          complete={!!currentSketchName}
        />
        <p
          className="mono-meta text-editorial-slate flex-shrink-0 pt-1"
          style={{ fontSize: '10px' }}
        >
          {SAMPLE_SKETCHES.length}
        </p>
      </div>

      <div
        className="
          relative flex flex-col overflow-y-auto overflow-x-hidden
          pr-2 -mr-2
        "
        style={{
          height: 'min(720px, calc(100dvh - 220px))',
          minHeight: '200px',
          scrollbarWidth: 'thin',
          scrollbarColor: '#D4C9B8 transparent',
          maskImage:
            'linear-gradient(to bottom, transparent 0, #000 16px, #000 calc(100% - 16px), transparent 100%)',
          WebkitMaskImage:
            'linear-gradient(to bottom, transparent 0, #000 16px, #000 calc(100% - 16px), transparent 100%)',
        }}
        onMouseLeave={() => setHoveredId(null)}
      >
        {SAMPLE_SKETCHES.map((sample, idx) => {
          const isLoading = loadingId === sample.file;
          const isSelected = currentSketchName === sample.file;
          const isHovered = hoveredId === sample.file;

          return (
            <motion.button
              key={sample.file}
              type="button"
              layout
              onClick={() => handleSelect(sample)}
              onMouseEnter={() => !disabled && setHoveredId(sample.file)}
              disabled={disabled || loadingId !== null}
              initial={{ opacity: 0, x: -12 }}
              animate={{
                opacity: 1,
                x: 0,
              }}
              transition={{
                opacity: { duration: 0.4, delay: idx * 0.02, ease: [0.16, 1, 0.3, 1] },
                x: { duration: 0.4, delay: idx * 0.02, ease: [0.16, 1, 0.3, 1] },
                layout: { duration: 0.35, ease: [0.16, 1, 0.3, 1] },
              }}
              className={`
                group relative flex items-center
                text-left rounded-[6px] overflow-hidden
                flex-shrink-0
                ${disabled && !isSelected ? 'opacity-30 cursor-not-allowed' : 'cursor-pointer'}
                ${isSelected ? 'bg-luxury-parchment/70' : isHovered ? 'bg-luxury-cream' : 'bg-transparent'}
              `}
              style={{
                padding: isHovered || isSelected ? '12px 14px' : '10px 12px',
                transition: 'padding 0.35s cubic-bezier(0.16, 1, 0.3, 1), background-color 0.35s',
                marginBottom: '6px',
              }}
              aria-label={`Use ${sample.name} sketch (${sample.hint})`}
              aria-current={isSelected ? 'true' : undefined}
            >
              <motion.div
                layout
                className="relative flex-shrink-0 bg-white rounded-[4px] overflow-hidden"
                animate={{
                  width: isHovered || isSelected ? 144 : 112,
                  height: isHovered || isSelected ? 144 : 112,
                }}
                transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                style={{
                  boxShadow: isSelected
                    ? 'rgba(184, 152, 111, 0.5) 0px 0px 0px 1px'
                    : 'rgba(0, 0, 0, 0.075) 0px 0px 0px 0.5px inset',
                }}
              >
                <img
                  src={`/sketches/${sample.file}`}
                  alt=""
                  loading="lazy"
                  className="absolute inset-0 w-full h-full object-contain p-2"
                />
                {isLoading && (
                  <div className="absolute inset-0 flex items-center justify-center bg-luxury-cream/70 backdrop-blur-sm">
                    <Loader2 className="w-4 h-4 animate-spin text-luxury-bronze" />
                  </div>
                )}
              </motion.div>

              <motion.div
                layout
                className="min-w-0 flex-1"
                animate={{
                  marginLeft: isHovered || isSelected ? 18 : 14,
                }}
                transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
              >
                <motion.p
                  className={`font-serif leading-tight truncate ${
                    isSelected || isHovered ? 'text-luxury-ink' : 'text-luxury-charcoal'
                  }`}
                  animate={{
                    fontSize: isHovered || isSelected ? 18 : 15,
                  }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                  style={{
                    fontWeight: 400,
                    letterSpacing: '-0.01em',
                  }}
                >
                  {sample.name}
                </motion.p>
                <p
                  className="mono-meta truncate mt-0.5"
                  style={{ fontSize: '11px' }}
                >
                  {sample.hint}
                </p>
              </motion.div>
            </motion.button>
          );
        })}
      </div>
    </aside>
  );
}
