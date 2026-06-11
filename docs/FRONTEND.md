# Sketch-to-3D — React Frontend

Non-blocking multi-job design studio for the Sketch-to-3D AI pipeline.

## Features

- **Multi-job queue** — generate multiple designs in parallel, collapsible queue panel with priority sorting
- **Drag & drop upload** — sketch upload with live preview
- **Pattern & moodboard system** — 25 patterns, 8 curated moodboard presets
- **Variant selection** — full-viewport drawer with 5 variant images
- **Tabbed result modal** — Design / 3D Model tabs
- **3D model viewer** — GLB viewer + full-screen Three.js editor
- **Browser back gesture** — modals/drawers integrate with browser history (trackpad swipe-back closes overlays)
- **Lazy loading** — IntersectionObserver thumbnails, paginated gallery
- **Real-time progress** — calibrated progress bars from SageMaker logs
- **Responsive** — desktop split layout, mobile bottom sheet
- **Sketch analysis** — Bedrock Claude Haiku 4.5 auto-detects garment type

## Tech Stack

- **React 18** with hooks
- **Vite** — build tool
- **Tailwind CSS** — utility-first styling
- **Framer Motion** — animations
- **AWS Amplify** — Auth (Cognito), Storage (S3), GraphQL (AppSync)
- **Three.js / React Three Fiber** — 3D editor

## Quick Start

```bash
npm install

# Generate .env from backend config
python3 ../backend/scripts/generate_frontend_env.py

# Development
npm run dev

# Production build + deploy
npm run build
bash deploy-frontend.sh
```

## Project Structure

```
src/
├── components/
│   ├── SketchUpload.jsx           # Drag & drop sketch upload
│   ├── ProductOptions.jsx         # Garment type, color, material, pattern
│   ├── AdvancedSettings.jsx       # Seed, sketch strength
│   ├── PatternSelect.jsx          # Pattern dropdown (25 options)
│   ├── MoodboardGallery.jsx       # Curated moodboard presets
│   ├── Gallery.jsx                # My Creations — lazy thumbnails
│   ├── SplitLayout.jsx            # Studio + collapsible queue (80px/320px)
│   ├── OnboardingHints.jsx        # Contextual guidance
│   ├── ModelViewer.jsx            # GLB model viewer
│   ├── PhoneCaptureModal.jsx      # QR code for phone capture
│   ├── PhoneCapture.jsx           # Phone camera page
│   ├── AuthTheme.jsx              # Glassmorphism auth page
│   ├── ErrorBoundary.jsx          # React error boundary
│   ├── queue/
│   │   ├── QueuePanel.jsx         # Priority-sorted job list
│   │   ├── JobCard.jsx            # Status, thumbnail, progress, timestamp
│   │   ├── ProgressBar.jsx        # Cubic ease-out progress animation
│   │   ├── VariantDrawer.jsx      # Full-viewport variant selection
│   │   ├── ResultModal.jsx        # Tabbed: Design / 3D Model
│   │   └── BottomSheet.jsx        # Mobile queue sheet
│   └── editor/
│       ├── ThreeEditor.jsx        # Full-screen 3D scene editor
│       ├── EditorCanvas.jsx       # Editor canvas wrapper
│       ├── EditorSidePanel.jsx    # Editor controls
│       ├── EditorToolbar.jsx      # Editor toolbar
│       ├── GlbModel.jsx           # GLB model loader
│       └── useGlbExport.js        # GLB export hook
├── hooks/
│   └── useJobQueue.js             # Multi-job state machine + AppSync subscriptions
├── services/
│   ├── graphql.js                 # AppSync GraphQL operations
│   └── storage.js                 # S3 upload/download via Amplify
├── data/
│   ├── moodboardData.js           # 8 moodboard presets (×5 variants)
│   └── patternData.js             # 25 pattern definitions
├── amplify-config.js              # Amplify/Cognito/AppSync config
├── App.jsx                        # Main app — tabs, queue, overlays
├── main.jsx                       # React entry point
└── index.css                      # Global styles + Tailwind
```

## Architecture

No REST API — the frontend communicates entirely through AWS Amplify (S3 + AppSync + Cognito).

### Job Flow

1. User uploads sketch via **Amplify Storage** (S3)
2. Bedrock Claude Haiku 4.5 auto-detects garment type
3. User clicks Generate → S3 metadata triggers Lambda → SageMaker async endpoint
4. FLUX.2 generates 5 variants in parallel across 4 GPUs (~17s)
5. AppSync subscription pushes variant URLs → user selects in drawer
6. Display image sent directly to TRELLIS.2 → GLB (~90s)
7. Results appear in tabbed modal (Design / 3D)

### Real-time Updates

AppSync GraphQL subscriptions over WebSocket. No polling. DynamoDB Streams trigger Lambda mutations that push to connected clients.

## Deployment

```bash
# Amplify Hosting
rm -rf dist
npm run build
bash deploy-frontend.sh
```

## Browser Support

- Chrome/Edge 90+, Firefox 88+, Safari 14+
- Mobile: iOS Safari, Chrome Android
