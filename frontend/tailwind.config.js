/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  content: ['./src/**/*.{html,ts}'],
  theme: {
    extend: {
      colors: {
        jh: {
          blue: 'var(--jh-blue)',
          'blue-dark': 'var(--jh-blue-dark)',
          'blue-soft': 'var(--jh-blue-soft)',
          ink: 'var(--jh-ink)',
          gray: 'var(--jh-gray)',
          muted: 'var(--jh-muted)',
          line: 'var(--jh-line)',
          bg: 'var(--jh-bg)',
          card: 'var(--jh-card)',
          green: 'var(--jh-green)',
          'green-soft': 'var(--jh-green-soft)',
          red: 'var(--jh-red)',
          'red-soft': 'var(--jh-red-soft)',
          amber: 'var(--jh-amber)',
          'amber-soft': 'var(--jh-amber-soft)',
        },
      },
      borderRadius: { 'jh': 'var(--jh-radius)' },
      boxShadow: {
        'jh': 'var(--jh-shadow)',
        'jh-lg': 'var(--jh-shadow-lg)',
      },
      fontFamily: { sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'] },
    },
  },
  plugins: [],
}
