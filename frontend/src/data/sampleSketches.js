// Curated starter sketches served from /public/sketches.
// `type` pre-fills ProductOptions.garmentType when the sample is picked,
// so the auto-detect Lambda is skipped for demo runs.

export const SAMPLE_SKETCHES = [
  { file: 'blazer1.png',         name: 'Blazer',         type: 'blazer',         hint: 'structured silhouette' },
  { file: 'blazer2.png',         name: 'Blazer',         type: 'blazer',         hint: 'double-breasted' },
  { file: 'dress1.png',          name: 'Dress',          type: 'dress',          hint: 'A-line cut' },
  { file: 'dress2_handraw.png',  name: 'Dress',          type: 'dress',          hint: 'hand-drawn' },
  { file: 'dress3.png',          name: 'Dress',          type: 'dress',          hint: 'fitted midi' },
  { file: 'dress4.png',          name: 'Dress',          type: 'maxi dress',     hint: 'flowing maxi' },
  { file: 'leatherjacket1.png',  name: 'Leather Jacket', type: 'leather jacket', hint: 'biker cut' },
  { file: 'leather_jacket2.png', name: 'Leather Jacket', type: 'leather jacket', hint: 'oversized' },
  { file: 'trench1.png',         name: 'Trench',         type: 'trench coat',    hint: 'belted classic' },
  { file: 'quarter_zip.png',     name: 'Quarter Zip',    type: 'sweater',        hint: 'knit zip-neck' },
  { file: 'polo.png',            name: 'Polo',           type: 'polo',           hint: 'short sleeve' },
  { file: 'shirt1.png',          name: 'Shirt',          type: 'shirt',          hint: 'button-down' },
  { file: 'shirt2.png',          name: 'Shirt',          type: 'shirt',          hint: 'oversized' },
  { file: 'shirt3.png',          name: 'Shirt',          type: 'shirt',          hint: 'minimalist' },
  { file: 'jeans1.png',          name: 'Jeans',          type: 'jeans',          hint: 'straight leg' },
  { file: 'jeans_handraw.png',   name: 'Jeans',          type: 'jeans',          hint: 'hand-drawn' },
  { file: 'pants1.png',          name: 'Trousers',       type: 'trousers',       hint: 'wide leg' },
  { file: 'handbag.png',         name: 'Handbag',        type: 'handbag',        hint: 'structured tote' },
  { file: 'handbag2.png',        name: 'Handbag',        type: 'handbag',        hint: 'crossbody' },
];

/** Fetch a sample sketch as a File so it plugs into the upload flow. */
export async function loadSampleAsFile(sample) {
  const response = await fetch(`/sketches/${sample.file}`);
  if (!response.ok) {
    throw new Error(`Failed to load sketch: ${sample.file}`);
  }
  const blob = await response.blob();
  // Preserve the original extension so downstream MIME detection works.
  return new File([blob], sample.file, { type: blob.type });
}
