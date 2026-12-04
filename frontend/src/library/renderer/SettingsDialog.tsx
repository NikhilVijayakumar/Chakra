import Settings from '@mui/icons-material/Settings'
import { Dialog, DialogActions, DialogContent, DialogContentText, DialogTitle, IconButton, Button } from '@mui/material'
import { useState } from 'react'
import { CliConfigScreen } from './CliConfigScreen'
import { GoogleAccount } from './GoogleAccount'
import { useSync } from './hooks'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** Gear in the tab strip: change where the Chakra CLI is, any time, without waiting for a failure. */
export const SettingsButton = ({ onOpen, strings: stringsProp }: { onOpen?: () => void; strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  const [open, setOpen] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const sync = useSync()
  return (
    <>
      <IconButton size="small" aria-label={strings.settings} onClick={() => { onOpen?.(); setOpen(true) }}><Settings fontSize="small" /></IconButton>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
        <DialogContent><CliConfigScreen strings={strings} /><GoogleAccount strings={strings} /></DialogContent>
        <DialogActions>
          <Button color="warning" disabled={sync.busy} onClick={() => { void sync.refresh(); setConfirm(true) }}>{sync.busy ? strings.syncing : strings.clearCache}</Button>
          <Button onClick={() => setOpen(false)}>{strings.close}</Button>
        </DialogActions>
      </Dialog>
      <Dialog open={confirm} onClose={() => setConfirm(false)}>
        <DialogTitle>{strings.clearCache}</DialogTitle>
        <DialogContent>
          <DialogContentText>{strings.clearCacheConfirm}</DialogContentText>
          <DialogContentText color="warning.main">{strings.pendingUpdates.replace('{n}', String(sync.status?.pending ?? 0))}</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirm(false)}>{strings.cancel}</Button>
          <Button color="warning" variant="contained" onClick={() => { setConfirm(false); void sync.clearCache() }}>{strings.clearCache}</Button>
        </DialogActions>
      </Dialog>
    </>
  )
}
