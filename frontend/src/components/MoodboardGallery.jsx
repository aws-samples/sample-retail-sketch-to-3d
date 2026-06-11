import { useState } from 'react';
import { motion } from 'framer-motion';
import { MOODBOARD_DATA } from '../data/moodboardData';
import StepLabel from './StepLabel';

/**
 * Vertical rail of trending moodboards. Hovered row grows macOS-dock-style;
 * Framer Motion `layout` handles the push on siblings.
 */
export default function MoodboardGallery({ hasSketch, onSelect }) {
  const [hoveredId, setHoveredId] = useState(null);

  return (
    <aside className="w-full flex flex-col">
      <div className="flex items-start justify-between mb-5 short:mb-2 px-1 flex-shrink-0 gap-3">
        <p
          className="mono-meta text-editorial-slate flex-shrink-0 pt-1"
          style={{ fontSize: '10px' }}
        >
          {MOODBOARD_DATA.length}
        </p>
        <StepLabel
          number="03"
          label="Trending Inspirations"
          hint="Or try a curated moodboard"
          active={hasSketch}
          align="right"
        />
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
        {MOODBOARD_DATA.map((moodboard, idx) => {
          const isHovered = hoveredId === moodboard.id;
          const gradientColors = moodboard.palette.join(', ');
          const disabled = !hasSketch;

          return (
            <motion.button
              key={moodboard.id}
              type="button"
              layout
              onClick={() => !disabled && onSelect(moodboard.id)}
              onMouseEnter={() => !disabled && setHoveredId(moodboard.id)}
              disabled={disabled}
              initial={{ opacity: 0, x: 12 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{
                opacity: { duration: 0.4, delay: idx * 0.02, ease: [0.16, 1, 0.3, 1] },
                x: { duration: 0.4, delay: idx * 0.02, ease: [0.16, 1, 0.3, 1] },
                layout: { duration: 0.35, ease: [0.16, 1, 0.3, 1] },
              }}
              className={`
                group relative flex items-center
                text-left rounded-[6px] overflow-hidden flex-shrink-0
                ${disabled ? 'opacity-30 cursor-not-allowed' : 'cursor-pointer'}
                ${isHovered ? 'bg-luxury-cream' : 'bg-transparent'}
              `}
              style={{
                padding: isHovered ? '12px 14px' : '10px 12px',
                transition: 'padding 0.35s cubic-bezier(0.16, 1, 0.3, 1), background-color 0.35s',
                marginBottom: '6px',
              }}
              aria-label={`Generate from ${moodboard.name} moodboard`}
            >
              <motion.div
                layout
                className="relative flex-shrink-0 rounded-[4px] overflow-hidden"
                animate={{
                  width: isHovered ? 144 : 112,
                  height: isHovered ? 144 : 112,
                }}
                transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                style={{
                  background: `linear-gradient(135deg, ${gradientColors})`,
                  boxShadow: 'rgba(0, 0, 0, 0.075) 0px 0px 0px 0.5px inset',
                }}
              >
                <div className="absolute inset-0 bg-gradient-to-t from-black/20 to-transparent" />
              </motion.div>

              <motion.div
                layout
                className="min-w-0 flex-1"
                animate={{
                  marginLeft: isHovered ? 18 : 14,
                }}
                transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
              >
                <motion.p
                  className={`font-serif leading-tight truncate ${
                    isHovered ? 'text-luxury-ink' : 'text-luxury-charcoal'
                  }`}
                  animate={{
                    fontSize: isHovered ? 18 : 15,
                  }}
                  transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                  style={{
                    fontWeight: 400,
                    letterSpacing: '-0.01em',
                  }}
                >
                  {moodboard.name}
                </motion.p>

                <div className="flex items-center gap-1.5 mt-2">
                  {moodboard.palette.map((hex, i) => (
                    <motion.span
                      key={i}
                      className="rounded-full flex-shrink-0"
                      animate={{
                        width: isHovered ? 12 : 9,
                        height: isHovered ? 12 : 9,
                      }}
                      transition={{ duration: 0.35, ease: [0.16, 1, 0.3, 1] }}
                      style={{
                        backgroundColor: hex,
                        boxShadow: 'rgba(0, 0, 0, 0.12) 0px 0px 0px 0.5px',
                      }}
                    />
                  ))}
                </div>
              </motion.div>
            </motion.button>
          );
        })}
      </div>
    </aside>
  );
}
