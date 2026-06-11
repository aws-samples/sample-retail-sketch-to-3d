import { useState, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { motion, AnimatePresence } from 'framer-motion';
import { getUrl } from 'aws-amplify/storage';
import { X } from 'lucide-react';

const EASING = [0.16, 1, 0.3, 1];

const toStoragePath = (key) => key && (key.startsWith('public/') ? key : `public/${key}`);

/** Slide-out panel (portal) for picking one of the 5 variant images. */
export default function VariantDrawer({ job, onSelect, onClose }) {
  const [imageUrls, setImageUrls] = useState([]);

  const loadUrls = useCallback(async () => {
    if (!job?.variantUrls || job.variantUrls.length === 0) return;
    const urls = await Promise.all(
      job.variantUrls.map(async (key) => {
        if (!key) return null;
        try {
          const result = await getUrl({ path: toStoragePath(key) });
          return result.url.toString();
        } catch (e) {
          console.error('Error getting variant URL:', e);
          return null;
        }
      })
    );
    setImageUrls(urls);
  }, [job?.variantUrls]);

  useEffect(() => {
    loadUrls();
  }, [loadUrls]);

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onClose]);

  const variants = job?.variantMeta?.variants || [];

  const handleSelect = (index) => {
    onSelect(job.id, index);
  };

  return createPortal(
    <AnimatePresence>
      <div className="fixed inset-0 z-50 flex justify-end">
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.3, ease: EASING }}
          className="absolute inset-0 bg-luxury-ink/40 backdrop-blur-md"
          onClick={onClose}
        />

        <motion.div
          initial={{ x: '100%' }}
          animate={{ x: 0 }}
          exit={{ x: '100%' }}
          transition={{ duration: 0.5, ease: EASING }}
          className="relative w-full max-w-2xl bg-luxury-cream border-l border-luxury-sand/20 overflow-y-auto"
        >
          <div className="p-6 md:p-8">
            <button
              onClick={onClose}
              className="absolute top-4 right-4 w-8 h-8 flex items-center justify-center bg-luxury-sand/10 hover:bg-luxury-sand/20 text-luxury-ink transition-colors z-10"
              aria-label="Close"
            >
              <X className="w-4 h-4" />
            </button>

            <div className="mb-8">
              {job?.garmentType && (
                <p className="text-[10px] uppercase tracking-[0.2em] text-luxury-bronze font-sans font-medium mb-2">
                  {job.garmentType}
                </p>
              )}
              <h2 className="font-serif text-3xl md:text-4xl text-luxury-ink font-light tracking-wide">
                Select a Variant
              </h2>
              <div className="h-px bg-gradient-to-r from-luxury-gold/60 to-transparent mt-4" />
            </div>

            <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
              {imageUrls.map((url, i) => {
                if (!url) return null;
                const variant = variants[i] || {};
                return (
                  <motion.button
                    key={i}
                    initial={{ opacity: 0, y: 16 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: 0.15 + i * 0.08, duration: 0.5, ease: EASING }}
                    onClick={() => handleSelect(i)}
                    className="group text-left transition-all duration-300 hover:shadow-md focus:outline-none focus:ring-2 focus:ring-luxury-gold"
                  >
                    <div className="relative bg-white border border-luxury-sand/20 overflow-hidden">
                      <div className="aspect-square bg-luxury-parchment/30">
                        <img
                          src={url}
                          alt={`Variant ${i + 1}`}
                          className="w-full h-full object-contain"
                        />
                      </div>
                    </div>

                    <div className="pt-2 pb-1">
                      <div className="flex flex-wrap gap-1.5">
                        {variant.color && (
                          <span className="inline-block px-2 py-0.5 text-[9px] tracking-wider uppercase bg-luxury-parchment/60 text-luxury-bronze border border-luxury-sand/20">
                            {variant.color}
                          </span>
                        )}
                        {variant.material && (
                          <span className="inline-block px-2 py-0.5 text-[9px] tracking-wider uppercase bg-luxury-parchment/60 text-luxury-bronze border border-luxury-sand/20">
                            {variant.material}
                          </span>
                        )}
                        {variant.pattern && variant.pattern !== 'None (solid)' && (
                          <span className="inline-block px-2 py-0.5 text-[9px] tracking-wider uppercase bg-luxury-parchment/60 text-luxury-bronze border border-luxury-sand/20">
                            {variant.pattern}
                          </span>
                        )}
                      </div>
                    </div>
                  </motion.button>
                );
              })}
            </div>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>,
    document.body
  );
}
