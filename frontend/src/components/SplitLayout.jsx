import { motion } from 'framer-motion';

const EASING = [0.16, 1, 0.3, 1];

/**
 * SplitLayout — responsive split with collapsible queue panel.
 *
 * - 0 jobs: studio 100%, no queue
 * - 1+ jobs collapsed: studio calc(100% - 80px), queue 80px
 * - 1+ jobs expanded: studio calc(100% - 320px), queue 320px
 * - Mobile (<768px): studio 100%, queue hidden (BottomSheet handles it)
 */
export default function SplitLayout({ studio, queuePanel, hasJobs = false, hasActiveJobs = false, isQueueExpanded = false, onToggleQueue }) {
  if (!hasJobs || !hasActiveJobs) {
    return (
      <div className="w-full min-h-0">
        {studio}
      </div>
    );
  }

  const queueWidth = isQueueExpanded ? 320 : 80;

  return (
    <div className="flex min-h-0 w-full">
      <motion.div
        className="overflow-y-auto min-h-0 hidden md:block"
        animate={{ width: `calc(100% - ${queueWidth}px)` }}
        transition={{ duration: 0.3, ease: EASING }}
        style={{ flexShrink: 0 }}
      >
        {studio}
      </motion.div>

      <div className="md:hidden w-full overflow-y-auto min-h-0">
        {studio}
      </div>

      <motion.div
        className="hidden md:flex flex-col overflow-hidden min-h-0 border-l border-luxury-sand/20"
        animate={{ width: queueWidth }}
        transition={{ duration: 0.3, ease: EASING }}
        onMouseEnter={onToggleQueue ? () => onToggleQueue(true) : undefined}
        onMouseLeave={onToggleQueue ? () => onToggleQueue(false) : undefined}
        style={{ flexShrink: 0 }}
      >
        {queuePanel}
      </motion.div>
    </div>
  );
}
