import { Box, Typography } from '@mui/material'
import { AppLauncher, PrefsControls, SettingsButton, SyncButton, TabBar, UserMenu, useSync, useTabs, usePrefs } from '@nikhilvijayakumar/chakra-ui'
import type { User } from '@nikhilvijayakumar/chakra-ui'
import { useEffect, useState } from 'react'
import { strings, tagline } from './strings'

/**
 * The signed-in window: a tab strip over the launcher. App tabs are views Chakra's host stacks below the strip.
 * What the strip and the launcher include is decided here, not in Chakra.
 */
export const Workspace = ({ user, onLogout }: { user: User; onLogout: () => void }) => {
  const t = useTabs()
  const sync = useSync()
  const { reload } = usePrefs()
  const [synced, setSynced] = useState(0) // bumps after each sync so the launcher reloads its app list
  useEffect(reload, [reload])
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100vh' }}>
      <TabBar tabs={t.tabs} active={t.active} onActivate={t.activate} onClose={t.close} onHome={t.home} strings={strings}
        trailing={
          <>
            <SyncButton busy={sync.busy} onSync={() => { void sync.run().then(() => setSynced((n) => n + 1)) }} strings={strings} />
            <PrefsControls strings={strings} />
            <SettingsButton strings={strings} onOpen={() => t.activate(null)} />
            <UserMenu user={user} onLogout={() => { void t.closeAll().finally(onLogout) }} strings={strings} />
          </>
        } />
      <Box sx={{ flex: 1, overflow: 'auto', display: t.active === null ? 'block' : 'none' }}>
        <Typography variant="body2" color="text.secondary" sx={{ pt: 2, textAlign: 'center' }}>{tagline}</Typography>
        <AppLauncher user={user} strings={strings} reloadSignal={synced} />
      </Box>
    </Box>
  )
}
