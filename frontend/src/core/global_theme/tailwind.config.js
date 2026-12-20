/**
 * Tailwind configuration.
 *
 * Colors are intentionally NOT declared here: the palette lives once in
 * `src/core/global_theme/index.css` as `:root` custom properties, and
 * components consume those variables directly. PostCSS loads this file
 * through `postcss.config.js`.
 *
 * @type {import('tailwindcss').Config}
 */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        // Body copy.
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        // Headings / brand.
        display: ['"Plus Jakarta Sans"', 'Inter', 'sans-serif'],
        // IDs, codes, tokens.
        mono: ['"Roboto Mono"', 'ui-monospace', 'monospace'],
      },
      boxShadow: {
        panel: '0 10px 30px rgb(15 23 42 / 8%)',
      },
    },
  },
  plugins: [],
}
