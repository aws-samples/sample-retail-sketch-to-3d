import { useState, useRef, useEffect } from 'react';
import { ChevronDown } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import { PATTERNS } from '../data/patternData';
import PatternIcon from './PatternIcon';

export default function PatternSelect({ value, onChange, patternDetail, onDetailChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef(null);

  useEffect(() => {
    function handleClickOutside(event) {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const selected = PATTERNS.find((p) => p.value === value) || PATTERNS[0];
  const showDetail = value && value !== 'None (solid)';

  return (
    <div className="relative" ref={containerRef}>
      <label className="block section-label mb-2">Pattern</label>

      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-haspopup="listbox"
        aria-controls="listbox-pattern"
        className="w-full luxury-input px-4 py-2.5 text-sm text-left flex items-center gap-2.5"
      >
        {selected.value !== 'None (solid)' && (
          <PatternIcon pattern={selected.value} />
        )}
        <span className="flex-1 truncate">{selected.label}</span>
        <ChevronDown
          className={`w-3.5 h-3.5 text-luxury-bronze/60 transition-transform duration-200 flex-shrink-0 ${isOpen ? 'rotate-180' : ''}`}
        />
      </button>

      <AnimatePresence>
        {isOpen && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.15 }}
            role="listbox"
            id="listbox-pattern"
            className="absolute z-50 w-full mt-1 bg-white/95 backdrop-blur-sm border border-luxury-sand/30 shadow-lg max-h-56 overflow-auto"
          >
            {PATTERNS.map((pattern) => (
              <button
                key={pattern.value}
                onClick={() => {
                  onChange(pattern.value);
                  setIsOpen(false);
                }}
                role="option"
                aria-selected={pattern.value === value}
                className="w-full text-left px-4 py-2 text-sm text-luxury-ink hover:bg-luxury-parchment transition-colors border-b border-luxury-sand/10 last:border-0 flex items-center gap-2.5"
              >
                {pattern.value !== 'None (solid)' && (
                  <PatternIcon pattern={pattern.value} />
                )}
                <span>{pattern.label}</span>
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {showDetail && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.2 }}
            className="overflow-hidden"
          >
            <input
              type="text"
              value={patternDetail || ''}
              onChange={(e) => onDetailChange(e.target.value)}
              maxLength={120}
              placeholder="e.g., small scattered pink roses"
              className="w-full luxury-input px-4 py-2.5 text-sm placeholder:text-luxury-sand/60 mt-2"
            />
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
