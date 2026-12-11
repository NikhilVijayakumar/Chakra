import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { ChakraGate, PrefsProvider } from '@nikhilvijayakumar/chakra-ui'
import { brand } from './brand'
import { strings } from './strings'
import { Themed } from './Themed'
import { Workspace } from './Workspace'

document.title = brand.name

createRoot(document.getElementById('root') as HTMLElement).render(
  <StrictMode>
    <PrefsProvider>
      <Themed>
        <ChakraGate strings={strings}>{({ user, logout }) => <Workspace user={user} onLogout={logout} />}</ChakraGate>
      </Themed>
    </PrefsProvider>
  </StrictMode>
)
