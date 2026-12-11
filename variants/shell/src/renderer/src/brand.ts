/** What differs between the applications that use this window. `VITE_VARIANT` is set by the build. */
const BRANDS = {
  dharma: { name: 'Dharma', tagline: 'The internal tools, for people.', light: '#0F766E', dark: '#2DD4BF' },
  karma: { name: 'Karma', tagline: 'The product apps.', light: '#7C3AED', dark: '#A78BFA' }
}

export const brand = BRANDS[import.meta.env.VITE_VARIANT as keyof typeof BRANDS] ?? BRANDS.dharma
