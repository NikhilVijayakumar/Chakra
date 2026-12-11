import { CssBaseline } from '@mui/material'
import { LanguageProvider, ThemeProvider, createPratiTheme } from '@nikhilvijayakumar/prati'
import { LanguageSync } from './common/LanguageSync'
import { usePrefs } from './common/prefs'
import { languages, translations } from './common/strings'
import { Selector } from './Selector'

const { lightTheme, darkTheme } = createPratiTheme({ palette: { primary: { main: '#7C3AED' } } }, { palette: { primary: { main: '#A78BFA' } } })

// ThemeProvider outermost, LanguageProvider inside it (Prati rule). One page: the app selector; opening an app replaces this page in the same tab.
export const Root = () => {
  const { theme, language } = usePrefs()
  return (
    <ThemeProvider lightTheme={lightTheme} darkTheme={darkTheme} forceTheme={theme}>
      <LanguageProvider translations={translations as never} availableLanguages={languages} defaultLanguage="en">
        <LanguageSync language={language} />
        <CssBaseline />
        <Selector />
      </LanguageProvider>
    </ThemeProvider>
  )
}
