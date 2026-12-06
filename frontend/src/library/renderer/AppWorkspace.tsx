import { Box } from '@mui/material'
import { useEffect, useState } from 'react'
import type { User } from '../shared/contract'
import { AppLauncher } from './AppLauncher'
import { PrefsControls } from './PrefsControls'
import { SettingsButton } from './SettingsDialog'
import { TabBar } from './TabBar'
import { SyncButton, UserMenu } from './UserMenu'
import { useSync, useTabs } from './hooks'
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
  const sync = useSync()
  const [synced, setSynced] = useState(0) // bumps after each sync so the launcher reloads its app list
  const logout = onLogout && (() => { void t.closeAll().finally(onLogout) })
  useEffect(reload, [reload]) // signed in: the CLI is set up now, read the user's preferences
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <TabBar tabs={t.tabs} active={t.active} onActivate={t.activate} onClose={t.close} onHome={t.home} trailing={<><SyncButton busy={sync.busy} onSync={() => { void sync.run().then(() => setSynced((n) => n + 1)) }} strings={strings} /><PrefsControls strings={strings} /><SettingsButton strings={strings} onOpen={() => t.activate(null)} /><UserMenu user={user} onLogout={logout} strings={strings} /></>} strings={strings} />
      <Box sx={{ flex: 1, overflow: 'auto', display: t.active === null ? 'block' : 'none' }}>
        <AppLauncher user={user} strings={strings} reloadSignal={synced} />
      </Box>
    </Box>
  )
}
