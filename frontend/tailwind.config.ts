import type { Config } from 'tailwindcss'

/**
 * Design tokens for the platform.
 *
 * The brief asks for "dark navy and subtle blue accents, white or light-grey
 * workspace". Rather than scatter hex codes through components, every colour
 * the interface uses is named here once.
 *
 * `evidence` is the set that matters scientifically. Experimental structures,
 * predicted models and unavailable features each get their own colour, used
 * consistently everywhere, so that "this is a prediction" is communicated by
 * the interface itself and not only by a label someone might miss.
 */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          50: '#f3f5f9',
          100: '#e3e8f0',
          200: '#c7d0e0',
          300: '#9aabc6',
          400: '#6980a6',
          500: '#4a6189',
          600: '#394c6e',
          700: '#2d3c58',
          800: '#1f2a3f',
          900: '#131c2b',
          950: '#0b121d',
        },
        accent: {
          400: '#4f9cf9',
          500: '#2b7fe8',
          600: '#1a63c4',
        },
        evidence: {
          // An experimentally determined structure.
          experimental: '#1a7f5a',
          // A computational prediction. Deliberately a different hue, never a
          // lighter shade of the experimental colour.
          predicted: '#a4681f',
          // Tinted backgrounds for badges. Text sits in the full-strength
          // colour above, which meets contrast on these.
          experimentalSoft: '#e6f4ee',
          predictedSoft: '#fbf0e2',
          // A feature this deployment genuinely cannot perform.
          unavailable: '#7c7f8a',
        },
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'Segoe UI', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
    },
  },
  plugins: [],
} satisfies Config
