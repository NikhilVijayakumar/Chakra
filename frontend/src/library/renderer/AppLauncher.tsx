import { Card, EmptyState, ErrorState, LoadingState, SectionHeader } from '@nikhilvijayakumar/prati'
import { Box, Button, Stack } from '@mui/material'
import type { User } from '../shared/contract'
import { ChakraProviders } from './ChakraProviders'
import { useLaunchableApps } from './hooks'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** After sign-in: the installed apps this user may open. Build your own with `useLaunchableApps`. */
export const AppLauncher = ({ user, strings: stringsProp, onLogout }: { user: User; strings?: Strings; onLogout?: () => void }) => {
  const strings = useStrings(stringsProp)
  const l = useLaunchableApps(user)
  return (
    <ChakraProviders>
      <Box sx={{ p: 4, maxWidth: 960, mx: 'auto' }} data-testid="launcher">
        <SectionHeader overline={user.name} title={strings.launcherTitle} titleComponent="h1" align="start" />
        {l.loading && <LoadingState />}
        {l.error && <ErrorState message={l.error} />}
        {!l.loading && !l.error && l.apps.length === 0 && <><EmptyState /><p>{strings.launcherEmpty}</p></>}
        <Stack spacing={2} sx={{ mt: 2 }}>
          {l.apps.map((a) => (
            <Card key={a.id} title={a.name} supportingText={a.version ? `v${a.version}` : undefined}
              action={<Button variant="contained" onClick={() => void l.open(a.id)}>{strings.open}</Button>} />
          ))}
        </Stack>
        {onLogout && <Button sx={{ mt: 3 }} onClick={onLogout}>{strings.signOut}</Button>}
      </Box>
    </ChakraProviders>
  )
}
