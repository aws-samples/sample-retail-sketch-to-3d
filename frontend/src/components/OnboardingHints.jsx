import { useState, useEffect, useRef } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { Sparkles, X } from 'lucide-react';

const EASING = [0.16, 1, 0.3, 1];
const DISMISSED_KEY = 'sketch-to-3d-onboarding-dismissed';

/**
 * Three contextual hints: welcome banner (no sketch), moodboard nudge
 * (sketch but no generation yet), queue hint (just generated).
 *
 * `userDidGenerate` must be set explicitly by the parent — we can't infer
 * it from job count, since localStorage restore re-hydrates jobs without
 * a true user action.
 */
export default function OnboardingHints({ hasSketch, userDidGenerate }) {
  const [bannerDismissed, setBannerDismissed] = useState(() => {
    try { return localStorage.getItem(DISMISSED_KEY) === 'true'; } catch { return false; }
  });
  const [showMoodboardNudge, setShowMoodboardNudge] = useState(false);
  const [showQueueHint, setShowQueueHint] = useState(false);
  const queueHintShown = useRef(false);

  useEffect(() => {
    if (hasSketch && !userDidGenerate) {
      setShowMoodboardNudge(true);
    } else {
      setShowMoodboardNudge(false);
    }
  }, [hasSketch, userDidGenerate]);

  useEffect(() => {
    if (userDidGenerate && !queueHintShown.current) {
      queueHintShown.current = true;
      setShowQueueHint(true);
      const timer = setTimeout(() => setShowQueueHint(false), 4000);
      return () => clearTimeout(timer);
    }
  }, [userDidGenerate]);

  const dismissBanner = () => {
    setBannerDismissed(true);
    try { localStorage.setItem(DISMISSED_KEY, 'true'); } catch { /* ignore */ }
  };

  return (
    <>
      <AnimatePresence>
        {!bannerDismissed && !hasSketch && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.4, ease: EASING }}
            className="mx-auto max-w-2xl mb-6 short:mb-3"
          >
            <div className="flex items-center gap-3 px-5 py-3.5 short:py-2 bg-luxury-gold/5 border border-luxury-gold/15 backdrop-blur-sm">
              <Sparkles className="w-4 h-4 text-luxury-gold flex-shrink-0" />
              <p className="text-[11px] text-luxury-ink/70 font-sans tracking-wide flex-1 leading-relaxed">
                Welcome to the AI Design Studio. Upload a sketch to begin, then choose a trend or customize your design.
              </p>
              <button
                onClick={dismissBanner}
                className="flex-shrink-0 w-5 h-5 flex items-center justify-center text-luxury-sand/50 hover:text-luxury-ink transition-colors"
                aria-label="Dismiss"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {showMoodboardNudge && (
          <motion.div
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.3, ease: EASING, delay: 0.6 }}
            className="text-center mb-3"
          >
            <p className="text-[10px] text-luxury-bronze/50 font-sans tracking-wide">
              Pick a trending moodboard above for instant inspiration, or customize every detail below
            </p>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {showQueueHint && (
          <motion.div
            initial={{ opacity: 0, x: 20 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: 20 }}
            transition={{ duration: 0.4, ease: EASING }}
            className="fixed top-1/2 right-24 z-40 hidden md:block"
          >
            <div className="px-4 py-2.5 bg-luxury-ink/90 backdrop-blur-sm text-luxury-cream text-[10px] font-sans tracking-wide shadow-lg">
              Your design is generating in the queue →
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
