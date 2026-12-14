import { CssBaseline, ThemeProvider, createTheme } from '@mui/material'
import React from 'react'
import ReactDOM from 'react-dom/client'
import { AppWorkspace, ChakraGate, PrefsProvider, usePrefs } from '../../library'

/** The Chakra shell: splash, CLI and sync checks, sign-in, then the apps this user may open. */
/** The MUI theme follows the user's theme preference from the CLI. */
const Themed = ({ children }: { children: React.ReactNode }) => {
  const { theme } = usePrefs()
  const mui = React.useMemo(() => createTheme({ palette: { mode: theme } }), [theme])
  return <ThemeProvider theme={mui}><CssBaseline />{children}</ThemeProvider>
}

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <PrefsProvider>
      <Themed>
        <ChakraGate>{({ user, logout }) => <AppWorkspace user={user} onLogout={logout} standalone={new URLSearchParams(location.search).has('standalone')} />}</ChakraGate>
      </Themed>
    </PrefsProvider>
  </React.StrictMode>
)
