import { useState } from 'react';
import { motion, AnimatePresence } from 'framer-motion';
import { ChevronDown } from 'lucide-react';

export default function AdvancedSettings({ values, onChange }) {
  const [isOpen, setIsOpen] = useState(false);

  const handleChange = (field, value) => {
    onChange({ ...values, [field]: value });
  };

  return (
    <div className="border-t border-luxury-sand/30">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="w-full py-5 short:py-2 flex items-center justify-between group"
      >
        <p className="section-label">Advanced Parameters</p>
        <ChevronDown className={`w-3.5 h-3.5 text-luxury-bronze transition-transform duration-300 ${isOpen ? 'rotate-180' : ''}`} />
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
            className="overflow-hidden"
          >
            <div className="pb-6 space-y-7">
              <div>
                <label className="block section-label mb-3">
                  Seed
                </label>
                <input
                  type="number"
                  value={values.seed || ''}
                  onChange={(e) => handleChange('seed', e.target.value ? parseInt(e.target.value) : null)}
                  placeholder="Random"
                  aria-label="Seed value"
                  className="w-full luxury-input px-4 py-3 text-sm placeholder:text-luxury-sand/60"
                />
                <p className="text-[10px] text-luxury-sand mt-2 tracking-wide">
                  For reproducible results
                </p>
              </div>

              <div className="flex items-center justify-between pt-5 border-t border-luxury-sand/20">
                <div>
                  <p className="section-label">Generate Video</p>
                  <p className="text-[10px] text-luxury-sand mt-1 tracking-wide">
                    PBR turntable render
                  </p>
                </div>
                <label className="relative inline-flex items-center cursor-pointer">
                  <input
                    type="checkbox"
                    checked={values.generateVideo ?? false}
                    onChange={(e) => handleChange('generateVideo', e.target.checked)}
                    aria-label="Generate video"
                    className="sr-only peer"
                  />
                  <div className="w-10 h-5 bg-luxury-sand/40 peer-focus:outline-none rounded-full peer peer-checked:after:translate-x-full peer-checked:after:border-white after:content-[''] after:absolute after:top-[2px] after:left-[2px] after:bg-white after:border-luxury-sand/30 after:border after:rounded-full after:h-4 after:w-4 after:transition-all peer-checked:bg-luxury-gold/80"></div>
                </label>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
