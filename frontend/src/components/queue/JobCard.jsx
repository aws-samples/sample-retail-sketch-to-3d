import { useState, useEffect, useCallback } from 'react';
import { motion } from 'framer-motion';
import { AlertCircle, Circle, Clock, X } from 'lucide-react';
import { getUrl } from 'aws-amplify/storage';
import ProgressBar from './ProgressBar';

const toStoragePath = (key) => key && (key.startsWith('public/') ? key : `public/${key}`);

/** Relative time label: "just now", "2m ago", "1h ago". */
function useRelativeTime(timestamp) {
  const [label, setLabel] = useState('');

  useEffect(() => {
    if (!timestamp) return;
    const update = () => {
      const diff = Math.floor((Date.now() - timestamp) / 1000);
      if (diff < 10) setLabel('just now');
      else if (diff < 60) setLabel(`${diff}s ago`);
      else if (diff < 3600) setLabel(`${Math.floor(diff / 60)}m ago`);
      else setLabel(`${Math.floor(diff / 3600)}h ago`);
    };
    update();
    const id = setInterval(update, 15000);
    return () => clearInterval(id);
  }, [timestamp]);

  return label;
}

export default function JobCard({ job, onClick, isActive = false, onRemove }) {
  const isClickable = job.status === 'action_required' || job.status === 'ready';
  const isError = job.status === 'error';
  const timeLabel = useRelativeTime(job.createdAt);
  const [thumbUrl, setThumbUrl] = useState(null);

  const resolveThumb = useCallback(async () => {
    let key = null;
    if (job.status === 'ready' && job.result?.imageS3Key) {
      key = job.result.imageS3Key;
    } else if (job.status === 'generating_3d' && job.variantUrls && job.selectedVariantIndex != null) {
      key = job.variantUrls[job.selectedVariantIndex];
    }
    if (!key) { setThumbUrl(null); return; }
    try {
      const result = await getUrl({ path: toStoragePath(key) });
      setThumbUrl(result.url.toString());
    } catch {
      setThumbUrl(null);
    }
  }, [job.status, job.result?.imageS3Key, job.variantUrls, job.selectedVariantIndex]);

  useEffect(() => { resolveThumb(); }, [resolveThumb]);

  const showThumb = thumbUrl && (job.status === 'ready' || job.status === 'generating_3d');

  return (
    <motion.div
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, ease: [0.16, 1, 0.3, 1] }}
      onClick={isClickable ? onClick : undefined}
      className={`
        bg-white/80 backdrop-blur-sm border rounded-sm overflow-hidden
        ${isError ? 'border-red-200/60' : 'border-luxury-sand/20'}
        ${isActive ? 'ring-2 ring-luxury-gold' : ''}
        ${isClickable ? 'cursor-pointer hover:border-luxury-sand/40 hover:shadow-sm' : ''}
        transition-all duration-300
      `}
    >
      <div className="flex gap-0">
        {showThumb && (
          <div className="w-16 h-16 flex-shrink-0 bg-luxury-parchment/30">
            <img
              src={thumbUrl}
              alt={job.garmentType}
              className="w-full h-full object-cover"
              onError={(e) => { e.target.style.display = 'none'; }}
            />
          </div>
        )}

        <div className="flex-1 min-w-0 p-2.5 flex flex-col justify-center relative">
          {onRemove && (
            <button
              onClick={(e) => { e.stopPropagation(); onRemove(job.id); }}
              className="absolute top-1 right-1 w-5 h-5 flex items-center justify-center text-luxury-sand/40 hover:text-luxury-ink transition-colors"
              aria-label="Remove job"
            >
              <X className="w-3 h-3" />
            </button>
          )}

          <div className="flex items-baseline gap-1 min-w-0">
            <h3 className="font-serif text-sm text-luxury-ink font-medium truncate leading-tight capitalize">
              {job.garmentType || 'Garment'}
            </h3>
            {(job.color || job.material) && (
              <span className="text-[9px] text-luxury-sand font-sans truncate">
                {[job.color, job.material].filter(Boolean).join(' · ')}
              </span>
            )}
          </div>

          <div className="flex items-center justify-between mt-1 gap-2">
            <StatusBadge job={job} />
            {timeLabel && (
              <span className="flex items-center gap-1 text-[9px] text-luxury-sand/60 font-sans flex-shrink-0">
                <Clock className="w-2.5 h-2.5" />
                {timeLabel}
              </span>
            )}
          </div>

          {(job.status === 'generating_variants' || job.status === 'generating_3d') && (
            <div className="mt-1.5">
              <ProgressBar
                progress={job.progress}
                isIndeterminate={job.isIndeterminate}
                isComplete={false}
                isFailed={false}
              />
            </div>
          )}
        </div>
      </div>
    </motion.div>
  );
}

function StatusBadge({ job }) {
  switch (job.status) {
    case 'generating_variants':
      return (
        <span className="text-[9px] uppercase tracking-[0.1em] text-luxury-bronze font-sans font-medium">
          Generating variants
        </span>
      );
    case 'action_required':
      return (
        <span className="flex items-center gap-1">
          <Circle className="w-2 h-2 fill-luxury-gold text-luxury-gold" />
          <span className="text-[9px] uppercase tracking-[0.1em] text-luxury-gold font-sans font-semibold">
            Choose variant
          </span>
        </span>
      );
    case 'generating_3d':
      return (
        <span className="text-[9px] uppercase tracking-[0.1em] text-luxury-bronze font-sans font-medium">
          Sculpting 3D
        </span>
      );
    case 'ready':
      return (
        <span className="flex items-center gap-1">
          <Circle className="w-2 h-2 fill-emerald-500 text-emerald-500" />
          <span className="text-[9px] uppercase tracking-[0.1em] text-emerald-600 font-sans font-medium">
            Ready
          </span>
        </span>
      );
    case 'error':
      return (
        <span className="flex items-center gap-1">
          <AlertCircle className="w-2.5 h-2.5 text-red-400" />
          <span className="text-[9px] uppercase tracking-[0.1em] text-red-400 font-sans font-medium truncate max-w-[120px]">
            {job.errorMessage || 'Error'}
          </span>
        </span>
      );
    default:
      return null;
  }
}
