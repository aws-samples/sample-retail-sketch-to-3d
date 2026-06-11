import { useRef, useEffect, useState, useCallback } from 'react';
import { motion } from 'framer-motion';

export default function ModelViewer({ modelUrl, children }) {
  const [progress, setProgress] = useState(0);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    import('@google/model-viewer');
  }, []);

  useEffect(() => {
    setProgress(0);
    setLoaded(false);
  }, [modelUrl]);

  // Ref callback (not useRef + useEffect) so listeners attach synchronously
  // when <model-viewer> mounts — before any progress/load event can fire.
  const attach = useCallback((el) => {
    if (!el) return;

    // Cached assets may already be loaded at attach time, in which case
    // no further progress/load event will fire.
    if (el.loaded) {
      setProgress(100);
      setLoaded(true);
      return;
    }

    const onProgress = (event) => {
      const pct = Math.round((event.detail?.totalProgress ?? 0) * 100);
      setProgress(pct);
      if (pct >= 100) setLoaded(true);
    };
    const onLoad = () => {
      setProgress(100);
      setLoaded(true);
    };

    el.addEventListener('progress', onProgress);
    el.addEventListener('load', onLoad);
  }, []);

  if (!modelUrl) return null;

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
    >
      <p className="section-label mb-4 short:mb-2">3D Preview</p>
      <div className="relative aspect-square short:aspect-auto short:h-[55vh] short:max-h-[500px] bg-white/80 border border-luxury-sand/20 overflow-hidden">
        <model-viewer
          key={modelUrl}
          ref={attach}
          src={modelUrl}
          alt="3D model preview"
          camera-controls
          auto-rotate
          auto-rotate-delay="0"
          shadow-intensity="0.6"
          shadow-softness="0.8"
          environment-image="neutral"
          /* ACES tone mapping preserves bright whites better than the
             Khronos "commerce" profile, which compresses highlights and
             makes white satin read as grey/beige. */
          tone-mapping="aces"
          exposure="1.1"
          camera-orbit="0deg 75deg 105%"
          interaction-prompt="none"
          style={{
            width: '100%',
            height: '100%',
            backgroundColor: '#faf8f4',
          }}
        />
        {!loaded && (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-white/70 backdrop-blur-sm pointer-events-none z-10">
            <div className="w-32 h-px bg-luxury-sand/30 relative overflow-hidden">
              <div
                className="absolute inset-y-0 left-0 bg-luxury-ink transition-[width] duration-300 ease-out"
                style={{ width: `${Math.max(progress, 2)}%` }}
              />
            </div>
            <p className="mt-3 text-[10px] tracking-[0.15em] uppercase text-luxury-sand font-sans">
              Loading 3D{progress > 0 ? ` · ${progress}%` : ''}
            </p>
          </div>
        )}
      </div>
      <p className="text-[10px] text-luxury-sand/50 mt-3 text-center tracking-wide font-sans">
        Drag to rotate &middot; Scroll to zoom &middot; Pinch on mobile
      </p>
      {children}
    </motion.div>
  );
}
