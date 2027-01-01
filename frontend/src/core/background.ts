/**
 * Full-quality tower background bundled as an inline data URI.
 *
 * A separate `/tower_b.jpg` request can be delayed (or fail entirely on a
 * captive network before the customer is authenticated), leaving the page
 * black. Vite inlines assets below `build.assetsInlineLimit` (see
 * vite.config.ts) as a data URI inside the app bundle so the background paints
 * immediately with the first render.
 */
import towerBackground from '@/assets/tower_b.jpg'

export const TOWER_BACKGROUND_URL = towerBackground
