import Settings from '@mui/icons-material/Settings'
import { Dialog, DialogActions, DialogContent, IconButton, Button } from '@mui/material'
import { useState } from 'react'
import { CliConfigScreen } from './CliConfigScreen'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** Gear in the tab strip: change where the Chakra CLI is, any time, without waiting for a failure. */
export const SettingsButton = ({ onOpen, strings: stringsProp }: { onOpen?: () => void; strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  const [open, setOpen] = useState(false)
  return (
    <>
      <IconButton size="small" aria-label={strings.settings} onClick={() => { onOpen?.(); setOpen(true) }}><Settings fontSize="small" /></IconButton>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
        <DialogContent><CliConfigScreen strings={strings} /></DialogContent>
        <DialogActions><Button onClick={() => setOpen(false)}>{strings.close}</Button></DialogActions>
      </Dialog>
    </>
  )
}
