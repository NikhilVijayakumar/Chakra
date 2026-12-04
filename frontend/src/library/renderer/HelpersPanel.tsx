import { Box, Button, Card, CardContent, Chip, Collapse, Stack, Typography } from '@mui/material'
import { useState } from 'react'
import { StatusDot } from './StatusDot'
import { useHelpers } from './hooks'
import type { Strings } from './strings'

const dot = { stopped: 'idle', starting: 'warn', running: 'ok', exited: 'error' } as const

/** Helper programs of the variant (ComfyUI, audio.cpp ...): one card each with start, stop, status and the last log lines. */
export const HelpersPanel = ({ strings }: { strings: Strings }) => {
  const h = useHelpers()
  const [shown, setShown] = useState<string | null>(null)
  const [lines, setLines] = useState<string[]>([])
  const label = { stopped: strings.helperStopped, starting: strings.helperStarting, running: strings.helperRunning, exited: strings.helperExited }
  const toggleLog = async (id: string): Promise<void> => {
    if (shown === id) return setShown(null)
    setLines(await h.log(id)); setShown(id)
  }
  return (
    <Box data-testid="helpers">
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{strings.helpersIntro}</Typography>
      {h.error && <Typography color="error" role="alert">{h.error}</Typography>}
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: 'repeat(auto-fill, minmax(340px, 1fr))' }}>
        {h.helpers.map((p) => {
          const on = p.state === 'running' || p.state === 'starting'
          return (
            <Card key={p.id} variant="outlined" data-testid={`helper-${p.id}`}>
              <CardContent>
                <Stack direction="row" spacing={1} alignItems="center">
                  <Typography variant="h6" component="h2">{p.name}</Typography>
                  <Chip size="small" icon={<StatusDot state={dot[p.state]} />} label={label[p.state]} />
                </Stack>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5, mb: 1.5 }}>{p.description}</Typography>
                <Stack direction="row" spacing={1}>
                  {on
                    ? <Button size="small" variant="outlined" onClick={() => void h.stop(p.id)}>{strings.helperStop}</Button>
                    : <Button size="small" variant="contained" onClick={() => void h.start(p.id)}>{strings.helperStart}</Button>}
                  <Button size="small" onClick={() => void toggleLog(p.id)}>{strings.helperLog}</Button>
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
    </Box>
  )
}
