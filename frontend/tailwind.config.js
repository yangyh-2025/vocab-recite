/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: ['class', '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        'apple-blue': 'var(--apple-blue)',
        'apple-bg': 'var(--apple-bg)',
        'apple-text': 'var(--apple-text)',
        'apple-text-secondary': 'var(--apple-text-secondary)',
        'apple-border': 'var(--apple-border)',
      },
      borderRadius: { 'apple-sm': '10px', 'apple': '14px', 'apple-lg': '18px' },
      boxShadow: { 'apple-card': '0 1px 3px rgba(0,0,0,0.04), 0 1px 2px rgba(0,0,0,0.02)' },
    },
  },
  plugins: [],
  corePlugins: {
    preflight: false,
  },
}
