import { Alert, Box, Button, Card, CardContent, Chip, Collapse, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material'
import { useState } from 'react'
import type { HelperInfo, HelperInput } from '../shared/contract'
import { StatusDot } from './StatusDot'
import { useHelpers } from './hooks'
import type { Strings } from './strings'

const dot = { stopped: 'idle', starting: 'warn', running: 'ok', exited: 'error' } as const
const EMPTY: HelperInput = { name: '', description: '', command: '', args: '', cwd: '', url: '' }
const asInput = (p: HelperInfo): HelperInput => ({ id: p.id, name: p.name, description: p.description, command: p.command, args: p.args.map((a) => (/\s/.test(a) ? `"${a}"` : a)).join(' '), cwd: p.cwd, url: p.url ?? '' })

/** External apps (ComfyUI, audio.cpp ...): add, change and remove them here; one card each with start, stop, status and the last log lines. */
export const HelpersPanel = ({ strings }: { strings: Strings }) => {
  const h = useHelpers()
  const [shown, setShown] = useState<string | null>(null)
  const [lines, setLines] = useState<string[]>([])
  const [form, setForm] = useState<HelperInput | null>(null)
  const [formError, setFormError] = useState('')
  const label = { stopped: strings.helperStopped, starting: strings.helperStarting, running: strings.helperRunning, exited: strings.helperExited }
  const toggleLog = async (id: string): Promise<void> => {
    if (shown === id) return setShown(null)
    setLines(await h.log(id)); setShown(id)
  }
  const set = (key: keyof HelperInput) => (e: React.ChangeEvent<HTMLInputElement>): void => setForm((f) => (f ? { ...f, [key]: e.target.value } : f))
  const browse = async (kind: 'file' | 'folder'): Promise<void> => {
    const path = await h.pick(kind)
    if (path) setForm((f) => (f ? { ...f, [kind === 'file' ? 'command' : 'cwd']: path } : f))
  }
  const save = async (): Promise<void> => {
    if (!form) return
    const err = await h.save(form)
    if (err) setFormError(err); else setForm(null)
  }
  return (
    <Box data-testid="helpers">
      <Stack direction="row" spacing={2} alignItems="center" sx={{ mb: 2 }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{strings.helpersIntro}</Typography>
        <Button variant="contained" onClick={() => { setFormError(''); setForm({ ...EMPTY }) }}>{strings.helperAdd}</Button>
      </Stack>
      {h.error && <Typography color="error" role="alert">{h.error}</Typography>}
      {!h.helpers.length && <Typography color="text.secondary" sx={{ py: 4, textAlign: 'center' }}>{strings.helperNone}</Typography>}
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {h.helpers.map((p) => {
          const on = p.state === 'running' || p.state === 'starting'
          return (
            <Card key={p.id} variant="outlined" data-testid={`helper-${p.id}`}>
              <CardContent>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="h6" component="h2">{p.name}</Typography>
                  <Chip size="small" icon={<StatusDot state={dot[p.state]} />} label={label[p.state]} />
                  {p.builtin && <Chip size="small" variant="outlined" label={strings.helperBuiltin} />}
                </Stack>
                {p.description && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{p.description}</Typography>}
                <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.5, mb: 1.5, overflowWrap: 'anywhere' }}>{p.command}{p.args.length ? ` ${p.args.join(' ')}` : ''}</Typography>
                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                  {on
                    ? <Button size="small" variant="outlined" onClick={() => void h.stop(p.id)}>{strings.helperStop}</Button>
                    : <Button size="small" variant="contained" onClick={() => void h.start(p.id)}>{strings.helperStart}</Button>}
                  <Button size="small" onClick={() => void toggleLog(p.id)}>{strings.helperLog}</Button>
                  {!p.builtin && <Button size="small" disabled={on} onClick={() => { setFormError(''); setForm(asInput(p)) }}>{strings.helperEdit}</Button>}
                  {!p.builtin && <Button size="small" disabled={on} onClick={() => void h.remove(p.id)}>{strings.helperRemove}</Button>}
                </Stack>
                <Collapse in={shown === p.id}>
                  <Box component="pre" sx={{ mt: 1.5, p: 1, maxHeight: 220, overflow: 'auto', fontSize: 12, bgcolor: 'action.hover', whiteSpace: 'pre-wrap' }}>
                    {lines.length ? lines.join(String.fromCharCode(10)) : strings.helperLogEmpty}
                  </Box>
                </Collapse>
              </CardContent>
            </Card>
          )
        })}
      </Box>
      <Dialog open={form !== null} onClose={() => setForm(null)} fullWidth maxWidth="sm" data-testid="helper-form">
        <DialogTitle>{form?.id ? strings.helperEdit : strings.helperAdd}</DialogTitle>
        <DialogContent>
          <TextField autoFocus fullWidth required sx={{ mt: 1 }} label={strings.helperName} value={form?.name ?? ''} onChange={set('name')} inputProps={{ maxLength: 60 }} />
          <TextField fullWidth sx={{ mt: 2 }} label={strings.helperDescription} value={form?.description ?? ''} onChange={set('description')} />
          <Stack direction="row" spacing={1} sx={{ mt: 2 }} alignItems="flex-start">
            <TextField fullWidth required label={strings.helperProgram} helperText={strings.helperProgramHelp} value={form?.command ?? ''} onChange={set('command')} />
            <Button variant="outlined" sx={{ whiteSpace: 'nowrap', height: 56 }} onClick={() => void browse('file')}>{strings.helperBrowse}</Button>
          </Stack>
          <TextField fullWidth sx={{ mt: 2 }} label={strings.helperArgs} value={form?.args ?? ''} onChange={set('args')} />
          <Stack direction="row" spacing={1} sx={{ mt: 2 }} alignItems="flex-start">
            <TextField fullWidth label={strings.helperFolder} value={form?.cwd ?? ''} onChange={set('cwd')} />
            <Button variant="outlined" sx={{ whiteSpace: 'nowrap', height: 56 }} onClick={() => void browse('folder')}>{strings.helperBrowse}</Button>
          </Stack>
          <TextField fullWidth sx={{ mt: 2 }} label={strings.helperUrl} placeholder="http://127.0.0.1:8188/" value={form?.url ?? ''} onChange={set('url')} />
          {formError && <Alert severity="error" sx={{ mt: 2 }}>{formError}</Alert>}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setForm(null)}>{strings.helperCancel}</Button>
          <Button variant="contained" disabled={!form?.name.trim() || !form?.command.trim()} onClick={() => void save()}>{strings.helperSave}</Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
