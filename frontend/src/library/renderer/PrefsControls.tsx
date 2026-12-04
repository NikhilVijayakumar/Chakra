import DarkMode from '@mui/icons-material/DarkMode'
import LightMode from '@mui/icons-material/LightMode'
import { IconButton, MenuItem, Select, Stack } from '@mui/material'
import { LANGUAGES } from '../shared/contract'
import { usePrefs, useStrings } from './prefs'
import type { Strings } from './strings'

/** The one place theme and language are changed: every app follows. */
export const PrefsControls = ({ strings: stringsProp }: { strings?: Strings }) => {
  const strings = useStrings(stringsProp)
  const p = usePrefs()
  const dark = p.theme === 'dark'
  return (
    <Stack direction="row" spacing={1} alignItems="center" sx={{ pr: 1 }}>
      <Select size="small" variant="standard" disableUnderline value={p.language} onChange={(e) => p.setLanguage(e.target.value)} inputProps={{ 'aria-label': strings.language }}>
        {LANGUAGES.map((l) => <MenuItem key={l.code} value={l.code}>{l.label}</MenuItem>)}
      </Select>
      <IconButton size="small" aria-label={dark ? strings.lightTheme : strings.darkTheme} onClick={() => p.setTheme(dark ? 'light' : 'dark')}>
        {dark ? <LightMode fontSize="small" /> : <DarkMode fontSize="small" />}
      </IconButton>
    </Stack>
  )
}
