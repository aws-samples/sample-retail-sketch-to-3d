import { motion } from 'framer-motion';

/**
 * Step indicator: two-digit numeral + label, with active/complete states
 * for workflow progress. `align` controls left vs right of label.
 */
export default function StepLabel({
  number,
  label,
  hint,
  active = false,
  complete = false,
  align = 'left',
}) {
  const isAlignRight = align === 'right';

  const numeralColor = active
    ? 'text-luxury-ink'
    : complete
      ? 'text-luxury-bronze'
      : 'text-editorial-slate';

  const labelColor = active
    ? 'text-luxury-ink'
    : complete
      ? 'text-editorial-slate'
      : 'text-editorial-gravel';

  return (
    <div
      className={`flex items-baseline gap-3 ${
        isAlignRight ? 'flex-row-reverse text-right' : ''
      }`}
    >
      <motion.span
        initial={false}
        animate={{
          opacity: active ? 1 : 0.55,
        }}
        transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
        className={`font-mono tabular-nums ${numeralColor} flex-shrink-0`}
        style={{
          fontSize: '11px',
          letterSpacing: '0.08em',
          fontWeight: 500,
        }}
      >
        {number}
      </motion.span>

      <div className={isAlignRight ? 'text-right' : ''}>
        <p
          className={`font-sans uppercase ${labelColor} transition-colors duration-300`}
          style={{
            fontSize: '10px',
            letterSpacing: '0.2em',
            fontWeight: 500,
          }}
        >
          {label}
        </p>
        {hint && (
          <p
            className={`font-sans mt-1 ${
              active ? 'text-editorial-gravel' : 'text-editorial-slate'
            } transition-colors duration-300`}
            style={{
              fontSize: '11px',
              letterSpacing: '0.005em',
              fontWeight: 400,
            }}
          >
            {hint}
          </p>
        )}
      </div>
    </div>
  );
}
