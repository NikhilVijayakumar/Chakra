import { Alert, Box, Button, Stack, Typography } from '@mui/material'
import { useCallback, useEffect, useState } from 'react'
import { call } from './api'
import type { Strings } from './strings'

interface GoogleStatus { clientConfigured: boolean; signedIn: boolean; account: string | null }

/** Connect (or disconnect) the Google account that Chakra uses only to create spreadsheets and folders. Shell only. */
export const GoogleAccount = ({ strings }: { strings: Strings }) => {
  const [st, setSt] = useState<GoogleStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const load = useCallback(async () => {
    const r = await call<GoogleStatus>('google.status')
    setSt(r.ok ? r.data : null)
  }, [])
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the status is fetched, then stored
    void load()
  }, [load])
  const run = async (op: 'google.signin' | 'google.signout'): Promise<void> => {
    setBusy(true)
    setErr('')
    const r = await call(op)
    setBusy(false)
    if (!r.ok) setErr(r.error.message)
    await load()
  }
  if (!st) return null
  return (
    <Box sx={{ mt: 3 }}>
      <Typography variant="subtitle2">{strings.googleTitle}</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{strings.googleHelp}</Typography>
      <Stack direction="row" spacing={2} alignItems="center">
        <Typography variant="body2">
          {st.signedIn ? (st.account ? strings.googleConnected.replace('{account}', st.account) : strings.googleConnectedNoName) : strings.googleNotConnected}
        </Typography>
        {st.signedIn ? (
          <Button size="small" disabled={busy} onClick={() => void run('google.signout')}>{strings.googleDisconnect}</Button>
        ) : (
          <Button size="small" variant="outlined" disabled={busy || !st.clientConfigured} onClick={() => void run('google.signin')}>{strings.googleConnect}</Button>
        )}
      </Stack>
      {busy && <Typography variant="caption" color="text.secondary">{strings.googleWaiting}</Typography>}
      {!st.clientConfigured && !st.signedIn && <Alert severity="info" sx={{ mt: 1 }}>{strings.googleNoClient}</Alert>}
      {err && <Alert severity="error" sx={{ mt: 1 }}>{err}</Alert>}
    </Box>
  )
}
