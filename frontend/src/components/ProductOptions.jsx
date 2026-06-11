import { useState, useEffect, useRef } from 'react';
import { ChevronDown } from 'lucide-react';
import { motion, AnimatePresence } from 'framer-motion';
import CustomSelect from './CustomSelect';
import PatternSelect from './PatternSelect';
import StepLabel from './StepLabel';

const CLOTHING_TYPES = [
  'jacket', 'blazer', 'coat', 'shirt', 'blouse', 't-shirt', 'hoodie',
  'sweater', 'cardigan', 'vest', 'tank top', 'polo',
  'trench coat', 'parka', 'bomber jacket', 'leather jacket', 'denim jacket',
  'pants', 'jeans', 'shorts', 'skirt', 'trousers',
  'dress', 'maxi dress', 'mini dress', 'jumpsuit',
  'bag', 'handbag', 'tote bag', 'backpack', 'clutch', 'crossbody bag',
  'shoes', 'boots', 'sneakers', 'heels', 'sandals', 'loafers',
];

const COLORS = [
  'black', 'white', 'off-white', 'ivory', 'cream', 'beige', 'tan',
  'camel', 'brown', 'chocolate', 'cognac',
  'gray', 'charcoal', 'light gray', 'silver',
  'navy blue', 'blue', 'royal blue', 'light blue', 'sky blue', 'teal',
  'red', 'burgundy', 'wine', 'maroon', 'pink', 'blush', 'coral',
  'green', 'olive', 'forest green', 'emerald', 'sage',
  'yellow', 'mustard', 'gold',
  'purple', 'lavender', 'plum',
  'orange', 'rust', 'terracotta',
];

const MATERIALS = [
  'cotton', 'linen', 'silk', 'wool', 'cashmere', 'leather',
  'suede', 'denim', 'canvas', 'velvet', 'satin',
  'polyester', 'nylon', 'spandex',
  'tweed', 'corduroy', 'fleece',
];

const COLOR_HEX_MAP = {
  'black': '#1a1a1a', 'white': '#f9f9f9', 'off-white': '#f5f0e8',
  'ivory': '#fffff0', 'cream': '#fffdd0', 'beige': '#f5f5dc',
  'tan': '#d2b48c', 'camel': '#c19a6b', 'brown': '#8b4513',
  'chocolate': '#7b3f00', 'cognac': '#9b4800',
  'gray': '#9e9e9e', 'charcoal': '#36454f', 'light gray': '#d3d3d3', 'silver': '#c0c0c0',
  'navy blue': '#001f5b', 'blue': '#4169e1', 'royal blue': '#2251cc',
  'light blue': '#add8e6', 'sky blue': '#87ceeb', 'teal': '#008080',
  'red': '#c0392b', 'burgundy': '#800020', 'wine': '#722f37',
  'maroon': '#7b0000', 'pink': '#f48fb1', 'blush': '#f8c8c0', 'coral': '#ff7f50',
  'green': '#2e7d32', 'olive': '#6b7a10', 'forest green': '#228b22',
  'emerald': '#50c878', 'sage': '#87a878',
  'yellow': '#f9c107', 'mustard': '#e3a800', 'gold': '#c9a84c',
  'purple': '#7b1fa2', 'lavender': '#b39ddb', 'plum': '#8e24aa',
  'orange': '#e65100', 'rust': '#b7410e', 'terracotta': '#c0604a',
};

