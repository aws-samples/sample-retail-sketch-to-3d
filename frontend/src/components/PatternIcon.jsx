/**
 * SVG pattern thumbnails — inline, no external files needed.
 * Each pattern is a 32x32 SVG that visually represents the texture.
 */
const PATTERN_SVGS = {
  'Floral': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fef9f0" />
      <circle cx="10" cy="10" r="3" fill="#e8a0b4" />
      <circle cx="22" cy="8" r="2.5" fill="#d4849c" />
      <circle cx="16" cy="20" r="3.5" fill="#e8a0b4" />
      <circle cx="26" cy="24" r="2" fill="#d4849c" />
      <circle cx="6" cy="26" r="2.5" fill="#e8a0b4" />
      <circle cx="10" cy="10" r="1" fill="#f0c8d4" />
      <circle cx="16" cy="20" r="1.2" fill="#f0c8d4" />
    </svg>
  ),
  'Rose floral': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fff5f5" />
      <circle cx="10" cy="12" r="4" fill="#e57373" opacity="0.7" />
      <circle cx="12" cy="10" r="3" fill="#ef9a9a" opacity="0.6" />
      <circle cx="24" cy="22" r="3.5" fill="#e57373" opacity="0.7" />
      <circle cx="22" cy="20" r="2.5" fill="#ef9a9a" opacity="0.6" />
      <path d="M8 16 Q10 14 12 16" stroke="#66bb6a" strokeWidth="0.8" fill="none" />
      <path d="M22 26 Q24 24 26 26" stroke="#66bb6a" strokeWidth="0.8" fill="none" />
    </svg>
  ),
  'Tropical floral': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#e8f5e9" />
      <path d="M4 28 Q8 16 16 12" stroke="#2e7d32" strokeWidth="1.5" fill="none" />
      <path d="M28 28 Q24 18 18 14" stroke="#388e3c" strokeWidth="1.2" fill="none" />
      <circle cx="16" cy="10" r="3" fill="#ff7043" opacity="0.8" />
      <circle cx="8" cy="22" r="2" fill="#ffab91" opacity="0.7" />
      <path d="M12 20 Q14 16 16 20" stroke="#43a047" strokeWidth="1" fill="#66bb6a" opacity="0.4" />
    </svg>
  ),
  'Thin stripes': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#f5f5f5" />
      {[4, 8, 12, 16, 20, 24, 28].map(x => <line key={x} x1={x} y1="0" x2={x} y2="32" stroke="#90a4ae" strokeWidth="0.6" />)}
    </svg>
  ),
  'Wide stripes': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#f5f5f5" />
      {[0, 16].map(x => <rect key={x} x={x} y="0" width="8" height="32" fill="#78909c" opacity="0.3" />)}
    </svg>
  ),
  'Pinstripes': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#263238" />
      {[5, 11, 17, 23, 29].map(x => <line key={x} x1={x} y1="0" x2={x} y2="32" stroke="#546e7a" strokeWidth="0.4" />)}
    </svg>
  ),
  'Plaid': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#e8d5b7" />
      {[0, 16].map(x => <rect key={`h${x}`} x="0" y={x} width="32" height="6" fill="#8d6e63" opacity="0.3" />)}
      {[0, 16].map(x => <rect key={`v${x}`} x={x} y="0" width="6" height="32" fill="#5d4037" opacity="0.25" />)}
    </svg>
  ),
  'Tartan': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#1b5e20" />
      {[0, 16].map(x => <rect key={`h${x}`} x="0" y={x} width="32" height="4" fill="#b71c1c" opacity="0.6" />)}
      {[0, 16].map(x => <rect key={`v${x}`} x={x} y="0" width="4" height="32" fill="#b71c1c" opacity="0.5" />)}
      <line x1="8" y1="0" x2="8" y2="32" stroke="#fdd835" strokeWidth="0.5" opacity="0.7" />
      <line x1="24" y1="0" x2="24" y2="32" stroke="#fdd835" strokeWidth="0.5" opacity="0.7" />
    </svg>
  ),
  'Polka dots': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fff8e1" />
      {[[6,6],[18,6],[12,16],[6,26],[18,26],[24,16]].map(([x,y],i) => <circle key={i} cx={x} cy={y} r="2.5" fill="#e65100" opacity="0.6" />)}
    </svg>
  ),
  'Geometric': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#eceff1" />
      <polygon points="16,2 30,16 16,30 2,16" fill="none" stroke="#455a64" strokeWidth="1" />
      <polygon points="16,8 24,16 16,24 8,16" fill="#78909c" opacity="0.3" />
    </svg>
  ),
  'Leopard print': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#d4a056" />
      {[[6,6,3],[16,4,2.5],[26,10,2],[10,18,2.5],[22,20,3],[6,28,2],[18,28,2.5]].map(([x,y,r],i) =>
        <ellipse key={i} cx={x} cy={y} rx={r} ry={r*0.7} fill="#3e2723" opacity="0.7" transform={`rotate(${i*25} ${x} ${y})`} />
      )}
    </svg>
  ),
  'Zebra print': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fafafa" />
      <path d="M0 4 Q8 2 16 6 Q24 10 32 8" stroke="#212121" strokeWidth="3" fill="none" />
      <path d="M0 14 Q10 10 20 14 Q28 18 32 16" stroke="#212121" strokeWidth="2.5" fill="none" />
      <path d="M0 24 Q6 20 14 24 Q22 28 32 26" stroke="#212121" strokeWidth="3" fill="none" />
    </svg>
  ),
  'Cow print': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fafafa" />
      <ellipse cx="8" cy="10" rx="6" ry="5" fill="#212121" opacity="0.85" />
      <ellipse cx="24" cy="8" rx="4" ry="3" fill="#212121" opacity="0.85" />
      <ellipse cx="18" cy="24" rx="7" ry="4" fill="#212121" opacity="0.85" />
      <ellipse cx="4" cy="28" rx="3" ry="2.5" fill="#212121" opacity="0.85" />
    </svg>
  ),
  'Snake print': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#8d6e63" />
      {[[4,4],[12,4],[20,4],[28,4],[8,12],[16,12],[24,12],[4,20],[12,20],[20,20],[28,20],[8,28],[16,28],[24,28]].map(([x,y],i) =>
        <polygon key={i} points={`${x},${y-3} ${x+3},${y} ${x},${y+3} ${x-3},${y}`} fill="#4e342e" opacity="0.6" />
      )}
    </svg>
  ),
  'Paisley': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#1a237e" />
      <path d="M10 8 Q14 4 16 8 Q18 12 14 14 Q10 12 10 8Z" fill="#c62828" opacity="0.7" />
      <path d="M22 20 Q26 16 28 20 Q30 24 26 26 Q22 24 22 20Z" fill="#c62828" opacity="0.7" />
      <circle cx="12" cy="9" r="1" fill="#ffd54f" />
      <circle cx="24" cy="21" r="1" fill="#ffd54f" />
    </svg>
  ),
  'Houndstooth': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fafafa" />
      {[0,16].map(y => [0,16].map(x =>
        <polygon key={`${x}${y}`} points={`${x},${y} ${x+8},${y} ${x+8},${y+8} ${x+16},${y+8} ${x+16},${y+16} ${x+8},${y+16} ${x+8},${y+8} ${x},${y+8}`} fill="#212121" />
      ))}
    </svg>
  ),
  'Camouflage': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#6d7c3e" />
      <ellipse cx="8" cy="8" rx="7" ry="5" fill="#3e4a24" />
      <ellipse cx="24" cy="14" rx="6" ry="4" fill="#8d6e63" />
      <ellipse cx="12" cy="24" rx="8" ry="5" fill="#3e4a24" />
      <ellipse cx="28" cy="28" rx="5" ry="3" fill="#5d4037" />
    </svg>
  ),
  'Abstract': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#f3e5f5" />
      <circle cx="8" cy="12" r="6" fill="#7b1fa2" opacity="0.4" />
      <circle cx="22" cy="10" r="8" fill="#e91e63" opacity="0.3" />
      <circle cx="16" cy="24" r="5" fill="#ff9800" opacity="0.4" />
    </svg>
  ),
  'Tie-dye': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#e1f5fe" />
      <circle cx="16" cy="16" r="14" fill="none" stroke="#7b1fa2" strokeWidth="2" opacity="0.5" />
      <circle cx="16" cy="16" r="10" fill="none" stroke="#e91e63" strokeWidth="2" opacity="0.5" />
      <circle cx="16" cy="16" r="6" fill="none" stroke="#ff9800" strokeWidth="2" opacity="0.5" />
      <circle cx="16" cy="16" r="2" fill="#4caf50" opacity="0.6" />
    </svg>
  ),
  'Lace': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fafafa" />
      {[0,8,16,24].map(y => [0,8,16,24].map(x =>
        <circle key={`${x}${y}`} cx={x+4} cy={y+4} r="3" fill="none" stroke="#bdbdbd" strokeWidth="0.5" />
      ))}
      {[4,12,20,28].map(y => [4,12,20,28].map(x =>
        <circle key={`d${x}${y}`} cx={x} cy={y} r="1" fill="#e0e0e0" />
      ))}
    </svg>
  ),
  'Embroidered': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#fff8e1" />
      <path d="M8 8 L12 4 L16 8 L12 12Z" fill="none" stroke="#c62828" strokeWidth="0.8" />
      <path d="M20 20 L24 16 L28 20 L24 24Z" fill="none" stroke="#1565c0" strokeWidth="0.8" />
      <path d="M4 22 L8 18 L12 22 L8 26Z" fill="none" stroke="#2e7d32" strokeWidth="0.8" />
      <circle cx="24" cy="8" r="2" fill="none" stroke="#f57f17" strokeWidth="0.8" />
    </svg>
  ),
  'Gingham': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#ffffff" />
      {[0,8,16,24].map(y => <rect key={`h${y}`} x="0" y={y} width="32" height="4" fill="#e53935" opacity="0.25" />)}
      {[0,8,16,24].map(x => <rect key={`v${x}`} x={x} y="0" width="4" height="32" fill="#e53935" opacity="0.25" />)}
    </svg>
  ),
  'Chevron': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#eceff1" />
      {[0,8,16,24].map(y =>
        <path key={y} d={`M0 ${y+8} L16 ${y} L32 ${y+8}`} fill="none" stroke="#455a64" strokeWidth="1.5" />
      )}
    </svg>
  ),
  'Argyle': (
    <svg viewBox="0 0 32 32" className="w-full h-full">
      <rect width="32" height="32" fill="#1565c0" />
      <polygon points="16,0 32,16 16,32 0,16" fill="#0d47a1" opacity="0.5" />
      <line x1="0" y1="0" x2="32" y2="32" stroke="#fdd835" strokeWidth="0.5" opacity="0.6" />
      <line x1="32" y1="0" x2="0" y2="32" stroke="#fdd835" strokeWidth="0.5" opacity="0.6" />
    </svg>
  ),
};

export default function PatternIcon({ pattern, className = "w-8 h-8" }) {
  const svg = PATTERN_SVGS[pattern];
  if (!svg) return null;
  return (
    <div className={`${className} rounded border border-luxury-sand/20 overflow-hidden flex-shrink-0`}>
      {svg}
    </div>
  );
}
