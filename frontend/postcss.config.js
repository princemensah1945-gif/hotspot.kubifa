// PostCSS pipeline for Vite. The Tailwind config lives next to the global
// theme (src/core/global_theme) so all design tokens stay in one place.
export default {
  plugins: {
    tailwindcss: { config: './src/core/global_theme/tailwind.config.js' },
    autoprefixer: {},
  },
}
