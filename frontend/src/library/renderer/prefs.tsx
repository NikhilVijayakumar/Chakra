import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import type { Prefs } from '../shared/contract'
import { defaultStrings, setActiveLanguage, stringsFor } from './strings'
import type { Strings } from './strings'

const DEFAULT: Prefs = { theme: 'light', language: 'en' }

interface PrefsValue extends Prefs {
  setTheme: (t: Prefs['theme']) => void
  setLanguage: (code: string) => void
  /** Read the CLI's preferences again (after sign-in the first read may have happened before the CLI was set up). */
  reload: () => void
}

const Ctx = createContext<PrefsValue | null>(null)

/** The current language, or English outside a PrefsProvider (tests, embedding). */
export const useLanguageCode = (): string => useContext(Ctx)?.language ?? 'en'

/** The Chakra window's texts in the user's language; `override` replaces single texts. */
export const useStrings = (override?: Partial<Strings>): Strings => {
  const language = useLanguageCode()
  return useMemo(() => ({ ...defaultStrings, ...stringsFor(language), ...override }), [language, override])
}

/** Theme and language from the CLI, live. Wrap the Chakra window in it; changes made here reach every open app. */
export const PrefsProvider = ({ children }: { children: ReactNode }) => {
  const [prefs, setPrefs] = useState<Prefs>(DEFAULT)
  useEffect(() => setActiveLanguage(prefs.language), [prefs.language])
  const reload = useCallback(() => {
    void window.chakra?.prefs.get().then((r) => { if (r.ok) setPrefs(r.data) })
  }, [])
  useEffect(() => {
    reload()
    return window.chakra?.prefs.onChange(setPrefs)
  }, [reload])
  const change = useCallback((patch: Partial<Prefs>) => {
    setPrefs((p) => ({ ...p, ...patch })) // optimistic; the CLI's answer (or a failure) corrects it
    void window.chakra?.prefs.set(patch).then((r) => { if (r.ok) setPrefs(r.data); else reload() })
  }, [reload])
  const value = useMemo<PrefsValue>(() => ({ ...prefs, setTheme: (theme) => change({ theme }), setLanguage: (language) => change({ language }), reload }), [prefs, change, reload])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const usePrefs = (): PrefsValue => {
  const v = useContext(Ctx)
  if (!v) throw new Error('usePrefs must be used inside PrefsProvider')
  return v
}
