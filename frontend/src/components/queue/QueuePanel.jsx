import { useState, useEffect } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ChevronDown, Circle } from 'lucide-react';
import JobCard from './JobCard';

const EASING = [0.16, 1, 0.3, 1];

// Priority order: action_required first, then in-progress, then terminal
const STATUS_PRIORITY = {
  action_required: 0,
  generating_variants: 1,
  generating_3d: 2,
  ready: 3,
  error: 4,
};

const STATUS_DOT_COLOR = {
  action_required: 'bg-luxury-gold',
  generating_variants: 'bg-luxury-bronze animate-pulse',
  generating_3d: 'bg-luxury-bronze animate-pulse',
  ready: 'bg-emerald-500',
  error: 'bg-red-400',
};

function sortByPriority(jobs) {
  return [...jobs].sort((a, b) => {
    const pa = STATUS_PRIORITY[a.status] ?? 99;
    const pb = STATUS_PRIORITY[b.status] ?? 99;
    if (pa !== pb) return pa - pb;
    return b.createdAt - a.createdAt; // newest first within same priority
  });
}

/**
 * QueuePanel — collapsible right column with priority sorting.
 *
 * Collapsed (80px): vertical stack of status dots + total count
 * Expanded (320px): active jobs as full cards, completed jobs collapsed
 */
export default function QueuePanel({ jobs = [], onJobClick, onRemoveJob, activeDrawerJobId = null, isExpanded = false }) {
  const [showCompleted, setShowCompleted] = useState(false);

  const sorted = sortByPriority(jobs);
  const activeJobs = sorted.filter(j => j.status !== 'ready' && j.status !== 'error');
  const completedJobs = sorted.filter(j => j.status === 'ready' || j.status === 'error');

  if (!isExpanded) {
    return (
      <div className="h-full flex flex-col items-center pt-4 gap-2">
        <p className="text-[8px] uppercase tracking-[0.15em] text-luxury-bronze font-sans font-medium"
           style={{ writingMode: 'vertical-rl', textOrientation: 'mixed' }}>
          Queue
        </p>
        <div className="flex flex-col items-center gap-2 mt-2">
          {sorted.slice(0, 8).map((job) => (
            <button
              key={job.id}
              onClick={() => onJobClick(job.id)}
              className={`w-3 h-3 rounded-full ${STATUS_DOT_COLOR[job.status] || 'bg-luxury-sand'} transition-all duration-300 hover:scale-125`}
              title={`${job.garmentType} — ${job.status.replace('_', ' ')}`}
            />
          ))}
          {jobs.length > 8 && (
            <span className="text-[9px] text-luxury-bronze font-sans">+{jobs.length - 8}</span>
          )}
        </div>
        <div className="mt-auto pb-4">
          <span className="flex items-center justify-center w-5 h-5 rounded-full bg-luxury-sand/40 text-luxury-ink text-[10px] font-sans font-semibold">
            {jobs.length}
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col" style={{ width: 320 }}>
      <div className="px-3 pt-4 pb-2 flex items-center justify-between">
        <p className="text-[10px] uppercase tracking-[0.2em] text-luxury-bronze font-sans font-medium">
          Job Queue
        </p>
        <span className="text-[10px] text-luxury-sand font-sans">
          {jobs.length} job{jobs.length !== 1 ? 's' : ''}
        </span>
      </div>

      <div className="flex-1 overflow-y-auto px-3 pb-2">
        {activeJobs.length === 0 && completedJobs.length === 0 && (
          <div className="h-full flex items-center justify-center">
            <p className="text-[10px] uppercase tracking-[0.2em] text-luxury-sand font-sans">
              No active jobs
            </p>
          </div>
        )}

        <AnimatePresence>
          {activeJobs.map((job) => (
            <motion.div
              key={job.id}
              layout
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, height: 0 }}
              transition={{ duration: 0.3, ease: EASING }}
              className="mb-2"
            >
              <JobCard
                job={job}
                onClick={() => onJobClick(job.id)}
                onRemove={onRemoveJob}
                isActive={job.id === activeDrawerJobId}
              />
            </motion.div>
          ))}
        </AnimatePresence>

        {completedJobs.length > 0 && (
          <div className="mt-1 border-t border-luxury-sand/20 pt-2">
            <button
              onClick={() => setShowCompleted(!showCompleted)}
              className="w-full flex items-center justify-between py-1.5 group"
            >
              <div className="flex items-center gap-2">
                <span className="text-[10px] uppercase tracking-[0.15em] text-luxury-sand font-sans font-medium">
                  {completedJobs.length} completed
                </span>
                <div className="flex gap-1">
                  {completedJobs.slice(0, 5).map((job) => (
                    <Circle
                      key={job.id}
                      className={`w-1.5 h-1.5 ${job.status === 'ready' ? 'fill-emerald-500 text-emerald-500' : 'fill-red-400 text-red-400'}`}
                    />
                  ))}
                </div>
              </div>
              <ChevronDown className={`w-3 h-3 text-luxury-sand transition-transform duration-200 ${showCompleted ? 'rotate-180' : ''}`} />
            </button>

            <AnimatePresence>
              {showCompleted && (
                <motion.div
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: 'auto', opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.25, ease: EASING }}
                  className="overflow-hidden"
                >
                  {completedJobs.map((job) => (
                    <div key={job.id} className="mb-2">
                      <CompactJobRow job={job} onClick={() => onJobClick(job.id)} />
                    </div>
                  ))}
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        )}
      </div>
    </div>
  );
}

