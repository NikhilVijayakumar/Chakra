import { CssBaseline, ThemeProvider, createTheme } from '@mui/material'
import { useMemo } from 'react'
import type { ReactNode } from 'react'
import { usePrefs } from '@nikhilvijayakumar/chakra-ui'
import { brand } from './brand'

/** The application's colours; light or dark follows the user's preference from the CLI. */
export const Themed = ({ children }: { children: ReactNode }) => {
  const { theme } = usePrefs()
  const mui = useMemo(() => createTheme({ palette: { mode: theme, primary: { main: theme === 'dark' ? brand.dark : brand.light } } }), [theme])
  return <ThemeProvider theme={mui}><CssBaseline />{children}</ThemeProvider>
}
