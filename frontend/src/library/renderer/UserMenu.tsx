import Sync from '@mui/icons-material/Sync'
import { Avatar, Button, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Stack, Typography } from '@mui/material'
import { useState } from 'react'
import type { User } from '../shared/contract'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** Sync in the tab strip: pull the sheet, then let the launcher reload. */
export const SyncButton = ({ busy, onSync, strings: stringsProp }: { busy: boolean; onSync: () => void; strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  return (
    <IconButton size="small" disabled={busy} aria-label={strings.syncNow} title={busy ? strings.syncing : strings.syncNow} onClick={onSync} data-testid="sync-button">
      {busy ? <CircularProgress size={18} /> : <Sync fontSize="small" />}
    </IconButton>
  )
}

/** The signed-in user in the tab strip; click for the profile, where the user signs out. */
export const UserMenu = ({ user, onLogout, strings: stringsProp }: { user: User; onLogout?: () => void; strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  const [open, setOpen] = useState(false)
  return (
    <>
      <IconButton size="small" aria-label={strings.profile} title={user.name} onClick={() => setOpen(true)} data-testid="user-button">
        <Avatar sx={{ width: 28, height: 28, fontSize: 14 }}>{user.name.slice(0, 1).toUpperCase()}</Avatar>
      </IconButton>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs">
        <DialogTitle>{strings.profile}</DialogTitle>
        <DialogContent>
          <Stack direction="row" spacing={2} alignItems="center">
            <Avatar sx={{ width: 56, height: 56 }}>{user.name.slice(0, 1).toUpperCase()}</Avatar>
            <Stack sx={{ minWidth: 0 }}>
              <Typography variant="h6">{user.name}</Typography>
              <Typography variant="body2" color="text.secondary" noWrap>{user.email}</Typography>
              {user.role && <Typography variant="body2" color="text.secondary">{user.role}</Typography>}
            </Stack>
          </Stack>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>{strings.close}</Button>
          {onLogout && <Button color="warning" variant="contained" onClick={() => { setOpen(false); onLogout() }} data-testid="sign-out">{strings.signOut}</Button>}
        </DialogActions>
      </Dialog>
    </>
  )
}
