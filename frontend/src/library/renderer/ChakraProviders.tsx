import { LanguageContext, LanguageProvider, useLanguage } from '@nikhilvijayakumar/prati'
import { LANGUAGES } from '../shared/contract'
import { useLanguageCode } from './prefs'
import { pratiFor } from './strings'
import { useContext, useEffect, useMemo } from 'react'
import type { ReactNode } from 'react'


/** Inside the provider: follows the user's language preference without remounting anything. */
const Follow = ({ language }: { language: string }) => {
  const { setCurrentLanguage } = useLanguage()
  useEffect(() => setCurrentLanguage(language), [language, setCurrentLanguage])
  return null
}

/**
 * Prati components read the language from context. Pass through when the app already provides one (for example
 * `PratiProviders`); otherwise supply an English default. The app's MUI theme is never replaced.
 */
export const ChakraProviders = ({ children }: { children: ReactNode }) => {
  const language = useLanguageCode()
  const translations = useMemo(() => Object.fromEntries(LANGUAGES.map((l) => [l.code, pratiFor(l.code)])), [])
  return useContext(LanguageContext) ? <>{children}</> : <LanguageProvider translations={translations} availableLanguages={[...LANGUAGES]} defaultLanguage={language}><Follow language={language} />{children}</LanguageProvider>
}
