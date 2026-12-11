import { Alert, Avatar, Box, Card, CardActionArea, CardContent, Stack, Typography } from '@mui/material'
import { LoadingState, PageHeader } from '@nikhilvijayakumar/prati'
import { useEffect, useState } from 'react'
import { useT } from './common/hooks'

/** The apps this user may open inside Riddhi. Choosing one loads it into this same tab; Chakra's Home button comes back here. */
export const Selector = () => {
  const t = useT()
  const [apps, setApps] = useState<SuiteApp[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const suite = window.chakra?.suite
    if (!suite) return void Promise.resolve().then(() => setError(t('app.noChakra')))
    void suite.members().then((r) => (r.ok ? setApps(r.data) : setError(r.error.message)))
  }, [t])
  const open = (id: string) => void window.chakra?.suite.open(id).then((r) => { if (!r.ok) setError(r.error.message) })
  return (
    <Box sx={{ p: 4 }}>
      <PageHeader title={t('app.brand')} subtitle={t('app.tagline')} />
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      {!apps && !error && <LoadingState />}
      {apps?.length === 0 && <Alert severity="info">{t('app.empty')}</Alert>}
      <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 2 }}>
        {apps?.map((a) => (
          <Card key={a.id} variant="outlined">
            <CardActionArea onClick={() => open(a.id)} aria-label={t('app.open', { name: a.name })}>
              <CardContent>
                <Stack direction="row" spacing={2} sx={{ alignItems: 'center' }}>
                  <Avatar src={a.icon ?? undefined} variant="rounded">{a.name.slice(0, 1)}</Avatar>
                  <Box>
                    <Typography variant="h6">{a.name}</Typography>
                    <Typography variant="body2" color="text.secondary">{a.description || t('app.noDescription')}</Typography>
                  </Box>
                </Stack>
              </CardContent>
            </CardActionArea>
          </Card>
        ))}
      </Box>
    </Box>
  )
}
