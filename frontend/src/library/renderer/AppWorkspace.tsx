import { Box } from '@mui/material'
import { useEffect, useState } from 'react'
import type { User } from '../shared/contract'
import { AppLauncher } from './AppLauncher'
import { KnowledgeButton } from './KnowledgeButton'
import { NotificationsButton } from './NotificationsButton'
import { PrefsControls } from './PrefsControls'
import { SettingsButton } from './SettingsDialog'
import { TabBar } from './TabBar'
import { SyncButton, UserMenu } from './UserMenu'
import { useLaunchableApps, useSync, useTabs } from './hooks'
import { usePrefs, useStrings } from './prefs'
import type { Strings } from './strings'

/**
 * The signed-in Chakra window: a tab strip over the launcher. App tabs are native views that main stacks below the
 * strip, so the launcher only needs to render while its own tab is active. Signing out closes every app first.
 */
export const AppWorkspace = ({ user, strings: stringsProp, onLogout, standalone }: { user: User; strings?: Strings; onLogout?: () => void; /** One app, opened at once, with no app list. */ standalone?: boolean }) => {
  const strings = useStrings(stringsProp)
  const t = useTabs()
  const { reload } = usePrefs()
  const sync = useSync()
  const [synced, setSynced] = useState(0) // bumps after each sync so the launcher reloads its app list
  const logout = onLogout && (() => { void t.closeAll().finally(onLogout) })
  useEffect(reload, [reload]) // signed in: the CLI is set up now, read the user's preferences
  const { apps, open } = useLaunchableApps(user)
  const only = standalone ? apps[0]?.id : undefined
  useEffect(() => { if (only) void open(only) }, [only]) // eslint-disable-line react-hooks/exhaustive-deps -- once, when the app is known
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <TabBar tabs={t.tabs} active={t.active} onActivate={t.activate} onClose={t.close} onHome={t.home} standalone={standalone} trailing={<><KnowledgeButton strings={strings} onOpen={() => t.activate(null)} /><NotificationsButton strings={strings} onOpen={() => t.activate(null)} /><SyncButton busy={sync.busy} onSync={() => { void sync.run().then(() => setSynced((n) => n + 1)) }} strings={strings} /><PrefsControls strings={strings} /><SettingsButton strings={strings} onOpen={() => t.activate(null)} /><UserMenu user={user} onLogout={logout} strings={strings} /></>} strings={strings} />
      <Box sx={{ flex: 1, overflow: 'auto', display: t.active === null ? 'block' : 'none' }}>
        <AppLauncher user={user} strings={strings} reloadSignal={synced} standalone={standalone} />
      </Box>
    </Box>
  )
}