function ColorSelect({ value, onChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState(value || '');
  const containerRef = useRef(null);

  useEffect(() => { setSearch(value || ''); }, [value]);

  useEffect(() => {
    const handler = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) setIsOpen(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const filtered = COLORS.filter(c => c.toLowerCase().includes(search.toLowerCase()));
  const selectedHex = COLOR_HEX_MAP[value] || null;

  return (
    <div className="relative" ref={containerRef}>
      <label className="block section-label mb-2">Color</label>
      <div className="relative">
        {selectedHex && (
          <span
            className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5 rounded-full border border-luxury-sand/40 flex-shrink-0"
            style={{ backgroundColor: selectedHex }}
          />
        )}
        <input
          type="text"
          value={search}
          onChange={(e) => { setSearch(e.target.value); onChange(e.target.value); setIsOpen(true); }}
          onFocus={() => setIsOpen(true)}
          placeholder="Enter color"
          className={`w-full luxury-input py-2.5 text-sm placeholder:text-luxury-sand/60 ${selectedHex ? 'pl-8 pr-4' : 'px-4'}`}
        />
        <button type="button" onClick={() => setIsOpen(!isOpen)} aria-label="Toggle color dropdown" aria-expanded={isOpen} aria-haspopup="listbox" aria-controls="listbox-color" className="absolute right-3 top-1/2 -translate-y-1/2 text-luxury-bronze/60 hover:text-luxury-bronze transition-colors">
          <ChevronDown className={`w-3.5 h-3.5 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`} />
        </button>
      </div>
      <AnimatePresence>
        {isOpen && filtered.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.15 }}
            role="listbox"
            id="listbox-color"
            className="absolute z-50 w-full mt-1 bg-white/95 backdrop-blur-sm border border-luxury-sand/30 shadow-lg max-h-56 overflow-auto"
          >
            {filtered.map((color) => (
              <button
                key={color}
                onClick={() => { onChange(color); setSearch(color); setIsOpen(false); }}
                role="option"
                aria-selected={color === value}
                className="w-full text-left px-4 py-2 text-sm text-luxury-ink hover:bg-luxury-parchment transition-colors border-b border-luxury-sand/10 last:border-0 flex items-center gap-3"
              >
                <span
                  className="w-4 h-4 rounded-full border border-luxury-sand/30 flex-shrink-0"
                  style={{ backgroundColor: COLOR_HEX_MAP[color] || '#ccc' }}
                />
                <span className="capitalize">{color}</span>
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export default function ProductOptions({ values, onChange, analyzing, detected, onRedetect, hasSketch }) {
  const handleChange = (field, value) => {
    onChange({ ...values, [field]: value });
  };

  return (
    <div>
      <div className="mb-5 short:mb-2">
        <StepLabel
          number="02"
          label="Design Details"
          hint={hasSketch ? 'Refine material, color, pattern' : 'Unlocks once you pick a sketch'}
          active={hasSketch}
        />
      </div>

      <div className="border-t border-luxury-sand/30 pt-6 short:pt-3">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-5 short:gap-y-3">
          <div className="relative">
            <CustomSelect
              label="Type"
              value={values.garmentType}
              onChange={(val) => handleChange('garmentType', val)}
              options={CLOTHING_TYPES}
            />
            {analyzing ? (
              <div className="absolute right-8 top-9 text-xs text-luxury-bronze/60 animate-pulse">
                Detecting...
              </div>
            ) : detected ? (
              <div className="mt-1.5 flex items-center gap-2">
                <span className="inline-flex items-center gap-1 text-[10px] tracking-wide text-emerald-700 bg-emerald-50 border border-emerald-200/60 px-2 py-0.5 rounded-full">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                  Detected by Claude Haiku 4.5
                </span>
                <button
                  type="button"
                  onClick={onRedetect}
                  className="text-[10px] tracking-wide text-luxury-bronze/50 hover:text-luxury-bronze transition-colors underline underline-offset-2"
                >
                  Re-detect
                </button>
              </div>
            ) : hasSketch ? (
              <div className="mt-1.5">
                <button
                  type="button"
                  onClick={onRedetect}
                  className="text-[10px] tracking-wide text-luxury-bronze/50 hover:text-luxury-bronze transition-colors underline underline-offset-2"
                >
                  Auto-detect type
                </button>
              </div>
            ) : null}
          </div>

          <ColorSelect
            value={values.color}
            onChange={(val) => handleChange('color', val)}
          />

          <CustomSelect
            label="Material"
            value={values.material}
            onChange={(val) => handleChange('material', val)}
            options={MATERIALS}
          />

          <PatternSelect
            value={values.pattern || 'None (solid)'}
            onChange={(val) => handleChange('pattern', val)}
            patternDetail={values.patternDetail || ''}
            onDetailChange={(val) => handleChange('patternDetail', val)}
          />
        </div>
      </div>
    </div>
  );
}
