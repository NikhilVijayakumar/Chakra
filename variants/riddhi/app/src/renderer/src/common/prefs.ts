import { useEffect, useState } from 'react'

export interface Prefs {
  theme: 'light' | 'dark'
  language: string
}

const DEFAULT: Prefs = { theme: 'light', language: 'en' }

/**
 * Theme and language are Chakra's, not this app's: read from the CLI through Chakra and followed live when the user
 * changes them in the Chakra window. This app has no theme or language switch of its own.
 */
export const usePrefs = (): Prefs => {
  const [prefs, setPrefs] = useState<Prefs>(DEFAULT)
  useEffect(() => {
    const api = window.chakra?.prefs
    if (!api) return
    let live = true
    void api.get().then((r) => {
      if (live && r.ok) setPrefs(r.data)
    })
    const off = api.onChange(setPrefs)
    return () => {
      live = false
      off()
    }
  }, [])
  return prefs
}
