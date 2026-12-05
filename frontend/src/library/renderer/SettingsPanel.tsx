import { Alert, Box, Button, Card, CardContent, Chip, Stack, Typography } from '@mui/material'
import { useState } from 'react'
import { useRegistry } from './hooks'
import type { Strings } from './strings'

/** What Chakra knows about the apps: the one data folder they share (changeable only while it is empty) and the CLI each app runs (chosen per app). */
export const SettingsPanel = ({ strings }: { strings: Strings }) => {
  const r = useRegistry()
  const [message, setMessage] = useState<string | null>(null)
  const run = async (work: Promise<string | null>): Promise<void> => setMessage(await work)
  const changeData = async (): Promise<void> => { const p = await r.pick('folder'); if (p) await run(r.setData(p)) }
  const chooseCli = async (slug: string): Promise<void> => { const p = await r.pick('file'); if (p) await run(r.setCli(slug, p)) }
  return (
    <Box data-testid="settings">
      {(message || r.error) && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setMessage(null)}>{message ?? r.error}</Alert>}
      <Card variant="outlined" sx={{ mb: 3 }} data-testid="data-location">
        <CardContent>
          <Typography variant="h6" component="h2">{strings.dataFolder}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{strings.dataFolderHelp}</Typography>
          <Typography sx={{ mt: 1.5, overflowWrap: 'anywhere', fontFamily: 'monospace' }}>{r.data?.path || '—'}</Typography>
          <Stack direction="row" spacing={2} alignItems="center" sx={{ mt: 1.5 }}>
            <Button size="small" variant="outlined" disabled={!r.data?.empty} onClick={() => void changeData()}>{strings.dataFolderChange}</Button>
            {r.data && !r.data.empty && <Typography variant="caption" color="text.secondary">{strings.dataFolderLocked}</Typography>}
          </Stack>
        </CardContent>
      </Card>
      <Typography variant="h6" component="h2" sx={{ mb: 1 }}>{strings.appCliTitle}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{strings.appCliHelp}</Typography>
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {r.apps.map((a) => (
          <Card key={a.slug} variant="outlined" data-testid={`app-setting-${a.slug}`}>
            <CardContent>
              <Stack direction="row" spacing={1} alignItems="center">
                <Typography variant="h6" component="h3">{a.name}</Typography>
                {a.version && <Typography variant="caption" color="text.secondary">{a.version}</Typography>}
                <Chip size="small" variant="outlined" label={a.cliPath ? strings.appCliChosen : strings.appCliShipped} />
              </Stack>
              <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1, mb: 1.5, overflowWrap: 'anywhere' }}>{a.cli || strings.appCliNone}</Typography>
              <Stack direction="row" spacing={1}>
                <Button size="small" variant="outlined" disabled={!a.bundledCli} onClick={() => void chooseCli(a.slug)}>{strings.appCliChoose}</Button>
                {a.cliPath && <Button size="small" onClick={() => void run(r.setCli(a.slug, ''))}>{strings.appCliReset}</Button>}
              </Stack>
            </CardContent>
          </Card>
        ))}
      </Box>
    </Box>
  )
}
