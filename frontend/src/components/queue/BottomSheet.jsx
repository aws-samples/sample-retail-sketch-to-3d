import { useState, useEffect } from 'react';
import { motion, useAnimation } from 'framer-motion';
import JobCard from './JobCard';

const COLLAPSED_HEIGHT = 60;
const EXPANDED_HEIGHT_VH = 50;
const EASING = [0.16, 1, 0.3, 1];

/**
 * BottomSheet — mobile-only (<768px) draggable sheet.
 * Collapsed: just the pill indicator (60px tall).
 * Expanded: slides up to 50vh with horizontal job cards.
 */
export default function BottomSheet({ jobs, onJobClick, activeJobCount }) {
  const [isMobile, setIsMobile] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const controls = useAnimation();

  useEffect(() => {
    const mql = window.matchMedia('(max-width: 767px)');
    const handler = (e) => setIsMobile(e.matches);
    setIsMobile(mql.matches);
    mql.addEventListener('change', handler);
    return () => mql.removeEventListener('change', handler);
  }, []);

  if (!isMobile) return null;

  const expandedHeight = window.innerHeight * (EXPANDED_HEIGHT_VH / 100);
  const dragRange = expandedHeight - COLLAPSED_HEIGHT;

  const handleDragEnd = (_event, info) => {
    const { velocity, offset } = info;
    if (offset.y < -60 || velocity.y < -400) {
      controls.start({ height: expandedHeight, transition: { duration: 0.4, ease: EASING } });
      setIsExpanded(true);
    } else {
      controls.start({ height: COLLAPSED_HEIGHT, transition: { duration: 0.4, ease: EASING } });
      setIsExpanded(false);
    }
  };

  return (
    <motion.div
      drag="y"
      dragConstraints={{ top: 0, bottom: 0 }}
      dragElastic={0.1}
      onDragEnd={handleDragEnd}
      animate={controls}
      initial={{ height: COLLAPSED_HEIGHT }}
      className="fixed bottom-0 left-0 right-0 bg-luxury-cream border-t border-luxury-sand/20 rounded-t-2xl z-50 touch-none overflow-hidden shadow-[0_-2px_12px_rgba(0,0,0,0.06)]"
    >
      <div className="flex items-center justify-center gap-3 py-3 cursor-grab active:cursor-grabbing">
        <div className="w-10 h-1 rounded-full bg-luxury-sand/40" />
        {activeJobCount > 0 && (
          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-luxury-gold text-white text-[10px] font-sans font-semibold">
            {activeJobCount}
          </span>
        )}
      </div>

      <div
        className="flex overflow-x-auto gap-3 px-4 pb-4"
        style={{
          opacity: isExpanded ? 1 : 0,
          transition: 'opacity 0.2s ease',
          pointerEvents: isExpanded ? 'auto' : 'none',
        }}
      >
        {jobs.map((job) => (
          <div key={job.id} className="flex-shrink-0 w-64">
            <JobCard job={job} onClick={() => onJobClick(job.id)} isActive={false} />
          </div>
        ))}
      </div>
    </motion.div>
  );
}
