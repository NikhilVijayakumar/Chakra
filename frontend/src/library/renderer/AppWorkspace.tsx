import { Box } from '@mui/material'
import { useEffect } from 'react'
import type { User } from '../shared/contract'
import { AppLauncher } from './AppLauncher'
import { PrefsControls } from './PrefsControls'
import { SettingsButton } from './SettingsDialog'
import { TabBar } from './TabBar'
import { useTabs } from './hooks'
import { usePrefs, useStrings } from './prefs'
import type { Strings } from './strings'

/**
 * The signed-in Chakra window: a tab strip over the launcher. App tabs are native views that main stacks below the
 * strip, so the launcher only needs to render while its own tab is active. Signing out closes every app first.
 */
export const AppWorkspace = ({ user, strings: stringsProp, onLogout }: { user: User; strings?: Strings; onLogout?: () => void }) => {
  const strings = useStrings(stringsProp)
  const t = useTabs()
  const { reload } = usePrefs()
  useEffect(reload, [reload]) // signed in: the CLI is set up now, read the user's preferences
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <TabBar tabs={t.tabs} active={t.active} onActivate={t.activate} onClose={t.close} trailing={<><PrefsControls strings={strings} /><SettingsButton strings={strings} onOpen={() => t.activate(null)} /></>} strings={strings} />
      <Box sx={{ flex: 1, overflow: 'auto', display: t.active === null ? 'block' : 'none' }}>
        <AppLauncher user={user} strings={strings} onLogout={onLogout && (() => { void t.closeAll().finally(onLogout) })} />
      </Box>
    </Box>
  )
}