function CompactJobRow({ job, onClick }) {
  const isReady = job.status === 'ready';
  const isClickable = isReady;
  const [thumbUrl, setThumbUrl] = useState(null);

  useEffect(() => {
    const key = job.result?.imageS3Key;
    if (!key) return;
    import('aws-amplify/storage').then(({ getUrl }) => {
      const path = key.startsWith('public/') ? key : `public/${key}`;
      getUrl({ path }).then(r => setThumbUrl(r.url.toString())).catch(() => {});
    });
  }, [job.result?.imageS3Key]);

  const timeLabel = (() => {
    if (!job.createdAt) return '';
    const diff = Math.floor((Date.now() - job.createdAt) / 1000);
    if (diff < 60) return 'just now';
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
  })();

  return (
    <button
      onClick={isClickable ? onClick : undefined}
      className={`
        w-full flex items-center gap-2 px-1.5 py-1 rounded-sm text-left overflow-hidden
        bg-white/60 border border-luxury-sand/10
        ${isClickable ? 'cursor-pointer hover:bg-white/80 hover:border-luxury-sand/20' : ''}
        transition-colors duration-200
      `}
    >
      {thumbUrl ? (
        <div className="w-8 h-8 flex-shrink-0 bg-luxury-parchment/30 overflow-hidden">
          <img src={thumbUrl} alt="" className="w-full h-full object-cover" onError={(e) => { e.target.style.display = 'none'; }} />
        </div>
      ) : (
        <Circle className={`w-2 h-2 flex-shrink-0 ${isReady ? 'fill-emerald-500 text-emerald-500' : 'fill-red-400 text-red-400'}`} />
      )}

      <div className="flex-1 min-w-0">
        <span className="text-[10px] text-luxury-ink font-sans truncate block capitalize">
          {job.garmentType}{job.color ? ` · ${job.color}` : ''}
        </span>
        <span className="text-[8px] text-luxury-sand/60 font-sans">
          {timeLabel}
        </span>
      </div>

      <Circle className={`w-1.5 h-1.5 flex-shrink-0 ${isReady ? 'fill-emerald-500 text-emerald-500' : 'fill-red-400 text-red-400'}`} />
    </button>
  );
}
