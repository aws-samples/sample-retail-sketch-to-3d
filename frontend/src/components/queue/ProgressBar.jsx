import { motion, AnimatePresence } from 'framer-motion';

/** Pure presentational progress bar. Simulation lives in useJobQueue. */
export default function ProgressBar({
  progress = 0,
  isIndeterminate = false,
  isComplete = false,
  isFailed = false,
}) {
  return (
    <AnimatePresence>
      {!isFailed && (
        <motion.div
          initial={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.3, ease: 'easeOut' }}
          className="w-full h-1 rounded-full bg-luxury-sand/20 overflow-hidden"
        >
          {isIndeterminate ? (
            <div className="h-full w-full progress-shimmer" />
          ) : (
            <div
              className="h-full bg-gradient-to-r from-luxury-gold/60 to-luxury-gold rounded-full"
              style={{
                width: `${isComplete ? 100 : Math.min(progress, 100)}%`,
                transition: isComplete
                  ? 'width 300ms cubic-bezier(0.16, 1, 0.3, 1)'
                  : 'width 400ms cubic-bezier(0.16, 1, 0.3, 1)',
              }}
            />
          )}
        </motion.div>
      )}
    </AnimatePresence>
  );
}
