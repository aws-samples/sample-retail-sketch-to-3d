import { motion } from 'framer-motion';

export default function MoodboardCard({ moodboard, disabled, onSelect }) {
  const gradientColors = moodboard.palette.join(', ');

  return (
    <motion.button
      type="button"
      onClick={disabled ? undefined : onSelect}
      disabled={disabled}
      whileHover={disabled ? {} : { scale: 1.03 }}
      whileTap={disabled ? {} : { scale: 0.98 }}
      className={`
        group relative flex-shrink-0 w-48 rounded-lg overflow-hidden border transition-all duration-500
        ${disabled
          ? 'border-luxury-sand/20 cursor-default grayscale opacity-50'
          : 'border-luxury-sand/40 cursor-pointer hover:border-luxury-bronze/50 hover:shadow-lg'
        }
      `}
      style={{ scrollSnapAlign: 'start' }}
    >
      <div
        className="relative w-full h-28"
        style={{
          background: `linear-gradient(135deg, ${gradientColors})`,
        }}
      >
        <div className="absolute inset-0 bg-gradient-to-t from-black/30 to-transparent" />
        {!disabled && (
          <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity duration-300">
            <span className="text-[9px] tracking-[0.2em] uppercase text-white bg-black/40 backdrop-blur-sm px-3 py-1.5 rounded-full border border-white/20">
              Generate
            </span>
          </div>
        )}
      </div>

      <div className="p-3 bg-white">
        <p className="text-[11px] tracking-wider uppercase text-luxury-ink font-medium truncate">
          {moodboard.name}
        </p>
        <div className="flex gap-1.5 mt-2">
          {moodboard.palette.map((hex, i) => (
            <span
              key={i}
              className="w-3.5 h-3.5 rounded-full border border-luxury-sand/30"
              style={{ backgroundColor: hex }}
            />
          ))}
        </div>
      </div>

      {!disabled && (
        <div className="absolute top-2 right-2">
          <span className="text-[8px] tracking-wider uppercase bg-white/90 text-luxury-ink px-2 py-0.5 rounded-full border border-luxury-sand/20 shadow-sm">
            ✨ Generate
          </span>
        </div>
      )}
    </motion.button>
  );
}
