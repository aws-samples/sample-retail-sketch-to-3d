/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      // Vertical breakpoint: compacts headers/padding on laptop screens
      // (13"/15" typically expose 700-900px of viewport height after chrome).
      screens: {
        short: { raw: '(max-height: 900px)' },
      },
      colors: {
        // Luxury palette — warm fashion signature (our brand base)
        luxury: {
          cream: '#FAF7F2',       // page ground (warmer than ElevenLabs eggshell)
          parchment: '#F5F0E8',   // secondary surface
          beige: '#E8E3DA',       // surface / hover
          sand: '#D4C9B8',        // muted decoration
          gold: '#B8986F',        // accent — logo / decorative lines only
          bronze: '#8B7355',      // accent — hover / emphasis only
          charcoal: '#2C2C2C',    // primary text (warm black)
          ink: '#1A1A1A',         // CTA fill + headings
        },
        // ElevenLabs-inspired tokens — used for editorial precision
        // (borders, secondary text, mono labels) without breaking luxury palette
        editorial: {
          chalk: '#E5E2DB',       // universal border (warmer than #e5e5e5)
          gravel: '#777169',      // warm stone gray — secondary text
          slate: '#A59F97',       // tertiary text / icon strokes
          fog: '#B1B0B0',         // disabled / desaturated logos
        },
      },
      fontFamily: {
        // Display: classical serif at light weight (ElevenLabs "whisper" philosophy)
        serif: ['Cormorant Garamond', 'Georgia', 'serif'],
        // Body: humanist sans
        sans: ['DM Sans', 'system-ui', 'sans-serif'],
        // Technical metadata: monospace for job IDs, seeds, GPU indices
        mono: ['JetBrains Mono', 'Menlo', 'Monaco', 'Consolas', 'monospace'],
      },
      fontSize: {
        // ElevenLabs-inspired scale — tighter tracking on display, open on body
        'caption': ['10px', { lineHeight: '1.2', letterSpacing: '0.02em' }],
        'body-sm': ['13px', { lineHeight: '1.47', letterSpacing: '-0.005em' }],
        'body': ['14px', { lineHeight: '1.43', letterSpacing: '-0.005em' }],
        'body-lg': ['16px', { lineHeight: '1.5', letterSpacing: '-0.005em' }],
        'subheading': ['18px', { lineHeight: '1.44', letterSpacing: '-0.01em' }],
        'heading-sm': ['20px', { lineHeight: '1.4', letterSpacing: '-0.015em' }],
        'heading': ['32px', { lineHeight: '1.17', letterSpacing: '-0.02em' }],
        'heading-lg': ['36px', { lineHeight: '1.13', letterSpacing: '-0.02em' }],
        'display': ['48px', { lineHeight: '1.08', letterSpacing: '-0.02em' }],
        'display-xl': ['56px', { lineHeight: '1.05', letterSpacing: '-0.025em' }],
      },
      letterSpacing: {
        'masthead': '0.3em',
        'stamp': '0.05em',  // WaldenburgFH-style compact label tracking
      },
      boxShadow: {
        // ElevenLabs-inspired hairline elevation — "hover not float"
        'hairline': 'rgba(0, 0, 0, 0.075) 0px 0px 0px 0.5px inset',
        'hairline-strong': 'rgba(0, 0, 0, 0.1) 0px 0px 0px 1px inset',
        'hairline-lifted': 'rgba(0, 0, 0, 0.4) 0px 0px 1px 0px, rgba(0, 0, 0, 0.04) 0px 2px 4px 0px',
        'product': 'rgba(0, 0, 0, 0.4) 0px 0px 1.143px 0px, rgba(0, 0, 0, 0.04) 0px 4px 4px 0px',
      },
      animation: {
        'fade-in': 'fadeIn 0.6s ease-out forwards',
        'slide-up': 'slideUp 0.6s ease-out forwards',
        'slide-in-right': 'slideInRight 0.5s ease-out forwards',
        'reveal': 'reveal 0.8s ease-out forwards',
        'shimmer': 'shimmer 2.5s ease-in-out infinite',
        'progress-pulse': 'progressPulse 2s ease-in-out infinite',
      },
      keyframes: {
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        slideUp: {
          '0%': { transform: 'translateY(24px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' },
        },
        slideInRight: {
          '0%': { transform: 'translateX(24px)', opacity: '0' },
          '100%': { transform: 'translateX(0)', opacity: '1' },
        },
        reveal: {
          '0%': { opacity: '0', filter: 'blur(8px)', transform: 'scale(0.97)' },
          '100%': { opacity: '1', filter: 'blur(0px)', transform: 'scale(1)' },
        },
        shimmer: {
          '0%, 100%': { backgroundPosition: '-200% center' },
          '50%': { backgroundPosition: '200% center' },
        },
        progressPulse: {
          '0%, 100%': { opacity: '0.6' },
          '50%': { opacity: '1' },
        },
      }
    },
  },
  plugins: [],
}
