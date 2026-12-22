import { BRAND_NAME } from '@/core/branding'

/**
 * Brand text with the first word in the normal heading colour and the
 * remaining words highlighted in the accent (green) colour.
 *
 * Example: "Kubifa Hotspot" -> dark "Kubifa" + green "Hotspot".
 */
export function BrandName() {
  const words = BRAND_NAME.trim().split(/\s+/).filter(Boolean)
  const first = words[0] ?? BRAND_NAME
  const remaining = words.slice(1).join(' ')

  return (
    <span>
      <span className="text-[var(--main-dark)]">{first}</span>
      {remaining ? (
        <>
          {' '}
          <span className="text-[var(--accent)]">{remaining}</span>
        </>
      ) : null}
    </span>
  )
}
