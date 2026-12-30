/** @type {import('tailwindcss').Config} */

// Every colour is a token defined in src/index.css, as RGB channels so that
// opacity modifiers (border-blue/40) work. Components never use Tailwind's
// stock palette or `dark:` - switching theme swaps the token values instead.
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`

export default {
  content: ['./index.html', './src/**/*.{js,jsx,ts,tsx}'],
  darkMode: 'class',
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      black: '#000',
      white: '#fff',
      bg: token('bg'),
      surface: token('surface'),
      raised: token('raised'),
      line: token('line'),
      control: token('control'),
      ink: token('ink'),
      muted: token('muted'),
      blue: { DEFAULT: token('blue'), ink: token('blue-ink') },
      green: { DEFAULT: token('green'), ink: token('green-ink'), side: token('green-side') },
      danger: token('danger'),
    },
    borderRadius: {
      none: '0',
      sm: '2px',
      DEFAULT: '3px',
      md: '4px',
      lg: '6px',
      full: '9999px',
    },
    fontSize: {
      label: ['0.8125rem', { lineHeight: '1.125rem' }],
      sm: ['0.875rem', { lineHeight: '1.25rem' }],
      base: ['0.9375rem', { lineHeight: '1.5rem' }],
      input: ['1rem', { lineHeight: '1.5rem' }],
      title: ['1.25rem', { lineHeight: '1.625rem', letterSpacing: '-0.01em' }],
      figure: ['1.75rem', { lineHeight: '1', letterSpacing: '-0.03em' }],
      page: ['clamp(2.25rem, 4vw, 3.25rem)', { lineHeight: '1.05', letterSpacing: '-0.035em' }],
    },
    extend: {
      fontFamily: {
        sans: ['"Hanken Grotesk Variable"', '"Helvetica Neue"', 'Helvetica', 'Arial', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
