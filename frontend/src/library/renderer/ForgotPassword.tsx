import { Alert, Box, Button, Stack, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import { useForgotPassword } from './hooks'
import { PasswordField } from './PasswordField'
import { useStrings } from './prefs'
import type { Strings } from './strings'

/** Default forgot-password flow. Build your own with `useForgotPassword`. */
export const ForgotPassword = ({ strings: stringsProp, onBack }: { strings?: Strings; onBack: () => void }) => {
  const strings = useStrings(stringsProp)
  const f = useForgotPassword()
  const [confirm, setConfirm] = useState('')
  const mismatch = confirm !== '' && confirm !== f.password
  return (
    <Box sx={{ minHeight: '100vh', display: 'grid', placeItems: 'center', p: 3 }} data-testid="forgot">
      <Stack spacing={2} sx={{ width: 360 }}>
        <Typography variant="h5">{strings.forgot}</Typography>
        {f.step === 'email' && <>
          <TextField label={strings.email} type="email" value={f.email} onChange={(e) => f.setEmail(e.target.value)} />
          <Button variant="contained" disabled={f.busy || !f.email} onClick={() => void f.sendOtp()}>{strings.sendOtp}</Button>
        </>}
        {f.step === 'otp' && <>
          <TextField label={strings.otp} value={f.otp} onChange={(e) => f.setOtp(e.target.value)} inputProps={{ inputMode: 'numeric' }} />
          <Button variant="contained" disabled={f.busy || !f.otp} onClick={() => void f.verifyOtp()}>{strings.verifyOtp}</Button>
          <Button onClick={() => void f.sendOtp()} disabled={f.busy}>{strings.sendOtp}</Button>
        </>}
        {f.step === 'password' && <>
          <PasswordField label={strings.newPassword} value={f.password} onChange={(e) => f.setPassword(e.target.value)} autoComplete="new-password" />
          <PasswordField label={strings.confirmPassword} value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="new-password"
            error={mismatch} helperText={mismatch ? strings.passwordMismatch : undefined} />
          <Button variant="contained" disabled={f.busy || !f.password || confirm !== f.password} onClick={() => void f.reset()}>{strings.resetPassword}</Button>
        </>}
        {f.step === 'done' && <Alert severity="success">{strings.resetDone}</Alert>}
        {f.error && <Alert severity="error">{f.error}</Alert>}
        <Button onClick={onBack}>{strings.back}</Button>
      </Stack>
    </Box>
  )
}
