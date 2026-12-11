import { useLanguage } from '@nikhilvijayakumar/prati'
import { useEffect } from 'react'

/** Inside LanguageProvider: applies Chakra's language, or English when this app has no texts for it. */
export const LanguageSync = ({ language }: { language: string }) => {
  const { setCurrentLanguage, availableLanguages } = useLanguage()
  useEffect(() => {
    setCurrentLanguage(availableLanguages.some((l) => l.code === language) ? language : 'en')
  }, [language, availableLanguages, setCurrentLanguage])
  return null
}
