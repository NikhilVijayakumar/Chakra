import DarkMode from '@mui/icons-material/DarkMode'
import LightMode from '@mui/icons-material/LightMode'
import Translate from '@mui/icons-material/Translate'
import { IconButton, Menu, MenuItem, Stack } from '@mui/material'
import { useState } from 'react'
import { LANGUAGES } from '../shared/contract'
import { usePrefs, useStrings } from './prefs'
import type { Strings } from './strings'

/** The one place theme and language are changed: every app follows. */
export const PrefsControls = ({ strings: stringsProp }: { strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  const p = usePrefs()
  const dark = p.theme === 'dark'
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  return (
    <Stack direction="row" spacing={1} alignItems="center" sx={{ pr: 1 }}>
      <IconButton size="small" aria-label={strings.language} title={strings.language} onClick={(e) => setAnchor(e.currentTarget)}><Translate fontSize="small" /></IconButton>
      <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
        {LANGUAGES.map((l) => <MenuItem key={l.code} selected={l.code === p.language} onClick={() => { p.setLanguage(l.code); setAnchor(null) }}>{l.label}</MenuItem>)}
      </Menu>
      <IconButton size="small" aria-label={dark ? strings.lightTheme : strings.darkTheme} onClick={() => p.setTheme(dark ? 'light' : 'dark')}>
        {dark ? <LightMode fontSize="small" /> : <DarkMode fontSize="small" />}
      </IconButton>
    </Stack>
  )
}
