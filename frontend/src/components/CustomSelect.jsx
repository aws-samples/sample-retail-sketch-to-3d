import { useState, useRef, useEffect } from 'react';
import { ChevronDown } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';

export default function CustomSelect({ label, value, onChange, options, placeholder }) {
  const [isOpen, setIsOpen] = useState(false);
  const listboxId = `listbox-${label.toLowerCase().replace(/\s+/g, '-')}`;
  const [inputValue, setInputValue] = useState(value || '');
  const [filteredOptions, setFilteredOptions] = useState(options);
  const containerRef = useRef(null);

  useEffect(() => {
    setInputValue(value || '');
  }, [value]);

  useEffect(() => {
    const filtered = options.filter(opt =>
      opt.toLowerCase().includes(inputValue.toLowerCase())
    );
    setFilteredOptions(filtered);
  }, [inputValue, options]);

  useEffect(() => {
    function handleClickOutside(event) {
      if (containerRef.current && !containerRef.current.contains(event.target)) {
        setIsOpen(false);
      }
    }
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleInputChange = (e) => {
    setInputValue(e.target.value);
    onChange(e.target.value);
    setIsOpen(true);
  };

  const handleSelectOption = (option) => {
    setInputValue(option);
    onChange(option);
    setIsOpen(false);
  };

  return (
    <div className="relative" ref={containerRef}>
      <label className="block section-label mb-2">
        {label}
      </label>
      <div className="relative">
        <input
          type="text"
          value={inputValue}
          onChange={handleInputChange}
          onFocus={() => setIsOpen(true)}
          placeholder={placeholder || `Enter ${label.toLowerCase()}`}
          className="w-full luxury-input px-4 py-2.5 text-sm placeholder:text-luxury-sand/60"
        />
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          aria-label={`Toggle ${label.toLowerCase()} dropdown`}
          aria-expanded={isOpen}
          aria-haspopup="listbox"
          aria-controls={listboxId}
          className="absolute right-3 top-1/2 -translate-y-1/2 text-luxury-bronze/60 hover:text-luxury-bronze transition-colors"
        >
          <ChevronDown className={`w-3.5 h-3.5 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
        </button>
      </div>

      <AnimatePresence>
        {isOpen && filteredOptions.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.15 }}
            role="listbox"
            id={listboxId}
            className="absolute z-50 w-full mt-1 bg-white/95 backdrop-blur-sm border border-luxury-sand/30 shadow-lg max-h-56 overflow-auto"
          >
            {filteredOptions.map((option, index) => (
              <button
                key={index}
                onClick={() => handleSelectOption(option)}
                role="option"
                aria-selected={option === value}
                className="w-full text-left px-4 py-2 text-sm text-luxury-ink hover:bg-luxury-parchment hover:border-l-2 hover:border-l-luxury-bronze/40 hover:pl-3.5 transition-all duration-150 border-b border-luxury-sand/10 last:border-0"
              >
                {option.charAt(0).toUpperCase() + option.slice(1)}
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
