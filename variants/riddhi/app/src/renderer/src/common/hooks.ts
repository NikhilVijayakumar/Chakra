import { useLanguage } from '@nikhilvijayakumar/prati'
import { useCallback } from 'react'

/** Translate a key with `{name}` placeholders; an unknown key shows as itself. */
export const useT = () => {
  const { literal } = useLanguage()
  return useCallback(
    (key: string, vars: Record<string, string | number> = {}): string =>
      Object.entries(vars).reduce((s, [k, v]) => s.replace(`{${k}}`, String(v)), literal[key] ?? key),
    [literal]
  )
}
