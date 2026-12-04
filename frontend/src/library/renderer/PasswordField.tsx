import Visibility from '@mui/icons-material/Visibility'
import VisibilityOff from '@mui/icons-material/VisibilityOff'
import { IconButton, InputAdornment, TextField } from '@mui/material'
import type { TextFieldProps } from '@mui/material'
import { useState } from 'react'
import { useStrings } from './prefs'

/** A password input with an eye button that shows or hides what is typed. */
export const PasswordField = (props: Omit<TextFieldProps, 'type'>) => {
  const strings = useStrings()
  const [shown, setShown] = useState(false)
  const label = shown ? strings.hidePassword : strings.showPassword
  return (
    <TextField {...props} type={shown ? 'text' : 'password'} slotProps={{ input: { endAdornment: (
      <InputAdornment position="end">
        <IconButton edge="end" aria-label={label} title={label} onClick={() => setShown((s) => !s)} onMouseDown={(e) => e.preventDefault()}>
          {shown ? <VisibilityOff /> : <Visibility />}
        </IconButton>
      </InputAdornment>
    ) } }} />
  )
}
