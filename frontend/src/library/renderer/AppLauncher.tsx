import { EmptyState, ErrorState, LoadingState, MarkdownBody, SectionHeader } from '@nikhilvijayakumar/prati'
import InfoOutlined from '@mui/icons-material/InfoOutlined'
import { Avatar, Box, Button, Card, CardActionArea, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Stack, Tab, Tabs, Typography } from '@mui/material'
import { useEffect, useState } from 'react'
import type { LaunchableApp, User } from '../shared/contract'
import { ChakraProviders } from './ChakraProviders'
import { HelpersPanel } from './HelpersPanel'
import { KnowledgeWorkspace } from './KnowledgeWorkspace'
import { SettingsPanel } from './SettingsPanel'
import { useLaunchableApps } from './hooks'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** After sign-in: an app store of the apps this user may open. A card opens its app; (i) reads about it in depth. Build your own with `useLaunchableApps`. */
export const AppLauncher = ({ user, strings: stringsProp, reloadSignal = 0, standalone }: { user: User; strings?: Strings; /** Change it to reload the app list (after a sync). */ reloadSignal?: number; /** Settings only: there is no app list. */ standalone?: boolean }) => {
  const strings = useStrings(stringsProp)
  const l = useLaunchableApps(user)
  const { reload } = l
  useEffect(() => { if (reloadSignal > 0) void reload() }, [reloadSignal, reload])
  const [reading, setReading] = useState<LaunchableApp | null>(null)
  const [view, setView] = useState<'apps' | 'knowledge' | 'helpers' | 'settings'>(standalone ? 'settings' : 'apps')
  return (
    <ChakraProviders>
      <Box sx={{ p: 4, maxWidth: 1040, mx: 'auto' }} data-testid="launcher">
        <SectionHeader overline={user.name} title={standalone ? strings.settingsTab : strings.launcherTitle} titleComponent="h1" align="start" />
        <Tabs value={view} onChange={(_e, v: 'apps' | 'knowledge' | 'helpers' | 'settings') => setView(v)} sx={{ mb: 1 }}>
          {!standalone && <Tab value="apps" label={strings.appsTab} data-testid="tab-apps" />}
          <Tab value="knowledge" label="Knowledge" data-testid="tab-knowledge" />
          <Tab value="helpers" label={strings.helpersTab} data-testid="tab-helpers" />
          <Tab value="settings" label={strings.settingsTab} data-testid="tab-settings" />
        </Tabs>
        {view === 'knowledge' && <KnowledgeWorkspace />}
        {view === 'helpers' && <HelpersPanel strings={strings} />}
        {view === 'settings' && <SettingsPanel strings={strings} />}
        <Box sx={{ display: view === 'apps' ? 'block' : 'none' }}>
        {l.loading && <LoadingState />}
        {l.error && <ErrorState message={l.error} />}
        {!l.loading && !l.error && l.apps.length === 0 && <><EmptyState /><p>{strings.launcherEmpty}</p></>}
        <Box sx={{ mt: 2, display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(300px, 1fr))' }}>
          {l.apps.map((a) => (
            <Card key={a.id} variant="outlined" sx={{ position: 'relative' }}>
              <CardActionArea onClick={() => void l.open(a.id)} sx={{ height: '100%', alignItems: 'flex-start' }} data-testid={`app-${a.name}`}>
                <CardContent>
                  <Stack direction="row" spacing={2} alignItems="flex-start">
                    <Avatar variant="rounded" src={a.icon ?? undefined} alt="" sx={{ width: 56, height: 56, fontWeight: 700 }}>{a.name.slice(0, 1)}</Avatar>
                    <Box sx={{ minWidth: 0, flex: 1, pr: 4 }}>
                      <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: 'wrap' }} alignItems="center">
                        <Typography variant="h6" component="h2">{a.name}</Typography>
                        {a.version && <Chip size="small" label={`v${a.version}`} />}
                      </Stack>
                      <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{a.description || strings.noDescription}</Typography>
                    </Box>
                  </Stack>
                </CardContent>
              </CardActionArea>
              <IconButton size="small" aria-label={strings.aboutApp.replace('{name}', a.name)} title={strings.readMore}
                onClick={() => setReading(a)} sx={{ position: 'absolute', top: 8, right: 8 }}>
                <InfoOutlined fontSize="small" />
              </IconButton>
            </Card>
          ))}
        </Box>
        </Box>
      </Box>
      <Dialog open={reading !== null} onClose={() => setReading(null)} maxWidth="md" fullWidth scroll="paper">
        <DialogTitle>{reading ? strings.aboutApp.replace('{name}', reading.name) : ''}</DialogTitle>
        <DialogContent dividers>
          {reading?.description && <Typography variant="subtitle1" sx={{ mb: 2 }}>{reading.description}</Typography>}
          <MarkdownBody content={reading?.overview || strings.noOverview} linkMode="text" />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setReading(null)}>{strings.close}</Button>
          {reading && <Button variant="contained" onClick={() => { const id = reading.id; setReading(null); void l.open(id) }}>{strings.open}</Button>}
        </DialogActions>
      </Dialog>
    </ChakraProviders>
  )
}
