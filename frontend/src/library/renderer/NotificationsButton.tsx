// What waits for a person: the background service does no model work, so approved runs, replies and out-of-date
// knowledge are listed here with a button that runs them now.
import {
  Alert,
  Badge,
  Button,
  IconButton,
  ListItem,
  ListItemText,
  Menu,
  Tooltip,
  Typography
} from '@mui/material'
import { useCallback, useEffect, useState } from 'react'
import { call } from './api'
import type { Strings } from './strings'

interface Item {
  id: string
  what: string
  count: number
}

const EVERY = 60_000

export const NotificationsButton = ({
  strings,
  onOpen
}: {
  strings: Strings
  /** App tabs are native views above this page: show the home tab first, or the menu is hidden under them. */ onOpen: () => void
}) => {
  const [items, setItems] = useState<Item[]>([])
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const load = useCallback(async () => {
    const r = await call<{ items: Item[] }>('service.notifications')
    if (r.ok) setItems(r.data.items)
  }, [])
  useEffect(() => {
    void load() // eslint-disable-line react-hooks/set-state-in-effect
    const timer = setInterval(() => void load(), EVERY)
    return () => clearInterval(timer)
  }, [load])
  const run = async (what: string) => {
    setBusy(what)
    setError('')
    const r = await call<{ items: Item[] }>('service.work', { what })
    setBusy('')
    if (r.ok) setItems(r.data.items)
    else setError(r.error.message)
  }
  const names: Record<string, string> = {
    work: strings.notifyWork,
    tasks: strings.notifyTasks,
    replies: strings.notifyReplies,
    knowledge: strings.notifyKnowledge,
    services: strings.notifyServices,
    meetings: strings.notifyMeetings
  }
  return (
    <>
      <Tooltip title={strings.notifications}>
        <IconButton
          aria-label={strings.notifications}
          onClick={(e) => {
            onOpen()
            setAnchor(e.currentTarget)
            void load()
          }}
        >
          <Badge badgeContent={items.length} color="warning">
            {'🔔'}
          </Badge>
        </IconButton>
      </Tooltip>
      <Menu
        anchorEl={anchor}
        open={!!anchor}
        onClose={() => setAnchor(null)}
        slotProps={{ paper: { sx: { width: 420 } } }}
      >
        {error && <Alert severity="error">{error}</Alert>}
        {!items.length && (
          <Typography variant="body2" sx={{ px: 2, py: 1 }}>
            {strings.notifyNone}
          </Typography>
        )}
        {items.map((i) => (
          <ListItem
            key={i.id}
            secondaryAction={
              i.what ? (
                <Button
                  size="small"
                  variant="outlined"
                  disabled={!!busy}
                  onClick={() => void run(i.what)}
                >
                  {busy === i.what ? strings.notifyRunning : strings.notifyRun}
                </Button>
              ) : undefined
            }
          >
            <ListItemText primary={`${i.count} · ${names[i.id]}`} sx={{ pr: 8 }} />
          </ListItem>
        ))}
      </Menu>
    </>
  )
}
